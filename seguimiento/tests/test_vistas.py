from datetime import date, timedelta
from decimal import Decimal
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format

from seguimiento import calculos
from seguimiento.models import Comida, Perfil, RegistroDiario


def crear_usuario(nombre):
    usuario = User.objects.create_user(nombre, password="clave-de-prueba-123")
    Perfil.objects.create(
        usuario=usuario, peso_inicial=Decimal("90.0"), peso_meta=Decimal("80.0"), fecha_inicio=date(2026, 1, 1)
    )
    return usuario


def datos_perfil(**cambios):
    """POST válido del formulario de perfil, con datos inventados."""
    datos = {
        "first_name": "Ana", "email": "", "sexo": "F", "fecha_nacimiento": "1990-05-20", "altura_cm": "165",
        "peso_inicial": "92,5", "peso_meta": "75", "fecha_inicio": "2026-11-01", "meta_pasos": "8000",
    }
    return {**datos, **cambios}


class AccesoTests(TestCase):
    def test_sin_sesion_redirige_al_login(self):
        respuesta = self.client.get(reverse("inicio"))
        self.assertRedirects(respuesta, f"{reverse('entrar')}?next=/")

    def test_boton_de_tema_empieza_en_automatico_con_tres_iconos(self):
        respuesta = self.client.get(reverse("entrar"))
        self.assertContains(respuesta, 'data-modo="auto"')
        for icono in ("icono-auto", "icono-claro", "icono-oscuro"):
            self.assertContains(respuesta, f'class="{icono}"')

    def test_sin_perfil_pide_crearlo(self):
        self.client.force_login(User.objects.create_user("nuevo"))
        self.assertRedirects(self.client.get(reverse("inicio")), reverse("perfil"))

    def test_crear_perfil_acepta_coma_decimal(self):
        self.client.force_login(User.objects.create_user("nuevo"))
        respuesta = self.client.post(reverse("perfil"), datos_perfil())
        self.assertRedirects(respuesta, reverse("inicio"))
        self.assertEqual(Perfil.objects.get().peso_inicial, Decimal("92.5"))

    def test_meta_mayor_que_inicio_es_invalida(self):
        self.client.force_login(User.objects.create_user("nuevo"))
        respuesta = self.client.post(reverse("perfil"), datos_perfil(peso_inicial="80", peso_meta="85"))
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(Perfil.objects.exists())


class AislamientoTests(TestCase):
    """Cada usuario solo ve y modifica sus propios datos."""

    def setUp(self):
        self.ana = crear_usuario("ana")
        self.beto = crear_usuario("beto")
        self.hoy = timezone.localdate()
        RegistroDiario.objects.create(usuario=self.beto, fecha=self.hoy, peso=Decimal("123.4"), pasos=4321)
        self.comida_beto = Comida.objects.create(tipo=Comida.Tipo.ALMUERZO, usuario=self.beto, fecha=self.hoy, calorias=777, descripcion="arepa")
        self.client.force_login(self.ana)

    def test_no_ve_datos_ajenos(self):
        for url in [reverse("inicio"), reverse("historial"), reverse("dia", args=[self.hoy.isoformat()]),
                    reverse("graficas") + "?rango=todo"]:
            contenido = self.client.get(url).content.decode()
            self.assertNotIn("123,4", contenido, url)
            self.assertNotIn("arepa", contenido, url)
            self.assertNotIn("777", contenido, url)

    def test_no_puede_borrar_comida_ajena(self):
        respuesta = self.client.post(reverse("borrar_comida", args=[self.comida_beto.pk]))
        self.assertEqual(respuesta.status_code, 404)
        self.assertTrue(Comida.objects.filter(pk=self.comida_beto.pk).exists())

    def test_borrar_dia_solo_borra_lo_propio(self):
        Comida.objects.create(tipo=Comida.Tipo.ALMUERZO, usuario=self.ana, fecha=self.hoy, calorias=500)
        self.client.post(reverse("borrar_dia", args=[self.hoy.isoformat()]))
        self.assertFalse(Comida.objects.filter(usuario=self.ana).exists())
        self.assertTrue(RegistroDiario.objects.filter(usuario=self.beto).exists())
        self.assertTrue(Comida.objects.filter(usuario=self.beto).exists())

    def test_guardar_dia_crea_registro_propio(self):
        self.client.post(reverse("dia", args=[self.hoy.isoformat()]), {"peso": "88,4", "pasos": "9000"})
        registro = RegistroDiario.objects.get(usuario=self.ana)
        self.assertEqual(registro.peso, Decimal("88.4"))
        self.assertEqual(RegistroDiario.objects.get(usuario=self.beto).peso, Decimal("123.4"))


