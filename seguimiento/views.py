import json
from datetime import date, timedelta
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import PasswordChangeView
from django.contrib.messages.views import SuccessMessageMixin
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Min, Sum
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.defaultfilters import floatformat
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.formats import date_format
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from . import calculos, reportes, salud
from .forms import MEDIDAS, ComidaForm, PerfilForm, RegistroDiarioForm, ReporteForm, UsuarioForm
from .models import Comida, Perfil, RegistroDiario


def perfil_requerido(vista):
    """Exige sesión y un perfil creado; sin perfil, manda a crearlo."""

    @login_required
    @wraps(vista)
    def envoltura(request, *args, **kwargs):
        perfil = Perfil.objects.filter(usuario=request.user).first()
        if perfil is None:
            messages.info(request, "Antes de empezar, completa tu perfil.")
            return redirect("perfil")
        request.perfil = perfil
        return vista(request, *args, **kwargs)

    return envoltura


PRIMERA_FECHA = calculos.PRIMERA_FECHA


def fecha_valida(texto):
    try:
        fecha = date.fromisoformat(texto)
    except ValueError:
        raise Http404("Fecha inválida")
    if not PRIMERA_FECHA <= fecha <= timezone.localdate():
        raise Http404("Fecha fuera de rango")
    return fecha


def ultimo_pesaje(usuario):
    return RegistroDiario.objects.filter(usuario=usuario, peso__isnull=False).order_by("-fecha").first()


def peso_actual(usuario, perfil):
    ultimo = ultimo_pesaje(usuario)
    return ultimo.peso if ultimo else perfil.peso_inicial


def edad_del_perfil(perfil):
    """Edad de hoy, o None si el perfil no tiene fecha de nacimiento."""
    if perfil.fecha_nacimiento is None:
        return None
    return calculos.edad(perfil.fecha_nacimiento, timezone.localdate())


def calorias_del_perfil(perfil, peso):
    """Objetivo de calorías con el peso dado y la edad de hoy; None si faltan datos."""
    return calculos.calorias_objetivo(perfil.sexo, peso, perfil.altura_cm, edad_del_perfil(perfil))


def suma_proteina(comidas):
    """Gramos de proteína de las comidas que la tienen anotada; None si ninguna."""
    valores = [c.proteina for c in comidas if c.proteina is not None]
    return sum(valores) if valores else None


def comida_form_nueva(fecha):
    """Formulario vacío; si es hoy, sugiere el tipo de comida según la hora."""
    if fecha != timezone.localdate():
        return ComidaForm()
    return ComidaForm(initial={"tipo": calculos.tipo_por_hora(timezone.localtime().hour)})


@perfil_requerido
def inicio(request):
    perfil = request.perfil
    hoy = timezone.localdate()
    ultimo = ultimo_pesaje(request.user)
    lunes = calculos.lunes_de(hoy)
    registros_semana = RegistroDiario.objects.filter(usuario=request.user, fecha__gte=lunes, fecha__lte=hoy)
    pasos_semana = {r.fecha: r.pasos for r in registros_semana}
    activas_semana = {r.fecha: r.calorias_activas for r in registros_semana}
    calorias_semana = dict(
        Comida.objects.filter(usuario=request.user, fecha__gte=lunes, fecha__lte=hoy)
        .values("fecha")
        .annotate(total=Sum("calorias"))
        .values_list("fecha", "total")
    )
    peso = ultimo.peso if ultimo else perfil.peso_inicial
    resumen = resumen_del_dia(
        perfil, peso, Comida.objects.filter(usuario=request.user, fecha=hoy), activas_semana.get(hoy)
    )
    calorias = resumen["calorias"]
    semana = (
        calculos.calorias_semana(calorias["objetivo"], calorias_semana, activas_semana, hoy, calorias["minimo"])
        if calorias
        else None
    )
    return render(
        request,
        "seguimiento/inicio.html",
        {
            "perfil": perfil,
            "nombre": request.user.first_name or request.user.get_username(),
            "hoy": hoy,
            "ultimo": ultimo,
            "peso_actual": peso,
            "progreso": calculos.progreso(perfil.peso_inicial, perfil.peso_meta, peso),
            "pasos_hoy": pasos_semana.get(hoy) or 0,
            "pasos_semana": calculos.pasos_semana(pasos_semana, hoy),
            # La meta del perfil es por día; en la semana se compara contra los 7 días.
            "meta_pasos_semana": perfil.meta_pasos * 7,
            "rango_semana": rango_semana(lunes, hoy),
            "semana": semana,
            **resumen,
        },
    )


