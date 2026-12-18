"""Cálculos del resumen y de las gráficas.

Funciones puras sobre fechas y números: no consultan la base de datos, así que
se prueban sin fixtures.
"""

from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

# Fecha más antigua que se puede registrar o pedir en un reporte.
PRIMERA_FECHA = date(2000, 1, 1)

# Clave en la URL: (nombre en pantalla, días hacia atrás; None es todo).
RANGOS = {"30": ("30 días", 30), "90": ("90 días", 90), "todo": ("Todo", None)}
RANGO_POR_DEFECTO = "30"

# Objetivo de calorías: mantenimiento sedentario menos un déficit fijo, sin
# bajar de un mínimo seguro por sexo.
FACTOR_SEDENTARIO = 1.2
DEFICIT = 500
MINIMO_CALORIAS = {"F": 1200, "M": 1500}


def inicio_de_rango(rango, hoy, primera_fecha):
    """Primer día que muestra la gráfica para un rango válido de RANGOS."""
    dias = RANGOS[rango][1]
    if dias is None:
        return min(primera_fecha or hoy, hoy)
    return hoy - timedelta(days=dias - 1)


def dias_entre(desde, hasta):
    return [desde + timedelta(days=i) for i in range((hasta - desde).days + 1)]


def promedio_movil(pesajes, fechas, ventana=7):
    """Promedio de los pesajes de los últimos `ventana` días de calendario.

    `pesajes` es un dict {fecha: peso}. Devuelve un valor por cada fecha de
    `fechas` (None si no hubo pesajes en esa ventana). Los días sin pesaje no
    cuentan, porque no todos los días hay pesaje.
    """
    resultado = []
    for dia in fechas:
        ventana_dias = (dia - timedelta(days=i) for i in range(ventana))
        valores = [pesajes[d] for d in ventana_dias if d in pesajes]
        resultado.append(round(sum(valores) / len(valores), 2) if valores else None)
    return resultado


def lunes_de(hoy):
    """Primer día de la semana de `hoy`: las semanas van de lunes a domingo."""
    return hoy - timedelta(days=hoy.weekday())


def semanas_del_historial(dias):
    """Agrupa los días del historial en semanas de lunes a domingo.

    dias son dicts con al menos "fecha", "kcal" y "pasos". Devuelve las semanas
    de la más reciente a la más antigua, cada una con sus días en el mismo orden
    y los promedios de kcal y pasos de los días que los tienen (None si ninguno).
    """
    por_lunes = {}
    for dia in dias:
        por_lunes.setdefault(lunes_de(dia["fecha"]), []).append(dia)
    semanas = []
    for lunes in sorted(por_lunes, reverse=True):
        dias_semana = sorted(por_lunes[lunes], key=lambda d: d["fecha"], reverse=True)
        kcal = [d["kcal"] for d in dias_semana if d["kcal"] is not None]
        pasos = [d["pasos"] for d in dias_semana if d["pasos"] is not None]
        semanas.append({
            "lunes": lunes,
            "domingo": lunes + timedelta(days=6),
            "dias": dias_semana,
            "promedio_kcal": round(sum(kcal) / len(kcal)) if kcal else None,
            "promedio_pasos": round(sum(pasos) / len(pasos)) if pasos else None,
        })
    return semanas


def pasos_semana(pasos_por_fecha, hoy):
    """Pasos acumulados de lunes a hoy (0 si no hay); se comparan con la meta semanal."""
    lunes = lunes_de(hoy)
    return sum(p for f, p in pasos_por_fecha.items() if lunes <= f <= hoy and p)


def edad(fecha_nacimiento, hoy):
    """Años cumplidos. Quien nació un 29 de febrero los cumple el 1 de marzo."""
    antes_del_cumpleanos = (hoy.month, hoy.day) < (fecha_nacimiento.month, fecha_nacimiento.day)
    return hoy.year - fecha_nacimiento.year - antes_del_cumpleanos


def calorias_objetivo(sexo, peso, altura_cm, edad):
    """Gasto en reposo (Mifflin-St Jeor), mantenimiento y objetivo diario en kcal.

    Comer menos que el mantenimiento ya es déficit. Devuelve None si falta
    algún dato del perfil.
    """
    if sexo not in MINIMO_CALORIAS or peso is None or altura_cm is None or edad is None:
        return None
    reposo = 10 * float(peso) + 6.25 * altura_cm - 5 * edad + (5 if sexo == "M" else -161)
    mantenimiento = reposo * FACTOR_SEDENTARIO
    return {
        "reposo": round(reposo),
        "mantenimiento": round(mantenimiento),
        "objetivo": round(max(mantenimiento - DEFICIT, MINIMO_CALORIAS[sexo])),
        "deficit": DEFICIT,
        "minimo": MINIMO_CALORIAS[sexo],
    }