class DiaTests(TestCase):
    def setUp(self):
        self.usuario = crear_usuario("ana")
        self.client.force_login(self.usuario)
        self.hoy = timezone.localdate()
        self.url = reverse("dia", args=[self.hoy.isoformat()])

    def test_registrar_hoy_lleva_al_dia_de_hoy(self):
        self.assertRedirects(self.client.get(reverse("hoy")), self.url)

    def proteina_del_dia(self, gramos):
        # Con 90 kg el mínimo es 108 g y el ideal 144 g.
        Comida.objects.create(tipo=Comida.Tipo.ALMUERZO, usuario=self.usuario, fecha=self.hoy, calorias=500,
                              proteina=Decimal(gramos))
        return self.client.get(self.url)

    def test_proteina_bajo_el_minimo(self):
        respuesta = self.proteina_del_dia("80")
        self.assertContains(respuesta, "Faltan 28 g para el mínimo.")
        self.assertNotContains(respuesta, 'class="logro"')
        self.assertContains(respuesta, "Mín. 108")
        self.assertContains(respuesta, "Ideal 144")

    def test_proteina_entre_el_minimo_y_el_ideal(self):
        respuesta = self.proteina_del_dia("120.5")
        self.assertContains(respuesta, "Faltan 23,5 g para el ideal.")
        self.assertContains(respuesta, 'class="logro"')

    def test_proteina_sobre_el_ideal(self):
        respuesta = self.proteina_del_dia("150")
        self.assertContains(respuesta, "Llegaste al ideal del día.")
        self.assertEqual(respuesta.context["proteina_estado"]["estado"], "ideal")

    def test_dia_sin_proteina_anotada_muestra_cero(self):
        respuesta = self.client.get(self.url)
        self.assertEqual(respuesta.context["total_proteina"], 0)
        self.assertContains(respuesta, "Faltan 108 g para el mínimo.")

    def test_dia_muestra_el_porcentaje_de_proteina_del_ideal(self):
        # Mínimo 108 g e ideal 144 g con 90 kg: 72 g es el 50 % del ideal, aún bajo el mínimo.
        Comida.objects.create(tipo=Comida.Tipo.ALMUERZO, usuario=self.usuario, fecha=self.hoy, calorias=500,
                              proteina=Decimal("72"))
        respuesta = self.client.get(self.url)
        self.assertContains(
            respuesta,
            '<span class="resumen-meta resumen-meta-neutra"><span class="resumen-porcentaje">50<small>%</small></span>'
            '<span class="resumen-detalle">del ideal</span></span>',
            html=True,
        )

    def test_guardar_dos_veces_edita_el_mismo_registro(self):
        self.client.post(self.url, {"peso": "88"})
        self.client.post(self.url, {"peso": "88", "pasos": "7000"})
        self.assertEqual(RegistroDiario.objects.count(), 1)
        self.assertEqual(RegistroDiario.objects.get().pasos, 7000)

    def test_formulario_vacio_no_guarda(self):
        respuesta = self.client.post(self.url, {})
        self.assertContains(respuesta, "Escribe al menos un dato")
        self.assertFalse(RegistroDiario.objects.exists())

    def test_guarda_las_medidas_del_cuerpo(self):
        medidas = {
            "pecho": "95,5", "cuello": "34", "brazo": "28", "antebrazo": "24,5",
            "cintura": "80", "cadera": "100", "muslo": "55", "pantorrilla": "36",
        }
        self.client.post(self.url, medidas)
        registro = RegistroDiario.objects.get()
        self.assertEqual(registro.pecho, Decimal("95.5"))
        self.assertEqual(registro.antebrazo, Decimal("24.5"))
        self.assertEqual(registro.pantorrilla, Decimal("36"))
        respuesta = self.client.get(self.url)
        self.assertContains(respuesta, '<details class="medidas" open>')
        self.assertContains(respuesta, "8 de 8 en cm")
        self.assertContains(respuesta, 'value="95,5"')
        self.assertContains(respuesta, 'value="100"')

    def test_una_sola_medida_basta_para_guardar_el_dia(self):
        self.client.post(self.url, {"pantorrilla": "36"})
        self.assertEqual(RegistroDiario.objects.get().pantorrilla, Decimal("36"))

    def test_medida_fuera_de_rango_abre_el_desplegable(self):
        respuesta = self.client.post(self.url, {"peso": "88", "brazo": "5"})
        self.assertFalse(RegistroDiario.objects.exists())
        self.assertTrue(respuesta.context["form"].errors["brazo"])
        self.assertContains(respuesta, '<details class="medidas" open>')

    def test_pecho_rechaza_un_valor_irreal(self):
        respuesta = self.client.post(self.url, {"pecho": "10,5"})
        self.assertFalse(RegistroDiario.objects.exists())
        self.assertContains(respuesta, "Mínimo 40 cm.")

    def test_demasiados_decimales_da_un_mensaje_corto(self):
        respuesta = self.client.post(self.url, {"cintura": "80,55"})
        self.assertContains(respuesta, "Usa un solo decimal.")

    def test_errores_de_medidas_van_debajo_de_la_figura(self):
        respuesta = self.client.post(self.url, {"brazo": "5"})
        # El campo se llama brazo, pero en pantalla es el bíceps.
        self.assertContains(respuesta, '<p class="campo-error">Bíceps: Mínimo 10 cm.</p>', html=True)

    def test_peso_se_muestra_sin_ceros_de_mas(self):
        RegistroDiario.objects.create(usuario=self.usuario, fecha=self.hoy, peso=Decimal("88.0"))
        self.assertContains(self.client.get(self.url), 'value="88"')
        RegistroDiario.objects.filter(usuario=self.usuario).update(peso=Decimal("87.5"))
        self.assertContains(self.client.get(self.url), 'value="87,5"')

    def test_el_contador_no_cuenta_medidas_invalidas(self):
        respuesta = self.client.post(self.url, {"cintura": "80", "brazo": "5"})
        self.assertContains(respuesta, "1 de 8 en cm")

    def test_sin_datos_el_desplegable_sale_cerrado(self):
        RegistroDiario.objects.create(usuario=self.usuario, fecha=self.hoy, pasos=7000)
        respuesta = self.client.get(self.url)
        self.assertContains(respuesta, '<details class="medidas">')
        self.assertContains(respuesta, "Opcionales")

    def test_con_peso_el_desplegable_sale_abierto(self):
        # El peso está dentro de «Medidas y peso»: si ya se anotó, se ve sin tocar nada.
        RegistroDiario.objects.create(usuario=self.usuario, fecha=self.hoy, peso=Decimal("88"))
        respuesta = self.client.get(self.url)
        self.assertContains(respuesta, '<details class="medidas" open>')
        self.assertContains(respuesta, "Opcionales")

    def test_error_en_el_peso_abre_el_desplegable(self):
        respuesta = self.client.post(self.url, {"peso": "abc"})
        self.assertContains(respuesta, '<details class="medidas" open>')

    def test_biceps_va_a_la_derecha_y_la_figura_tiene_un_anillo_por_medida(self):
        respuesta = self.client.get(self.url)
        self.assertEqual([c.name for c in respuesta.context["form"].medidas_derecha][0], "brazo")
        self.assertContains(respuesta, '<label for="id_brazo">Bíceps')
        for medida in ("cuello", "pecho", "antebrazo", "muslo", "brazo", "cintura", "cadera", "pantorrilla"):
            self.assertContains(respuesta, f"anillo anillo-{medida}")

    def test_suma_calorias_del_dia(self):
        url = reverse("agregar_comida", args=[self.hoy.isoformat()])
        self.client.post(url, {"tipo": "1", "calorias": "450", "descripcion": "Desayuno"})
        self.client.post(url, {"tipo": "3", "calorias": "700"})
        self.assertEqual(self.client.get(self.url).context["total_calorias"], 1150)

    def test_dia_futuro_no_existe(self):
        manana = (self.hoy + timedelta(days=1)).isoformat()
        self.assertEqual(self.client.get(reverse("dia", args=[manana])).status_code, 404)
        self.assertEqual(self.client.get(reverse("dia", args=["no-es-fecha"])).status_code, 404)