@perfil_requerido
def hoy(request):
    return redirect("dia", fecha=timezone.localdate().isoformat())


@perfil_requerido
def dia(request, fecha):
    fecha = fecha_valida(fecha)
    registro = RegistroDiario.objects.filter(usuario=request.user, fecha=fecha).first()

    mostradas = None
    if request.method == "POST":
        # Antes de validar: el formulario copia lo enviado al registro al validarlo.
        guardado = cifras_de_salud(registro)
        mostradas = cifras_mostradas(request.POST, guardado)
        form = RegistroDiarioForm(request.POST, instance=registro)
        if form.is_valid():
            datos = {**form.cleaned_data, **cifras_tras_editar(guardado, mostradas, form.cleaned_data)}
            if RegistroDiarioForm.vacio(datos):
                # Sin ningún dato no queda una fila vacía en el historial; las comidas
                # van aparte y no se tocan. Apple Salud la vuelve a crear al sincronizar.
                RegistroDiario.objects.filter(usuario=request.user, fecha=fecha).delete()
                messages.success(request, "Datos del día borrados.")
            else:
                # update_or_create evita un registro duplicado si se envía dos veces seguidas.
                RegistroDiario.objects.update_or_create(usuario=request.user, fecha=fecha, defaults=datos)
                messages.success(request, "Día guardado.")
            return redirect("dia", fecha=fecha.isoformat())
    else:
        form = RegistroDiarioForm(instance=registro)

    return render_dia(request, fecha, registro, form, comida_form_nueva(fecha), mostradas)


def cifras_de_salud(registro):
    """Pasos y activas guardados con su origen: {campo: (valor, origen)}."""
    return {
        campo: (getattr(registro, campo), getattr(registro, campo_origen)) if registro else (None, "")
        for campo, campo_origen, _ in salud.CAMPOS.values()
    }


def cifras_mostradas(post, guardado):
    """Pasos y activas que mostraba la página al abrirse (campos ocultos *_mostrado).

    Sin el campo, o si no es un entero, se usa lo guardado ahora.
    """
    mostradas = {}
    for campo in guardado:
        texto = post.get(f"{campo}_mostrado")
        if texto is None:
            mostradas[campo] = guardado[campo][0]
        elif texto == "":
            mostradas[campo] = None
        else:
            mostradas[campo] = int(texto) if texto.isdigit() else guardado[campo][0]
    return mostradas


def cifras_tras_editar(guardado, mostradas, datos):
    """Valor y origen de pasos y activas tras el formulario del día (ver salud.cifra_tras_editar)."""
    resultado = {}
    for campo, campo_origen, _ in salud.CAMPOS.values():
        valor, origen = salud.cifra_tras_editar(*guardado[campo], mostradas[campo], datos[campo])
        resultado[campo] = valor
        resultado[campo_origen] = origen
    return resultado


@require_POST
@perfil_requerido
def agregar_comida(request, fecha):
    fecha = fecha_valida(fecha)
    form = ComidaForm(request.POST)
    if form.is_valid():
        comida = form.save(commit=False)
        comida.usuario = request.user
        comida.fecha = fecha
        comida.save()
        messages.success(request, "Comida agregada.")
        return redirect("dia", fecha=fecha.isoformat())
    registro = RegistroDiario.objects.filter(usuario=request.user, fecha=fecha).first()
    return render_dia(request, fecha, registro, RegistroDiarioForm(instance=registro), form)