def porcentaje(valor, total):
    """Cuánto es `valor` de `total`, en porcentaje entero (puede pasar de 100).

    None si no hay total con qué comparar.
    """
    if not total or valor is None:
        return None
    return int((Decimal(valor) * 100 / Decimal(total)).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def objetivo_del_dia(objetivo, calorias_activas):
    """Las calorías activas del día (ejercicio, movimiento) se suman al objetivo."""
    return objetivo + (calorias_activas or 0)


def calorias_semana(objetivo, calorias_por_fecha, activas_por_fecha, hoy, minimo=None):
    """Calorías de la semana de lunes a domingo frente a su presupuesto.

    El presupuesto suma el objetivo del día (con sus activas) de hoy, de los días
    que faltan hasta el domingo y de los días pasados con comidas: un día sin
    anotar no se vuelve margen para el resto de la semana.

    `por_dia` reparte lo que queda entre los días de mañana al domingo. Lo que
    queda de hoy se reserva para hoy (si hoy ya te pasaste, el exceso ya achicó
    lo que queda y no se reserva nada); el domingo no hay días siguientes y
    `por_dia` es None. `dias` trae los siete días para dibujar sus barras.

    `bajo_minimo` avisa si lo que toca por día queda por debajo del mínimo
    seguro: de mañana al domingo, `por_dia` (aunque sea 0 o menos); el
    domingo, lo que había para hoy al empezar el día. Si ya te pasaste del
    presupuesto de la semana no aplica.
    """
    lunes = lunes_de(hoy)
    domingo = lunes + timedelta(days=6)
    pasados = dias_entre(lunes, hoy - timedelta(days=1))
    con_comidas = [d for d in pasados if calorias_por_fecha.get(d)]
    siguientes = dias_entre(hoy + timedelta(days=1), domingo)
    presupuesto = sum(objetivo_del_dia(objetivo, activas_por_fecha.get(d)) for d in [*con_comidas, hoy, *siguientes])
    consumidas = sum(c for d, c in calorias_por_fecha.items() if lunes <= d <= hoy and c)
    restan = presupuesto - consumidas
    restan_hoy = objetivo_del_dia(objetivo, activas_por_fecha.get(hoy)) - (calorias_por_fecha.get(hoy) or 0)
    por_dia = round((restan - max(restan_hoy, 0)) / len(siguientes)) if siguientes else None
    disponible = por_dia if siguientes else restan + (calorias_por_fecha.get(hoy) or 0)
    dias = []
    for fecha in dias_entre(lunes, domingo):
        kcal = calorias_por_fecha.get(fecha) or None
        objetivo_dia = objetivo_del_dia(objetivo, activas_por_fecha.get(fecha))
        dias.append({
            "fecha": fecha,
            "kcal": kcal,
            "objetivo": objetivo_dia,
            "cuando": "pasado" if fecha < hoy else "hoy" if fecha == hoy else "futuro",
            "porcentaje": porcentaje(kcal, objetivo_dia),
            "pasado_del_objetivo": kcal is not None and kcal > objetivo_dia,
        })
    return {
        "lunes": lunes,
        "domingo": domingo,
        "consumidas": consumidas,
        "presupuesto": presupuesto,
        "restan": restan,
        "restan_hoy": restan_hoy,
        "dias_siguientes": len(siguientes),
        "primer_dia_siguiente": siguientes[0] if siguientes else None,
        "por_dia": por_dia,
        "bajo_minimo": minimo is not None and restan >= 0 and disponible < minimo,
        "dias_sin_comidas": len(pasados) - len(con_comidas),
        "dias": dias,
    }


def dias_en_objetivo(calorias, objetivos):
    """Cuántos de los días con comidas quedaron en o por debajo de su objetivo.

    `calorias` y `objetivos` son listas paralelas, un valor por día; None en
    calorías es un día sin comidas y no cuenta.
    """
    dias = [(c, o) for c, o in zip(calorias, objetivos) if c is not None]
    return {"dentro": sum(1 for c, o in dias if c <= o), "con_comidas": len(dias)}


def progreso(peso_inicial, peso_meta, peso_actual):
    """Kilos perdidos, kilos que faltan y fracción del camino recorrido (0 a 1)."""
    perdidos = peso_inicial - peso_actual
    faltan = max(peso_actual - peso_meta, Decimal("0"))
    total = peso_inicial - peso_meta
    fraccion = float(perdidos / total) if total > 0 else 1.0
    return {
        "perdidos": perdidos,
        "faltan": faltan,
        "fraccion": min(max(fraccion, 0.0), 1.0),
    }


def cambio_en_rango(valores):
    """Cambio entre la primera y la última medida de un rango.

    `valores` es un dict {fecha: medida} solo con los días medidos. Devuelve
    None si no hay medidas; con una sola, el cambio es 0 y `mediciones` es 1.
    """
    if not valores:
        return None
    fechas = sorted(valores)
    return {
        "desde": fechas[0],
        "hasta": fechas[-1],
        "mediciones": len(fechas),
        "cambio": valores[fechas[-1]] - valores[fechas[0]],
    }


# Proteína: Mifflin-St Jeor da las calorías, no la proteína. En déficit se
# recomienda al menos 1,2 g por kg de peso para conservar músculo; 1,6 g/kg es
# una referencia más alta, útil si además se hace ejercicio de fuerza.
PROTEINA_MINIMA_G_KG = Decimal("1.2")
PROTEINA_IDEAL_G_KG = Decimal("1.6")


def proteina_objetivo(peso):
    """Gramos de proteína al día: mínimo e ideal según el peso. None sin peso."""
    if peso is None:
        return None
    peso = Decimal(peso)
    return {
        "minimo": round(peso * PROTEINA_MINIMA_G_KG),
        "ideal": round(peso * PROTEINA_IDEAL_G_KG),
        "g_kg_minimo": PROTEINA_MINIMA_G_KG,
        "g_kg_ideal": PROTEINA_IDEAL_G_KG,
    }


def estado_proteina(total, objetivo):
    """Dónde está la proteína del día frente al mínimo y al ideal.

    estado es "bajo", "minimo" (ya pasó el mínimo) o "ideal"; faltan son los
    gramos hasta la siguiente meta (0 si llegó al ideal). total None cuenta como 0.
    """
    total = total or 0
    if total < objetivo["minimo"]:
        return {"estado": "bajo", "faltan": objetivo["minimo"] - total}
    if total < objetivo["ideal"]:
        return {"estado": "minimo", "faltan": objetivo["ideal"] - total}
    return {"estado": "ideal", "faltan": 0}


# Hora a partir de la cual se sugiere cada tipo de comida (los números son
# los de Comida.Tipo). El formulario de hoy lo preselecciona; se puede cambiar.
HORAS_POR_TIPO = [(18, 5), (15, 4), (12, 3), (10, 2), (0, 1)]


def tipo_por_hora(hora):
    """Tipo de comida que corresponde a una hora del día (0 a 23)."""
    return next(tipo for desde, tipo in HORAS_POR_TIPO if hora >= desde)


def inicio_de_periodo(fecha, periodo):
    """Primer día de la semana (lunes) o del mes de `fecha`."""
    if periodo == "semana":
        return lunes_de(fecha)
    if periodo == "mes":
        return fecha.replace(day=1)
    raise ValueError(f"Periodo desconocido: {periodo}")


def _promedio(valores):
    return sum(valores) / len(valores) if valores else None


def resumen_por_periodo(dias, periodo):
    """Agrupa filas diarias por semana o por mes.

    `dias` es una lista de dicts ordenada por fecha, con las claves `fecha`,
    `peso`, `pasos`, `calorias`, `proteina` y `proteina_minima` (None cuando no
    hay dato). Devuelve un dict por periodo con datos, en orden.
    """
    grupos = {}
    for dia in dias:
        grupos.setdefault(inicio_de_periodo(dia["fecha"], periodo), []).append(dia)
    resumen = []
    for inicio, filas in sorted(grupos.items()):
        con_comidas = [f for f in filas if f["calorias"] is not None]
        con_proteina = [f for f in filas if f["proteina"] is not None]
        pesos = [f["peso"] for f in filas if f["peso"] is not None]
        pasos = [f["pasos"] for f in filas if f["pasos"] is not None]
        resumen.append({
            "inicio": inicio,
            "dias_con_comidas": len(con_comidas),
            "calorias_total": sum(f["calorias"] for f in con_comidas),
            "calorias_promedio": _promedio([f["calorias"] for f in con_comidas]),
            "proteina_promedio": _promedio([f["proteina"] for f in con_proteina]),
            "dias_proteina_cumplida": sum(
                1 for f in con_proteina
                if f["proteina_minima"] is not None and f["proteina"] >= f["proteina_minima"]
            ),
            "peso_promedio": _promedio(pesos),
            "cambio_peso": pesos[-1] - pesos[0] if pesos else None,
            "pasos_promedio": _promedio(pasos),
        })
    return resumen


def hace_cuanto(momento, ahora):
    """Cuánto pasó desde `momento`, corto: "hace un momento", "hace 5 min",
    "hace 2 h", "ayer a las 21:04" o "el 3 de diciembre".

    Los dos datetimes en hora local; el formato de fecha lo pone el llamador
    solo en el último caso (devuelve None para que use su propio formato).
    """
    segundos = (ahora - momento).total_seconds()
    if segundos < 60:
        return "hace un momento"
    if segundos < 3600:
        return f"hace {int(segundos // 60)} min"
    if momento.date() == ahora.date():
        return f"hace {int(segundos // 3600)} h"
    if momento.date() == ahora.date() - timedelta(days=1):
        return f"ayer a las {momento:%H:%M}"
    return None