class ResumenYGraficasTests(TestCase):
    def setUp(self):
        self.usuario = crear_usuario("ana")
        self.client.force_login(self.usuario)
        self.hoy = timezone.localdate()

    def test_resumen_usa_el_ultimo_pesaje(self):
        RegistroDiario.objects.create(usuario=self.usuario, fecha=self.hoy - timedelta(days=3), peso=Decimal("87"))
        RegistroDiario.objects.create(usuario=self.usuario, fecha=self.hoy - timedelta(days=1), peso=Decimal("86.5"))
        RegistroDiario.objects.create(usuario=self.usuario, fecha=self.hoy, pasos=5000)
        contexto = self.client.get(reverse("inicio")).context
        self.assertEqual(contexto["peso_actual"], Decimal("86.5"))
        self.assertEqual(contexto["progreso"]["perdidos"], Decimal("3.5"))
        self.assertEqual(contexto["progreso"]["faltan"], Decimal("6.5"))

    def test_graficas_traen_un_valor_por_dia_del_rango(self):
        RegistroDiario.objects.create(usuario=self.usuario, fecha=self.hoy, peso=Decimal("88"), pasos=9000)
        Comida.objects.create(tipo=Comida.Tipo.ALMUERZO, usuario=self.usuario, fecha=self.hoy, calorias=1200)
        datos = self.client.get(reverse("graficas") + "?rango=30").context["datos"]
        self.assertEqual(len(datos["fechas"]), 30)
        self.assertEqual(datos["peso"][-1], 88.0)
        self.assertEqual(datos["pasos"][-1], 9000)
        self.assertEqual(datos["calorias"][-1], 1200)
        self.assertEqual(datos["meta_peso"], 80.0)


class CorreccionesTests(TestCase):
    def setUp(self):
        self.usuario = crear_usuario("ana")
        self.client.force_login(self.usuario)
        self.hoy = timezone.localdate()

    def test_editar_perfil_conserva_la_fecha_de_inicio(self):
        form = self.client.get(reverse("perfil")).context["form"]
        self.assertEqual(form["fecha_inicio"].value(), date(2026, 1, 1))

    def test_idioma_no_depende_del_navegador(self):
        RegistroDiario.objects.create(usuario=self.usuario, fecha=self.hoy, peso=Decimal("85.5"))
        respuesta = self.client.get(reverse("inicio"), HTTP_ACCEPT_LANGUAGE="en-US")
        self.assertContains(respuesta, "85,5")

    def test_editar_comida_propia(self):
        comida = Comida.objects.create(tipo=Comida.Tipo.ALMUERZO, usuario=self.usuario, fecha=self.hoy, calorias=500)
        respuesta = self.client.post(reverse("editar_comida", args=[comida.pk]), {"tipo": "3", "calorias": "650", "descripcion": "Almuerzo"})
        self.assertRedirects(respuesta, reverse("dia", args=[self.hoy.isoformat()]))
        comida.refresh_from_db()
        self.assertEqual((comida.calorias, comida.descripcion), (650, "Almuerzo"))

    def test_descripcion_larga_de_comida(self):
        url = reverse("agregar_comida", args=[self.hoy.isoformat()])
        self.client.post(url, {"tipo": "1", "calorias": "500", "descripcion": "a" * 250})
        self.assertEqual(Comida.objects.get().descripcion, "a" * 250)
        respuesta = self.client.post(url, {"tipo": "1", "calorias": "500", "descripcion": "a" * 251})
        self.assertContains(respuesta, "250 caracteres")
        self.assertEqual(Comida.objects.count(), 1)

    def test_no_puede_editar_comida_ajena(self):
        ajena = Comida.objects.create(tipo=Comida.Tipo.ALMUERZO, usuario=crear_usuario("beto"), fecha=self.hoy, calorias=500)
        url = reverse("editar_comida", args=[ajena.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, {"calorias": "1"}).status_code, 404)
        ajena.refresh_from_db()
        self.assertEqual(ajena.calorias, 500)

    def test_fecha_extrema_da_404(self):
        self.assertEqual(self.client.get(reverse("dia", args=["0001-01-01"])).status_code, 404)

    def test_envio_doble_del_mismo_formulario_no_duplica(self):
        url = reverse("dia", args=[self.hoy.isoformat()])
        # Ambos envíos parten de la página sin registro, como un doble toque.
        self.client.post(url, {"peso": "88"})
        self.client.post(url, {"peso": "87,5"})
        self.assertEqual(RegistroDiario.objects.get().peso, Decimal("87.5"))

    def test_sin_pesajes_dentro_del_rango_no_dibuja_peso(self):
        RegistroDiario.objects.create(usuario=self.usuario, fecha=self.hoy - timedelta(days=31), peso=Decimal("88"))
        self.assertFalse(self.client.get(reverse("graficas") + "?rango=30").context["hay_peso"])


class ContrasenaTests(TestCase):
    def setUp(self):
        self.usuario = crear_usuario("ana")
        self.client.force_login(self.usuario)
        self.url = reverse("cambiar_contrasena")

    def test_cambiar_contrasena_mantiene_la_sesion(self):
        datos = {
            "old_password": "clave-de-prueba-123",
            "new_password1": "otra-clave-segura-456",
            "new_password2": "otra-clave-segura-456",
        }
        self.assertRedirects(self.client.post(self.url, datos), reverse("perfil"))
        self.usuario.refresh_from_db()
        self.assertTrue(self.usuario.check_password("otra-clave-segura-456"))
        self.assertEqual(self.client.get(reverse("inicio")).status_code, 200)

    def test_contrasena_actual_equivocada_no_cambia(self):
        datos = {
            "old_password": "no-es-esta",
            "new_password1": "otra-clave-segura-456",
            "new_password2": "otra-clave-segura-456",
        }
        self.assertEqual(self.client.post(self.url, datos).status_code, 200)
        self.usuario.refresh_from_db()
        self.assertTrue(self.usuario.check_password("clave-de-prueba-123"))

    def test_sin_sesion_redirige_al_login(self):
        self.client.logout()
        respuesta = self.client.get(self.url)
        self.assertRedirects(respuesta, f"{reverse('entrar')}?next={self.url}")