def resumen_del_dia(perfil, peso, comidas, activas):
    """Lo que necesita la tarjeta de calorías y proteína (resumen_dia.html).

    La usan el día y el Inicio, para que los dos muestren exactamente lo mismo.
    """
    total_calorias = sum(c.calorias for c in comidas)
    calorias = calorias_del_perfil(perfil, peso)
    objetivo = calculos.objetivo_del_dia(calorias["objetivo"], activas) if calorias else None
    total_proteina = suma_proteina(comidas)
    proteina = calculos.proteina_objetivo(peso)
    return {
        "total_calorias": total_calorias,
        "total_proteina": total_proteina or 0,
        "proteina": proteina,
        "proteina_estado": calculos.estado_proteina(total_proteina, proteina),
        "calorias": calorias,
        "activas": activas,
        "objetivo": objetivo,
        "restan": objetivo - total_calorias if objetivo is not None else None,
    }


def render_dia(request, fecha, registro, form, comida_form, mostradas=None):
    comidas = Comida.objects.filter(usuario=request.user, fecha=fecha)
    # Si el envío tuvo errores, se reenvían las cifras que mostraba la página al abrirse.
    if mostradas is None:
        mostradas = {campo: valor for campo, (valor, _) in cifras_de_salud(registro).items()}
    hoy = timezone.localdate()
    peso = peso_actual(request.user, request.perfil)
    activas = registro.calorias_activas if registro else None
    return render(
        request,
        "seguimiento/dia.html",
        {
            "fecha": fecha,
            "es_hoy": fecha == hoy,
            "anterior": fecha - timedelta(days=1) if fecha > PRIMERA_FECHA else None,
            "siguiente": fecha + timedelta(days=1) if fecha < hoy else None,
            "registro": registro,
            "form": form,
            "comida_form": comida_form,
            "comidas": comidas,
            "mostradas": mostradas,
            **resumen_del_dia(request.perfil, peso, comidas, activas),
        },
    )


@perfil_requerido
def editar_comida(request, pk):
    comida = get_object_or_404(Comida, pk=pk, usuario=request.user)
    form = ComidaForm(request.POST or None, instance=comida)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Comida guardada.")
        return redirect("dia", fecha=comida.fecha.isoformat())
    return render(request, "seguimiento/comida.html", {"comida": comida, "form": form})


@require_POST
@perfil_requerido
def borrar_comida(request, pk):
    comida = get_object_or_404(Comida, pk=pk, usuario=request.user)
    comida.delete()
    messages.success(request, "Comida borrada.")
    return redirect("dia", fecha=comida.fecha.isoformat())


@require_POST
@perfil_requerido
def borrar_dia(request, fecha):
    fecha = fecha_valida(fecha)
    RegistroDiario.objects.filter(usuario=request.user, fecha=fecha).delete()
    Comida.objects.filter(usuario=request.user, fecha=fecha).delete()
    messages.success(request, "Día borrado.")
    return redirect("historial")


def rango_semana(lunes, hoy):
    """"7 – 13 dic" o "30 nov – 6 dic", con el año si no es el actual."""
    domingo = lunes + timedelta(days=6)
    inicio = str(lunes.day) if lunes.month == domingo.month else date_format(lunes, r"j b")
    fin = date_format(domingo, r"j b" if domingo.year == hoy.year else r"j b Y")
    return f"{inicio} – {fin}"


def titulo_semana(lunes, hoy):
    """"Esta semana", "Semana pasada" o el rango de fechas."""
    este_lunes = calculos.lunes_de(hoy)
    if lunes == este_lunes:
        return "Esta semana"
    if lunes == este_lunes - timedelta(days=7):
        return "Semana pasada"
    return rango_semana(lunes, hoy)


@perfil_requerido
def historial(request):
    hoy = timezone.localdate()
    registros = {r.fecha: r for r in RegistroDiario.objects.filter(usuario=request.user)}
    comidas = {
        fila["fecha"]: fila
        for fila in Comida.objects.filter(usuario=request.user)
        .values("fecha")
        .annotate(total=Sum("calorias"), proteina=Sum("proteina"))
    }
    # Como en el día y la gráfica, el mínimo de proteína y la base de calorías
    # salen del último peso; las activas de cada día se suman a esa base.
    peso = peso_actual(request.user, request.perfil)
    minimo = calculos.proteina_objetivo(peso)["minimo"]
    calorias = calorias_del_perfil(request.perfil, peso)
    dias = []
    peso_anterior = None
    # De la más antigua a la más reciente, para comparar cada pesaje con el anterior.
    for f in sorted(registros.keys() | comidas.keys()):
        registro = registros.get(f)
        kcal = comidas.get(f, {}).get("total")
        proteina = comidas.get(f, {}).get("proteina")
        activas = registro.calorias_activas if registro else None
        peso_dia = registro.peso if registro else None
        objetivo = (
            calculos.objetivo_del_dia(calorias["objetivo"], activas) if calorias and kcal is not None else None
        )
        dias.append({
            "fecha": f,
            "kcal": kcal,
            "objetivo": objetivo,
            "exceso": kcal - objetivo if objetivo is not None and kcal > objetivo else None,
            "pasos": registro.pasos if registro else None,
            "activas": activas,
            "proteina": proteina,
            "proteina_cumplida": proteina is not None and proteina >= minimo,
            "peso": peso_dia,
            "cambio_peso": peso_dia - peso_anterior if peso_dia is not None and peso_anterior is not None else None,
        })
        if peso_dia is not None:
            peso_anterior = peso_dia
    semanas = calculos.semanas_del_historial(dias)
    for semana in semanas:
        semana["titulo"] = titulo_semana(semana["lunes"], hoy)
    # Se pagina por semanas para que ninguna quede partida entre dos páginas.
    pagina = Paginator(semanas, 8).get_page(request.GET.get("pagina"))
    return render(request, "seguimiento/historial.html", {"pagina": pagina})


# En la gráfica, cintura y cadera primero: son las que más dicen de la pérdida de grasa.
ORDEN_MEDIDAS = ["cintura", "cadera", *(m for m in MEDIDAS if m not in ("cintura", "cadera"))]


def fecha_corta(fecha, hoy):
    """"3 de noviembre", con el año solo si no es el actual; "hoy" si es hoy."""
    if fecha == hoy:
        return "hoy"
    formato = r"j \d\e F" if fecha.year == hoy.year else r"j \d\e F \d\e Y"
    return date_format(fecha, formato).lower()


def resumen_medida(nombre, cambio, hoy):
    """Frase bajo la gráfica de medidas, a partir de calculos.cambio_en_rango."""
    desde = fecha_corta(cambio["desde"], hoy)
    if cambio["mediciones"] == 1:
        dia = "la de hoy" if desde == "hoy" else f"la del {desde}"
        return f"Solo hay una medida de {nombre.lower()} en este rango: {dia}."
    hasta = fecha_corta(cambio["hasta"], hoy)
    periodo = f"entre el {desde} y {hasta}" if hasta == "hoy" else f"entre el {desde} y el {hasta}"
    if cambio["cambio"] == 0:
        return f"{nombre}: sin cambio {periodo}."
    signo = "−" if cambio["cambio"] < 0 else "+"
    return f"{nombre}: {signo}{floatformat(abs(cambio['cambio']), -1)} cm {periodo}."


def series_de_medidas(registros, fechas, hoy):
    """Valores por día y resumen de cada medida con datos en el rango, en ORDEN_MEDIDAS."""
    etiquetas = RegistroDiarioForm.base_fields
    series = []
    for clave in ORDEN_MEDIDAS:
        valores = {r.fecha: getattr(r, clave) for r in registros if getattr(r, clave) is not None}
        if not valores:
            continue
        # El mismo nombre que en el formulario del día.
        nombre = etiquetas[clave].label
        series.append({
            "clave": clave,
            "nombre": nombre,
            "valores": [float(valores[f]) if f in valores else None for f in fechas],
            "resumen": resumen_medida(nombre, calculos.cambio_en_rango(valores), hoy),
        })
    return series