class DatosPerfilTests(TestCase):
    def setUp(self):
        self.usuario = crear_usuario("ana")
        self.client.force_login(self.usuario)

    def test_guarda_datos_personales_y_muestra_la_edad(self):
        respuesta = self.client.post(reverse("perfil"), datos_perfil(email="ana@ejemplo.com"))
        self.assertRedirects(respuesta, reverse("perfil"))
        self.usuario.refresh_from_db()
        perfil = self.usuario.perfil
        self.assertEqual((self.usuario.first_name, self.usuario.email), ("Ana", "ana@ejemplo.com"))
        self.assertEqual((perfil.sexo, perfil.altura_cm, perfil.fecha_nacimiento), ("F", 165, date(1990, 5, 20)))
        hoy = timezone.localdate()
        self.assertEqual(self.client.get(reverse("perfil")).context["edad"], calculos.edad(date(1990, 5, 20), hoy))

    def test_fecha_de_nacimiento_futura_es_invalida(self):
        manana = (timezone.localdate() + timedelta(days=1)).isoformat()
        respuesta = self.client.post(reverse("perfil"), datos_perfil(fecha_nacimiento=manana))
        self.assertContains(respuesta, "Revisa la fecha de nacimiento")
        self.assertIsNone(Perfil.objects.get().fecha_nacimiento)

    def test_nombre_y_datos_nuevos_son_obligatorios(self):
        respuesta = self.client.post(reverse("perfil"), datos_perfil(first_name="", sexo="", altura_cm=""))
        self.assertEqual(respuesta.status_code, 200)
        for campo in ("sexo", "altura_cm"):
            self.assertTrue(respuesta.context["form"].has_error(campo))
        self.assertTrue(respuesta.context["usuario_form"].has_error("first_name"))

    def test_envio_con_errores_no_cambia_el_resumen(self):
        respuesta = self.client.post(reverse("perfil"), datos_perfil(first_name="Pepe", altura_cm="50"))
        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(respuesta.context["faltan_datos"])
        self.assertIsNone(respuesta.context["edad"])
        self.assertContains(respuesta, "Salir de ana")

    def test_perfil_viejo_sin_datos_nuevos_sigue_funcionando(self):
        self.assertEqual(self.client.get(reverse("inicio")).status_code, 200)
        contexto = self.client.get(reverse("perfil")).context
        self.assertTrue(contexto["faltan_datos"])
        self.assertIsNone(contexto["edad"])


def completar_perfil(usuario):
    """Agrega los datos para calcular calorías y devuelve el objetivo con el peso inicial (90 kg)."""
    perfil = usuario.perfil
    perfil.sexo, perfil.altura_cm = "F", 165
    perfil.fecha_nacimiento = date(1990, 5, 20)
    perfil.save()
    edad = calculos.edad(perfil.fecha_nacimiento, timezone.localdate())
    return calculos.calorias_objetivo("F", Decimal("90"), 165, edad)["objetivo"]


class CaloriasObjetivoVistasTests(TestCase):
    def setUp(self):
        self.usuario = crear_usuario("ana")
        self.objetivo = completar_perfil(self.usuario)
        self.client.force_login(self.usuario)
        self.hoy = timezone.localdate()

    def test_inicio_muestra_lo_que_queda_del_objetivo(self):
        Comida.objects.create(tipo=Comida.Tipo.ALMUERZO, usuario=self.usuario, fecha=self.hoy, calorias=600)
        respuesta = self.client.get(reverse("inicio"))
        self.assertEqual(respuesta.context["total_calorias"], 600)
        self.assertEqual(respuesta.context["restan"], self.objetivo - 600)
        self.assertContains(respuesta, "kcal restantes")

    def test_dia_compara_el_total_con_el_objetivo(self):
        Comida.objects.create(tipo=Comida.Tipo.ALMUERZO, usuario=self.usuario, fecha=self.hoy, calorias=3000)
        respuesta = self.client.get(reverse("dia", args=[self.hoy.isoformat()]))
        # La app separa los miles con punto.
        objetivo = f"{self.objetivo:,}".replace(",", ".")
        self.assertContains(respuesta, f"3.000 de {objetivo} kcal")

    def test_dia_muestra_las_kcal_restantes(self):
        Comida.objects.create(tipo=Comida.Tipo.ALMUERZO, usuario=self.usuario, fecha=self.hoy, calorias=500)
        respuesta = self.client.get(reverse("dia", args=[self.hoy.isoformat()]))
        self.assertEqual(respuesta.context["restan"], self.objetivo - 500)
        self.assertContains(respuesta, "kcal restantes")
        self.assertNotContains(respuesta, "avance-pasado")

    def test_dia_pasado_del_objetivo_muestra_las_kcal_de_mas(self):
        Comida.objects.create(tipo=Comida.Tipo.ALMUERZO, usuario=self.usuario, fecha=self.hoy, calorias=3000)
        respuesta = self.client.get(reverse("dia", args=[self.hoy.isoformat()]))
        self.assertEqual(respuesta.context["restan"], self.objetivo - 3000)
        self.assertContains(respuesta, "kcal de más")
        self.assertContains(respuesta, "avance-pasado")

    def test_dia_sin_activas_no_marca_la_base(self):
        respuesta = self.client.get(reverse("dia", args=[self.hoy.isoformat()]))
        self.assertNotContains(respuesta, "Base ")
        self.assertNotRegex(respuesta.content.decode(), r"\+[0-9.]+ activas")

    def test_dia_sin_datos_del_perfil_invita_a_completarlo(self):
        perfil = self.usuario.perfil
        perfil.altura_cm = None
        perfil.save()
        Comida.objects.create(tipo=Comida.Tipo.ALMUERZO, usuario=self.usuario, fecha=self.hoy, calorias=500)
        respuesta = self.client.get(reverse("dia", args=[self.hoy.isoformat()]))
        self.assertIsNone(respuesta.context["restan"])
        self.assertContains(respuesta, "kcal consumidas")
        self.assertContains(respuesta, "Completa tu perfil")

    def test_usa_el_ultimo_pesaje(self):
        RegistroDiario.objects.create(usuario=self.usuario, fecha=self.hoy, peso=Decimal("80"))
        edad = calculos.edad(date(1990, 5, 20), self.hoy)
        esperado = calculos.calorias_objetivo("F", Decimal("80"), 165, edad)
        self.assertEqual(self.client.get(reverse("perfil")).context["calorias"], esperado)

    def test_sin_datos_del_perfil_invita_a_completarlo(self):
        perfil = self.usuario.perfil
        perfil.altura_cm = None
        perfil.save()
        respuesta = self.client.get(reverse("inicio"))
        self.assertIsNone(respuesta.context["calorias"])
        self.assertContains(respuesta, "Completa tu perfil")