def indice_de_medida(series, clave):
    """Posición de la medida pedida en la URL; la primera si no está en el rango."""
    claves = [m["clave"] for m in series]
    return claves.index(clave) if clave in claves else 0


@perfil_requerido
def graficas(request):
    perfil = request.perfil
    hoy = timezone.localdate()
    rango = request.GET.get("rango", calculos.RANGO_POR_DEFECTO)
    if rango not in calculos.RANGOS:
        rango = calculos.RANGO_POR_DEFECTO

    registros = RegistroDiario.objects.filter(usuario=request.user)
    comidas = Comida.objects.filter(usuario=request.user)
    primeras = [q.aggregate(f=Min("fecha"))["f"] for q in (registros, comidas)]
    primera = min((f for f in primeras if f), default=None)
    desde = calculos.inicio_de_rango(rango, hoy, primera)
    fechas = calculos.dias_entre(desde, hoy)

    # Se traen 6 días antes del rango para que el promedio móvil arranque completo.
    filas = registros.filter(fecha__gte=desde - timedelta(days=6), fecha__lte=hoy)
    pesajes = {r.fecha: float(r.peso) for r in filas if r.peso is not None}
    pasos = {r.fecha: r.pasos for r in filas if r.pasos is not None}
    activas = {r.fecha: r.calorias_activas for r in filas if r.calorias_activas is not None}
    calorias = dict(
        comidas.filter(fecha__gte=desde, fecha__lte=hoy).values("fecha").annotate(total=Sum("calorias"))
        .values_list("fecha", "total")
    )

    datos = {
        "fechas": [f.isoformat() for f in fechas],
        "peso": [pesajes.get(f) for f in fechas],
        "tendencia": calculos.promedio_movil(pesajes, fechas),
        "meta_peso": float(perfil.peso_meta),
        "pasos": [pasos.get(f) for f in fechas],
        "meta_pasos": perfil.meta_pasos,
        "calorias": [calorias.get(f) for f in fechas],
        # Las medidas no llevan promedio móvil: solo cuentan los días del rango.
        "medidas": series_de_medidas([r for r in filas if r.fecha >= desde], fechas, hoy),
    }
    medida = indice_de_medida(datos["medidas"], request.GET.get("medida"))
    datos["medida_elegida"] = medida
    # El objetivo de cada día usa el peso y la edad de hoy más las activas de ese día.
    objetivo = calorias_del_perfil(perfil, peso_actual(request.user, perfil))
    datos["objetivo_calorias"] = (
        [calculos.objetivo_del_dia(objetivo["objetivo"], activas.get(f)) for f in fechas] if objetivo else None
    )
    # Hoy no ha terminado: el resumen solo cuenta los días anteriores (el último es hoy).
    en_objetivo = (
        calculos.dias_en_objetivo(datos["calorias"][:-1], datos["objetivo_calorias"][:-1]) if objetivo else None
    )
    return render(
        request,
        "seguimiento/graficas.html",
        {
            "datos": datos,
            "rango": rango,
            "medida_actual": datos["medidas"][medida] if datos["medidas"] else None,
            "rangos": [(clave, nombre) for clave, (nombre, _) in calculos.RANGOS.items()],
            "hay_peso": any(v is not None for v in datos["peso"]),
            "hay_pasos": any(v is not None for v in datos["pasos"]),
            "hay_calorias": any(v is not None for v in datos["calorias"]),
            "en_objetivo": en_objetivo,
            "reporte_form": ReporteForm(initial={"contenido": "comidas", "formato": "xlsx", "desde": desde, "hasta": hoy}),
            "primera_fecha": min(primera or hoy, hoy),
        },
    )


TIPOS_CONTENIDO = {
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "csv": "text/csv; charset=utf-8",
}


@perfil_requerido
def reporte(request):
    form = ReporteForm(request.GET)
    if not form.is_valid():
        campo, errores = next(iter(form.errors.items()), (None, ["Revisa las opciones del reporte."]))
        etiqueta = form.fields[campo].label if campo in form.fields else None
        messages.error(request, f"{etiqueta}: {errores[0]}" if etiqueta else errores[0])
        return redirect(f"{reverse('graficas')}#reportes")
    contenido, formato = form.cleaned_data["contenido"], form.cleaned_data["formato"]
    desde, hasta = form.cleaned_data["desde"], form.cleaned_data["hasta"]

    perfil = request.perfil
    comidas = list(Comida.objects.filter(usuario=request.user, fecha__gte=desde, fecha__lte=hasta))
    tablas = []
    if contenido in ("comidas", "todo"):
        tablas.append(reportes.tabla_comidas(comidas))
    if contenido in ("dias", "semanas", "meses", "todo"):
        # Como en la gráfica de calorías, los objetivos usan el peso y la edad de hoy.
        peso = peso_actual(request.user, perfil)
        calorias = calorias_del_perfil(perfil, peso)
        registros = RegistroDiario.objects.filter(
            usuario=request.user, fecha__gte=desde - timedelta(days=6), fecha__lte=hasta
        )
        pesajes = {r.fecha: float(r.peso) for r in registros if r.peso is not None}
        dias = reportes.dias_del_rango(
            [r for r in registros if r.fecha >= desde], comidas, pesajes, desde, hasta,
            calorias["objetivo"] if calorias else None, calculos.proteina_objetivo(peso)["minimo"],
        )
        if contenido in ("dias", "todo"):
            tablas.append(reportes.tabla_dias(dias))
        if contenido in ("semanas", "todo"):
            tablas.append(reportes.tabla_periodos(dias, "semana", desde, hasta))
        if contenido in ("meses", "todo"):
            tablas.append(reportes.tabla_periodos(dias, "mes", desde, hasta))
    if contenido in ("tipos", "todo"):
        tablas.append(reportes.tabla_tipos(comidas))

    cuerpo = reportes.a_xlsx(tablas) if formato == "xlsx" else reportes.a_csv(tablas[0])
    nombre = f"rumbo-{contenido}-{desde.isoformat()}_{hasta.isoformat()}.{formato}"
    respuesta = HttpResponse(cuerpo, content_type=TIPOS_CONTENIDO[formato])
    respuesta["Content-Disposition"] = f'attachment; filename="{nombre}"'
    return respuesta


@login_required
def perfil(request, token_nuevo=None):
    actual = Perfil.objects.filter(usuario=request.user).first()
    # El resumen se arma antes de validar: los formularios copian lo enviado al
    # perfil y al usuario aunque no se guarde, y el resumen debe mostrar lo guardado.
    contexto = {
        "nuevo": actual is None,
        "nombre": request.user.first_name or request.user.get_username(),
        "token_nuevo": token_nuevo,
        "url_api_salud": request.build_absolute_uri(reverse("api_salud")),
    }
    if actual is not None:
        contexto["peso_actual"] = peso_actual(request.user, actual)
        contexto["calorias"] = calorias_del_perfil(actual, contexto["peso_actual"])
        contexto["proteina"] = calculos.proteina_objetivo(contexto["peso_actual"])
        contexto["edad"] = edad_del_perfil(actual)
        contexto["faltan_datos"] = not (actual.sexo and actual.fecha_nacimiento and actual.altura_cm)
        contexto["perfil"] = actual

    if request.method == "POST" and token_nuevo is None:
        form = PerfilForm(request.POST, instance=actual)
        usuario_form = UsuarioForm(request.POST, instance=request.user)
        if all([form.is_valid(), usuario_form.is_valid()]):
            usuario_form.save()
            nuevo = form.save(commit=False)
            nuevo.usuario = request.user
            nuevo.save()
            messages.success(request, "Perfil guardado.")
            return redirect("inicio" if actual is None else "perfil")
    else:
        inicial = {"fecha_inicio": timezone.localdate()} if actual is None else None
        form = PerfilForm(instance=actual, initial=inicial)
        usuario_form = UsuarioForm(instance=request.user)

    contexto.update(form=form, usuario_form=usuario_form)
    return render(request, "seguimiento/perfil.html", contexto)