class CaloriasActivasTests(TestCase):
    def setUp(self):
        self.usuario = crear_usuario("ana")
        self.objetivo = completar_perfil(self.usuario)
        self.client.force_login(self.usuario)
        self.hoy = timezone.localdate()
        self.url = reverse("dia", args=[self.hoy.isoformat()])

    def test_guardar_solo_calorias_activas(self):
        self.assertRedirects(self.client.post(self.url, {"calorias_activas": "350"}), self.url)
        self.assertEqual(RegistroDiario.objects.get().calorias_activas, 350)

    def test_las_activas_se_suman_al_objetivo_del_dia(self):
        RegistroDiario.objects.create(usuario=self.usuario, fecha=self.hoy, calorias_activas=350)
        Comida.objects.create(tipo=Comida.Tipo.ALMUERZO, usuario=self.usuario, fecha=self.hoy, calorias=500)
        respuesta = self.client.get(self.url)
        self.assertEqual(respuesta.context["objetivo"], self.objetivo + 350)
        self.assertContains(respuesta, "500 de " + f"{self.objetivo + 350:,}".replace(",", ".") + " kcal")
        # La barra marca dónde termina la base y cuánto suman las activas.
        self.assertContains(respuesta, "Base " + f"{self.objetivo:,}".replace(",", "."))
        self.assertContains(respuesta, "+350 activas")
        self.assertEqual(self.client.get(reverse("inicio")).context["restan"], self.objetivo + 350 - 500)

    def test_historial_muestra_las_activas(self):
        RegistroDiario.objects.create(usuario=self.usuario, fecha=self.hoy, pasos=8000, calorias_activas=350)
        dia = self.client.get(reverse("historial")).context["pagina"][0]["dias"][0]
        self.assertEqual((dia["pasos"], dia["activas"]), (8000, 350))

    def test_historial_suma_las_activas_al_objetivo_y_marca_el_exceso(self):
        RegistroDiario.objects.create(usuario=self.usuario, fecha=self.hoy, calorias_activas=350)
        Comida.objects.create(tipo=Comida.Tipo.ALMUERZO, usuario=self.usuario, fecha=self.hoy,
                              calorias=self.objetivo + 400)
        respuesta = self.client.get(reverse("historial"))
        dia = respuesta.context["pagina"][0]["dias"][0]
        self.assertEqual(dia["objetivo"], self.objetivo + 350)
        self.assertEqual(dia["exceso"], 50)
        self.assertContains(respuesta, '<span class="historial-exceso">+50</span>', html=True)
        self.assertContains(respuesta, "avance-pasado")

    def test_historial_dentro_del_objetivo_no_marca_exceso(self):
        Comida.objects.create(tipo=Comida.Tipo.ALMUERZO, usuario=self.usuario, fecha=self.hoy, calorias=500)
        respuesta = self.client.get(reverse("historial"))
        self.assertIsNone(respuesta.context["pagina"][0]["dias"][0]["exceso"])
        self.assertNotContains(respuesta, "avance-pasado")


class HistorialTests(TestCase):
    def setUp(self):
        self.usuario = crear_usuario("ana")
        self.client.force_login(self.usuario)
        self.hoy = timezone.localdate()
        self.lunes = calculos.lunes_de(self.hoy)
        self.url = reverse("historial")

    def test_agrupa_por_semana_con_promedios(self):
        RegistroDiario.objects.create(usuario=self.usuario, fecha=self.lunes, pasos=6000)
        RegistroDiario.objects.create(usuario=self.usuario, fecha=self.lunes - timedelta(days=1), pasos=9000)
        RegistroDiario.objects.create(usuario=self.usuario, fecha=self.lunes - timedelta(days=2), pasos=7000)
        Comida.objects.create(tipo=Comida.Tipo.CENA, usuario=self.usuario, fecha=self.lunes - timedelta(days=1),
                              calorias=2000)
        semanas = self.client.get(self.url).context["pagina"].object_list
        self.assertEqual([s["titulo"] for s in semanas], ["Esta semana", "Semana pasada"])
        self.assertEqual(semanas[1]["promedio_pasos"], 8000)
        self.assertEqual(semanas[1]["promedio_kcal"], 2000)
        self.assertIsNone(semanas[0]["promedio_kcal"])

    def test_semanas_anteriores_se_nombran_por_fechas(self):
        lunes = self.lunes - timedelta(days=21)
        RegistroDiario.objects.create(usuario=self.usuario, fecha=lunes, pasos=6000)
        domingo = lunes + timedelta(days=6)
        esperado = (f"{lunes.day} – {date_format(domingo, 'j b')}" if lunes.month == domingo.month
                    else f"{date_format(lunes, 'j b')} – {date_format(domingo, 'j b')}")
        if domingo.year != self.hoy.year:
            esperado += f" {domingo.year}"
        self.assertContains(self.client.get(self.url), esperado)

    def test_cambio_de_peso_frente_al_pesaje_anterior(self):
        RegistroDiario.objects.create(usuario=self.usuario, fecha=self.hoy - timedelta(days=5), peso=Decimal("89.3"))
        RegistroDiario.objects.create(usuario=self.usuario, fecha=self.hoy - timedelta(days=3), pasos=5000)
        RegistroDiario.objects.create(usuario=self.usuario, fecha=self.hoy, peso=Decimal("88.7"))
        respuesta = self.client.get(self.url)
        dias = [d for s in respuesta.context["pagina"] for d in s["dias"]]
        self.assertEqual(dias[0]["cambio_peso"], Decimal("-0.6"))
        self.assertIsNone(dias[-1]["cambio_peso"])  # el primer pesaje no tiene con qué compararse
        self.assertContains(respuesta, "88,7 kg")
        self.assertContains(respuesta, '<span class="cambio-baja">')

    def test_proteina_cumplida_se_marca(self):
        Comida.objects.create(tipo=Comida.Tipo.CENA, usuario=self.usuario, fecha=self.hoy, calorias=900,
                              proteina=Decimal("120"))
        self.assertContains(self.client.get(self.url), "historial-proteina cumplida")

    def test_sin_perfil_completo_no_hay_objetivo_ni_barra(self):
        Comida.objects.create(tipo=Comida.Tipo.CENA, usuario=self.usuario, fecha=self.hoy, calorias=900)
        respuesta = self.client.get(self.url)
        self.assertIsNone(respuesta.context["pagina"][0]["dias"][0]["objetivo"])
        self.assertContains(respuesta, "<strong>900</strong> kcal")
        self.assertNotContains(respuesta, "avance-fino")

    def test_dia_solo_con_medidas(self):
        RegistroDiario.objects.create(usuario=self.usuario, fecha=self.hoy, cintura=Decimal("90"))
        self.assertContains(self.client.get(self.url), "Solo medidas")

    def test_pagina_por_semanas_sin_partirlas(self):
        for semana in range(10):
            for dia in range(2):
                RegistroDiario.objects.create(usuario=self.usuario,
                                              fecha=self.lunes - timedelta(days=7 * semana - dia), pasos=5000)
        primera = self.client.get(self.url).context["pagina"]
        segunda = self.client.get(self.url + "?pagina=2").context["pagina"]
        self.assertEqual((len(primera), len(segunda)), (8, 2))
        self.assertTrue(all(len(s["dias"]) == 2 for s in [*primera, *segunda]))


class GraficaCaloriasTests(TestCase):
    def setUp(self):
        self.usuario = crear_usuario("ana")
        self.client.force_login(self.usuario)
        self.hoy = timezone.localdate()
        self.url = reverse("graficas") + "?rango=30"

    def test_objetivo_de_cada_dia_suma_las_activas(self):
        objetivo = completar_perfil(self.usuario)
        ayer = self.hoy - timedelta(days=1)
        RegistroDiario.objects.create(usuario=self.usuario, fecha=ayer, calorias_activas=400)
        Comida.objects.create(tipo=Comida.Tipo.ALMUERZO, usuario=self.usuario, fecha=ayer, calorias=objetivo + 300)
        Comida.objects.create(tipo=Comida.Tipo.ALMUERZO, usuario=self.usuario, fecha=self.hoy, calorias=objetivo + 300)
        anteayer = self.hoy - timedelta(days=2)
        Comida.objects.create(tipo=Comida.Tipo.ALMUERZO, usuario=self.usuario, fecha=anteayer, calorias=objetivo + 300)
        contexto = self.client.get(self.url).context
        self.assertEqual(contexto["datos"]["objetivo_calorias"][-2:], [objetivo + 400, objetivo])
        # Ayer las activas lo dejan dentro, anteayer se pasó y hoy no cuenta porque no ha terminado.
        self.assertEqual(contexto["en_objetivo"], {"dentro": 1, "con_comidas": 2})

    def test_la_linea_usa_el_ultimo_pesaje(self):
        completar_perfil(self.usuario)
        RegistroDiario.objects.create(usuario=self.usuario, fecha=self.hoy, peso=Decimal("80"))
        esperado = calculos.calorias_objetivo("F", Decimal("80"), 165, calculos.edad(date(1990, 5, 20), self.hoy))
        objetivos = self.client.get(self.url).context["datos"]["objetivo_calorias"]
        self.assertEqual(objetivos[-1], esperado["objetivo"])

    def test_sin_datos_del_perfil_no_hay_linea_de_objetivo(self):
        Comida.objects.create(tipo=Comida.Tipo.ALMUERZO, usuario=self.usuario, fecha=self.hoy, calorias=1500)
        respuesta = self.client.get(self.url)
        self.assertIsNone(respuesta.context["datos"]["objetivo_calorias"])
        self.assertContains(respuesta, "para ver tu objetivo en la gráfica")