def render_perfil_con_token(request, token):
    """El perfil con el token recién creado; es la única vez que se muestra."""
    respuesta = perfil(request, token_nuevo=token)
    # El token no debe quedar en la caché del navegador.
    respuesta["Cache-Control"] = "no-store"
    return respuesta


@require_POST
@perfil_requerido
def generar_token_salud(request):
    token, hash_ = salud.generar_token()
    perfil_actual = request.perfil
    perfil_actual.token_salud_hash = hash_
    perfil_actual.token_salud_creado = timezone.now()
    perfil_actual.ultima_sincronizacion = None
    perfil_actual.save(update_fields=["token_salud_hash", "token_salud_creado", "ultima_sincronizacion"])
    return render_perfil_con_token(request, token)


@require_POST
@perfil_requerido
def revocar_token_salud(request):
    perfil_actual = request.perfil
    perfil_actual.token_salud_hash = ""
    perfil_actual.token_salud_creado = None
    perfil_actual.ultima_sincronizacion = None
    perfil_actual.save(update_fields=["token_salud_hash", "token_salud_creado", "ultima_sincronizacion"])
    messages.success(request, "Apple Salud desconectado. El atajo ya no puede escribir en Rumbo.")
    return redirect(f"{reverse('perfil')}#salud")


def error_api(mensaje, estado=400):
    return JsonResponse({"error": mensaje}, status=estado)


@csrf_exempt
@require_POST
def api_salud(request):
    """Recibe los pasos y las calorías activas del día desde un atajo de iOS.

    Crea o actualiza el día del dueño del token. Reemplaza los valores (el atajo
    manda el total del día cada vez) y respeta lo que se haya corregido a mano.
    """
    token = salud.token_del_header(request.headers.get("Authorization"))
    perfil_actual = (
        Perfil.objects.select_related("usuario").filter(token_salud_hash=salud.hash_token(token)).first()
        if token
        else None
    )
    if perfil_actual is None or not perfil_actual.usuario.is_active:
        return error_api("Token inválido o revocado. Genera uno nuevo en tu perfil de Rumbo.", 401)

    try:
        cuerpo = json.loads(request.body)
    except (ValueError, UnicodeDecodeError):
        return error_api("El cuerpo debe ser JSON.")
    if not isinstance(cuerpo, dict):
        return error_api("El cuerpo debe ser un objeto JSON.")

    try:
        fecha = date.fromisoformat(str(cuerpo.get("fecha", "")).strip())
    except ValueError:
        return error_api("Falta la fecha o no tiene la forma yyyy-MM-dd.")
    if fecha > timezone.localdate():
        return error_api("La fecha no puede ser futura.")
    if fecha < PRIMERA_FECHA:
        return error_api("La fecha es demasiado antigua.")

    valores = {}
    for clave, (_, _, maximo) in salud.CAMPOS.items():
        valor = cuerpo.get(clave)
        # Sin muestras en Salud el atajo puede mandar el campo vacío: no se toca.
        if valor is None or valor == "":
            continue
        try:
            valores[clave] = salud.entero_no_negativo(valor, maximo)
        except ValueError as error:
            return error_api(f"{clave}: {error}.")
    if not valores:
        return error_api("Manda al menos pasos o kcal_activas.")

    with transaction.atomic():
        registro, _ = RegistroDiario.objects.select_for_update().get_or_create(
            usuario=perfil_actual.usuario, fecha=fecha
        )
        respetados = salud.aplicar_sync(registro, valores)
        registro.save()
        perfil_actual.ultima_sincronizacion = timezone.now()
        perfil_actual.save(update_fields=["ultima_sincronizacion"])

    return JsonResponse({
        "fecha": fecha.isoformat(),
        "pasos": registro.pasos,
        "kcal_activas": registro.calorias_activas,
        "respetados": respetados,
    })


class CambiarContrasena(SuccessMessageMixin, PasswordChangeView):
    """Cambia la contraseña sin cerrar la sesión y vuelve al perfil."""

    success_url = reverse_lazy("perfil")
    success_message = "Contraseña cambiada."