class GraficaMedidasTests(TestCase):
    def setUp(self):
        self.usuario = crear_usuario("ana")
        self.client.force_login(self.usuario)
        self.hoy = timezone.localdate()
        self.url = reverse("graficas") + "?rango=30"

    def medir(self, dias_atras, **medidas):
        RegistroDiario.objects.create(usuario=self.usuario, fecha=self.hoy - timedelta(days=dias_atras), **medidas)

    def test_solo_trae_las_medidas_con_datos_y_cintura_primero(self):
        self.medir(10, muslo=Decimal("55"), cintura=Decimal("82.5"))
        self.medir(2, cintura=Decimal("80"))
        self.medir(1, peso=Decimal("88"))
        medidas = self.client.get(self.url).context["datos"]["medidas"]
        self.assertEqual([m["clave"] for m in medidas], ["cintura", "muslo"])
        self.assertEqual(medidas[0]["valores"][-3], 80.0)
        self.assertIsNone(medidas[0]["valores"][-1])
        self.assertEqual(len(medidas[0]["valores"]), 30)

    def test_el_resumen_compara_la_primera_y_la_ultima_medida_del_rango(self):
        self.medir(10, cintura=Decimal("82.5"))
        self.medir(2, cintura=Decimal("80"))
        respuesta = self.client.get(self.url)
        desde = date_format(self.hoy - timedelta(days=10), r"j \d\e F").lower()
        hasta = date_format(self.hoy - timedelta(days=2), r"j \d\e F").lower()
        self.assertContains(respuesta, f"Cintura: −2,5 cm entre el {desde} y el {hasta}.")

    def test_la_medida_de_la_url_queda_elegida_y_pasa_a_los_enlaces_de_rango(self):
        self.medir(10, cintura=Decimal("82.5"), cadera=Decimal("101"))
        self.medir(2, cadera=Decimal("100"))
        respuesta = self.client.get(self.url + "&medida=cadera")
        self.assertEqual(respuesta.context["datos"]["medida_elegida"], 1)
        self.assertContains(respuesta, "Cadera: −1 cm")
        self.assertContains(respuesta, 'href="?rango=90&amp;medida=cadera"')
        self.assertRegex(respuesta.content.decode(), r'data-clave="cadera"\s+aria-checked="true"')
        self.assertContains(respuesta, 'aria-checked="true"', count=1)

    def test_una_medida_desconocida_en_la_url_elige_la_primera(self):
        self.medir(2, cadera=Decimal("100"))
        respuesta = self.client.get(self.url + "&medida=nariz")
        self.assertEqual(respuesta.context["datos"]["medida_elegida"], 0)
        self.assertEqual(respuesta.context["medida_actual"]["clave"], "cadera")

    def test_en_todo_el_historial_la_fecha_de_otro_ano_lleva_el_ano(self):
        self.medir(400, cintura=Decimal("90"))
        self.medir(0, cintura=Decimal("82"))
        hace_un_ano = date_format(self.hoy - timedelta(days=400), r"j \d\e F \d\e Y").lower()
        respuesta = self.client.get(reverse("graficas") + "?rango=todo")
        self.assertContains(respuesta, f"Cintura: −8 cm entre el {hace_un_ano} y hoy.")

    def test_con_una_sola_medida_lo_dice(self):
        self.medir(3, cadera=Decimal("100"))
        self.assertContains(self.client.get(self.url), "Solo hay una medida de cadera en este rango")

    def test_no_cuenta_medidas_fuera_del_rango(self):
        # El rango de 30 días trae 6 días antes para el promedio del peso; las medidas no los usan.
        self.medir(32, cintura=Decimal("90"))
        self.medir(2, cintura=Decimal("80"))
        medidas = self.client.get(self.url).context["datos"]["medidas"]
        self.assertIn("Solo hay una medida", medidas[0]["resumen"])

    def test_sin_medidas_invita_a_anotarlas(self):
        self.medir(1, peso=Decimal("88"))
        respuesta = self.client.get(self.url)
        self.assertEqual(respuesta.context["datos"]["medidas"], [])
        self.assertContains(respuesta, "Sin medidas en este rango.")
        self.assertNotContains(respuesta, "grafica-medidas")

    def test_no_muestra_medidas_de_otra_persona(self):
        otra = crear_usuario("bea")
        RegistroDiario.objects.create(usuario=otra, fecha=self.hoy, cintura=Decimal("70"))
        self.assertEqual(self.client.get(self.url).context["datos"]["medidas"], [])


class InicioNombreTests(TestCase):
    def setUp(self):
        self.usuario = crear_usuario("ana")
        self.client.force_login(self.usuario)

    def test_saluda_por_el_nombre_sin_la_edad(self):
        self.usuario.first_name = "Ana"
        self.usuario.save()
        completar_perfil(self.usuario)
        respuesta = self.client.get(reverse("inicio"))
        self.assertContains(respuesta, '<h1 class="saludo">Hola, Ana</h1>', html=True)
        self.assertNotContains(respuesta, "años")

    def test_sin_nombre_usa_el_usuario(self):
        respuesta = self.client.get(reverse("inicio"))
        self.assertContains(respuesta, '<h1 class="saludo">Hola, ana</h1>', html=True)


class CaloriasSemanaVistasTests(TestCase):
    def setUp(self):
        self.usuario = crear_usuario("ana")
        self.client.force_login(self.usuario)
        self.hoy = timezone.localdate()
        self.lunes = self.hoy - timedelta(days=self.hoy.weekday())

    def test_suma_de_lunes_a_hoy_sin_la_semana_anterior(self):
        objetivo = completar_perfil(self.usuario)
        Comida.objects.create(tipo=Comida.Tipo.ALMUERZO, usuario=self.usuario, fecha=self.hoy, calorias=700)
        Comida.objects.create(tipo=Comida.Tipo.ALMUERZO, usuario=self.usuario, fecha=self.lunes, calorias=400)
        Comida.objects.create(tipo=Comida.Tipo.ALMUERZO, usuario=self.usuario, fecha=self.lunes - timedelta(days=1), calorias=2500)
        otro = crear_usuario("eva")
        Comida.objects.create(tipo=Comida.Tipo.ALMUERZO, usuario=otro, fecha=self.hoy, calorias=900)
        semana = self.client.get(reverse("inicio")).context["semana"]
        self.assertEqual(semana["consumidas"], 1100)
        self.assertEqual(semana["dias_siguientes"], 6 - self.hoy.weekday())
        # Entran el lunes (si ya pasó), hoy y lo que falta; los demás días pasados no tienen comidas.
        dias = semana["dias_siguientes"] + 1 + (1 if self.hoy > self.lunes else 0)
        self.assertEqual(semana["presupuesto"], objetivo * dias)

    def test_siete_barras_y_reparto_desde_manana(self):
        completar_perfil(self.usuario)
        Comida.objects.create(tipo=Comida.Tipo.ALMUERZO, usuario=self.usuario, fecha=self.hoy, calorias=700)
        respuesta = self.client.get(reverse("inicio"))
        semana = respuesta.context["semana"]
        self.assertEqual(respuesta.content.decode().count('class="semana-barra"'), 7)
        self.assertContains(respuesta, "semana-dia-hoy")
        if semana["dias_siguientes"] > 1:
            manana = date_format(self.hoy + timedelta(days=1), "l").lower()
            por_dia = f"{semana['por_dia']:,}".replace(",", ".")
            self.assertContains(respuesta, f"Unas <strong>{por_dia} kcal por día</strong> de {manana} a domingo.")
        elif semana["dias_siguientes"] == 0:
            self.assertContains(respuesta, "Hoy cierras la semana con")

    def test_pasos_acumulados_frente_a_la_meta_semanal_del_perfil(self):
        perfil = self.usuario.perfil
        perfil.meta_pasos = 6000
        perfil.save()
        RegistroDiario.objects.create(usuario=self.usuario, fecha=self.hoy, pasos=4000)
        if self.hoy > self.lunes:
            RegistroDiario.objects.create(usuario=self.usuario, fecha=self.lunes, pasos=2500)
        RegistroDiario.objects.create(usuario=self.usuario, fecha=self.lunes - timedelta(days=1), pasos=9000)
        respuesta = self.client.get(reverse("inicio"))
        esperado = 4000 + (2500 if self.hoy > self.lunes else 0)
        self.assertEqual(respuesta.context["pasos_semana"], esperado)
        self.assertEqual(respuesta.context["meta_pasos_semana"], 42000)
        self.assertContains(respuesta, f"<strong>{esperado:,}</strong> / 42.000".replace(",", "."))

    def test_la_tarjeta_hoy_muestra_los_pasos_del_dia(self):
        RegistroDiario.objects.create(usuario=self.usuario, fecha=self.hoy, pasos=5300)
        respuesta = self.client.get(reverse("inicio"))
        self.assertEqual(respuesta.context["pasos_hoy"], 5300)
        self.assertContains(respuesta, "5.300<small>pasos</small>")
        # 5.300 de 8.000 es el 66 %.
        self.assertContains(respuesta, '<span class="resumen-porcentaje">66<small>%</small></span>', html=True)
        self.assertContains(respuesta, '<span class="resumen-detalle">de 8.000</span>', html=True)

    def test_pasos_sobre_la_meta_pasan_de_100(self):
        RegistroDiario.objects.create(usuario=self.usuario, fecha=self.hoy, pasos=10_000)
        respuesta = self.client.get(reverse("inicio"))
        self.assertContains(respuesta, '<span class="resumen-porcentaje">125<small>%</small></span>', html=True)

    def test_porcentajes_de_la_semana(self):
        objetivo = completar_perfil(self.usuario)
        Comida.objects.create(tipo=Comida.Tipo.ALMUERZO, usuario=self.usuario, fecha=self.hoy, calorias=objetivo)
        RegistroDiario.objects.create(usuario=self.usuario, fecha=self.hoy, pasos=4200)
        respuesta = self.client.get(reverse("inicio"))
        semana = respuesta.context["semana"]
        # La barra de hoy va llena (100 %) y con el número dentro.
        self.assertContains(respuesta, '<span class="semana-porcentaje semana-porcentaje-dentro" aria-hidden="true">100%</span>', html=True)
        kcal = calculos.porcentaje(semana["consumidas"], semana["presupuesto"])
        self.assertContains(respuesta, f'<span class="semana-metrica-porcentaje">{kcal}%</span>', html=True)
        # 4.200 de 56.000 pasos es el 8 %.
        self.assertContains(respuesta, '<span class="semana-metrica-porcentaje">8%</span>', html=True)

    def test_sin_pasos_hoy_muestra_cero(self):
        self.assertContains(self.client.get(reverse("inicio")), "0<small>pasos</small>")

    def test_avisa_del_minimo_seguro_cuando_lo_que_queda_no_alcanza(self):
        objetivo = completar_perfil(self.usuario)
        minimo = calculos.MINIMO_CALORIAS["F"]
        siguientes = 6 - self.hoy.weekday()
        if siguientes == 0:
            self.skipTest("El domingo no hay días siguientes que repartir.")
        # Comer hoy lo justo para que a cada día siguiente le toquen 100 kcal menos del mínimo.
        comido = objetivo * (1 + siguientes) - siguientes * (minimo - 100)
        Comida.objects.create(tipo=Comida.Tipo.ALMUERZO, usuario=self.usuario, fecha=self.hoy, calorias=comido)
        respuesta = self.client.get(reverse("inicio"))
        self.assertTrue(respuesta.context["semana"]["bajo_minimo"])
        self.assertContains(respuesta, "el mínimo seguro")

    def test_sin_datos_del_perfil_no_hay_presupuesto_semanal(self):
        respuesta = self.client.get(reverse("inicio"))
        self.assertIsNone(respuesta.context["semana"])
        # La sección queda con los pasos, sin el presupuesto de calorías.
        self.assertContains(respuesta, "Esta semana")
        self.assertNotContains(respuesta, 'class="semana-barra"')
        self.assertContains(respuesta, "para ver el presupuesto de la semana")


class AvisoMinimoSemanaTests(TestCase):
    """El aviso del mínimo seguro nombra la cifra que queda bajo el mínimo en cada caso."""

    LUNES = date(2026, 11, 16)

    def setUp(self):
        self.usuario = crear_usuario("ana")
        self.client.force_login(self.usuario)

    def inicio(self, hoy, calorias_por_dia):
        with mock.patch("django.utils.timezone.localdate", return_value=hoy):
            completar_perfil(self.usuario)
            objetivo = self.client.get(reverse("inicio")).context["calorias"]["objetivo"]
            for fecha, kcal in calorias_por_dia(objetivo).items():
                Comida.objects.create(tipo=Comida.Tipo.ALMUERZO, usuario=self.usuario, fecha=fecha, calorias=kcal)
            return self.client.get(reverse("inicio"))

    def test_sin_margen_despues_de_hoy(self):
        miercoles = self.LUNES + timedelta(days=2)
        # Lunes y martes se comen el presupuesto de jueves a domingo: lo que queda es solo lo de hoy.
        respuesta = self.inicio(miercoles, lambda o: {self.LUNES: 3 * o, self.LUNES + timedelta(days=1): 3 * o,
                                                        miercoles: 300})
        self.assertEqual(respuesta.context["semana"]["por_dia"], 0)
        self.assertContains(respuesta, "De mañana al domingo no queda nada del presupuesto.")
        self.assertNotContains(respuesta, "Es menos de")

    def test_el_domingo(self):
        domingo = self.LUNES + timedelta(days=6)
        # Seis días un poco por encima del objetivo dejan unas 900 kcal para el domingo.
        respuesta = self.inicio(
            domingo, lambda o: {self.LUNES + timedelta(days=i): o + (o - 900) // 6 for i in range(6)}
        )
        self.assertLess(respuesta.context["semana"]["restan"], 1200)
        self.assertContains(respuesta, "Con lo de hoy no llegas a")
        self.assertNotContains(respuesta, "Es menos de")

    def test_por_dia_bajo_el_minimo(self):
        miercoles = self.LUNES + timedelta(days=2)
        # Lunes y martes dejan para jueves a domingo 100 kcal por día menos que el mínimo (1.200).
        respuesta = self.inicio(
            miercoles,
            lambda o: {self.LUNES: o + 2 * (o - 1100), self.LUNES + timedelta(days=1): o + 2 * (o - 1100)},
        )
        self.assertEqual(respuesta.context["semana"]["por_dia"], 1100)
        self.assertContains(respuesta, "Es menos de 1.200 kcal por día, el mínimo seguro.")
