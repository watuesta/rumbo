import json
from datetime import datetime, timedelta
from decimal import Decimal

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import SimpleTestCase, TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from seguimiento import calculos, salud
from seguimiento.models import Comida, Perfil, RegistroDiario

from .test_vistas import crear_usuario


class EnteroNoNegativoTests(SimpleTestCase):
    def test_acepta_enteros_y_decimales(self):
        casos = [(8123, 8123), (8123.4, 8123), (8123.5, 8124), ("8123", 8123), ("8123,6", 8124),
                 ("8123.6", 8124), (" 412,5 ", 413), (0, 0), ("0,4", 0)]
        for valor, esperado in casos:
            with self.subTest(valor=valor):
                self.assertEqual(salud.entero_no_negativo(valor, 200_000), esperado)

    def test_rechaza_lo_que_no_sirve(self):
        for valor in [-1, "-3", "-0,6", "-0,4", "1.234,5", "abc", "", None, True, [], float("nan"), float("inf"),
                      "NaN", 1e30, "1e40", 10**40]:
            with self.subTest(valor=valor), self.assertRaises(ValueError):
                salud.entero_no_negativo(valor, 200_000)

    def test_rechaza_separador_de_miles_ambiguo(self):
        for valor in ["12.345", "1,234", "1.234.567", "412,345"]:
            with self.subTest(valor=valor), self.assertRaises(ValueError):
                salud.entero_no_negativo(valor, 200_000)
        # Con otro número de decimales no hay duda.
        self.assertEqual(salud.entero_no_negativo("412,35", 5_000), 412)
        self.assertEqual(salud.entero_no_negativo("12345", 200_000), 12345)

    def test_rechaza_mas_del_maximo(self):
        self.assertEqual(salud.entero_no_negativo("5000,4", 5_000), 5_000)
        with self.assertRaises(ValueError):
            salud.entero_no_negativo(5001, 5_000)


class TokenDelHeaderTests(SimpleTestCase):
    def test_formas_del_header(self):
        self.assertEqual(salud.token_del_header("Bearer abc"), "abc")
        self.assertEqual(salud.token_del_header("bearer  abc "), "abc")
        for valor in [None, "", "abc", "Basic abc", "Bearer", "Bearer a b"]:
            with self.subTest(valor=valor):
                self.assertIsNone(salud.token_del_header(valor))


class CifraTrasEditarTests(SimpleTestCase):
    def test_reglas(self):
        manual, sal = RegistroDiario.Origen.MANUAL, RegistroDiario.Origen.SALUD
        # Sin tocar: se conserva lo guardado, aunque se haya sincronizado después de abrir la página.
        self.assertEqual(salud.cifra_tras_editar(8000, sal, 8000, 8000), (8000, sal))
        self.assertEqual(salud.cifra_tras_editar(9000, sal, 3000, 3000), (9000, sal))
        # Cambiada: queda a mano.
        self.assertEqual(salud.cifra_tras_editar(8000, sal, 8000, 7500), (7500, manual))
        self.assertEqual(salud.cifra_tras_editar(None, "", None, 7500), (7500, manual))
        # Borrada: vuelve a aceptar la sincronización.
        self.assertEqual(salud.cifra_tras_editar(7500, manual, 7500, None), (None, ""))
        self.assertEqual(salud.cifra_tras_editar(None, "", None, None), (None, ""))


class HaceCuantoTests(SimpleTestCase):
    def test_textos(self):
        ahora = datetime(2026, 12, 16, 15, 30)
        self.assertEqual(calculos.hace_cuanto(ahora - timedelta(seconds=20), ahora), "hace un momento")
        self.assertEqual(calculos.hace_cuanto(ahora - timedelta(minutes=12), ahora), "hace 12 min")
        self.assertEqual(calculos.hace_cuanto(ahora - timedelta(hours=3, minutes=5), ahora), "hace 3 h")
        self.assertEqual(calculos.hace_cuanto(datetime(2026, 12, 15, 21, 4), ahora), "ayer a las 21:04")
        self.assertIsNone(calculos.hace_cuanto(datetime(2026, 12, 10, 9, 0), ahora))


class ApiSaludTests(TestCase):
    def setUp(self):
        self.ana = crear_usuario("ana")
        self.token = self.dar_token(self.ana)
        self.hoy = timezone.localdate()
        self.url = reverse("api_salud")

    def dar_token(self, usuario):
        token, hash_ = salud.generar_token()
        Perfil.objects.filter(usuario=usuario).update(token_salud_hash=hash_)
        return token

    def enviar(self, cuerpo, token=None):
        datos = cuerpo if isinstance(cuerpo, str) else json.dumps(cuerpo)
        headers = {"HTTP_AUTHORIZATION": f"Bearer {token or self.token}"} if token != "" else {}
        return self.client.post(self.url, datos, content_type="application/json", **headers)

    def registro(self, usuario=None, fecha=None):
        return RegistroDiario.objects.get(usuario=usuario or self.ana, fecha=fecha or self.hoy)

    def test_sin_token_o_token_malo_es_401(self):
        cuerpo = {"fecha": self.hoy.isoformat(), "pasos": 100}
        self.assertEqual(self.enviar(cuerpo, token="").status_code, 401)
        self.assertEqual(self.enviar(cuerpo, token="otro").status_code, 401)
        self.assertFalse(RegistroDiario.objects.exists())

    def test_usuario_inactivo_es_401(self):
        self.ana.is_active = False
        self.ana.save()
        self.assertEqual(self.enviar({"fecha": self.hoy.isoformat(), "pasos": 100}).status_code, 401)

    def test_get_no_se_permite(self):
        respuesta = self.client.get(self.url, HTTP_AUTHORIZATION=f"Bearer {self.token}")
        self.assertEqual(respuesta.status_code, 405)

    def test_errores_de_datos_son_400(self):
        hoy = self.hoy.isoformat()
        casos = [
            "no es json",
            "[1, 2]",
            {"pasos": 100},
            {"fecha": "16/12/2026", "pasos": 100},
            {"fecha": (self.hoy + timedelta(days=1)).isoformat(), "pasos": 100},
            {"fecha": "1999-12-31", "pasos": 100},
            {"fecha": hoy},
            {"fecha": hoy, "pasos": "", "kcal_activas": None},
            {"fecha": hoy, "pasos": -5},
            {"fecha": hoy, "pasos": "1.234,5"},
            {"fecha": hoy, "kcal_activas": 9000},
            {"fecha": hoy, "pasos": 1e30},
            {"fecha": hoy, "pasos": "1e40"},
            {"fecha": hoy, "pasos": "12.345"},
        ]
        for cuerpo in casos:
            with self.subTest(cuerpo=cuerpo):
                respuesta = self.enviar(cuerpo)
                self.assertEqual(respuesta.status_code, 400)
                self.assertIn("error", respuesta.json())
        self.assertFalse(RegistroDiario.objects.exists())

    def test_crea_el_dia_y_redondea(self):
        respuesta = self.enviar({"fecha": self.hoy.isoformat(), "pasos": "8123,6", "kcal_activas": 412.4})
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(
            respuesta.json(),
            {"fecha": self.hoy.isoformat(), "pasos": 8124, "kcal_activas": 412, "respetados": []},
        )
        registro = self.registro()
        self.assertEqual((registro.pasos, registro.calorias_activas), (8124, 412))
        self.assertEqual((registro.origen_pasos, registro.origen_activas), ("salud", "salud"))

    def test_segunda_llamada_reemplaza_no_suma(self):
        self.enviar({"fecha": self.hoy.isoformat(), "pasos": 3000, "kcal_activas": 150})
        self.enviar({"fecha": self.hoy.isoformat(), "pasos": 5000, "kcal_activas": 260})
        registro = self.registro()
        self.assertEqual((registro.pasos, registro.calorias_activas), (5000, 260))
        self.assertEqual(RegistroDiario.objects.count(), 1)

    def test_campo_vacio_no_borra_lo_anterior(self):
        self.enviar({"fecha": self.hoy.isoformat(), "pasos": 3000, "kcal_activas": 150})
        self.enviar({"fecha": self.hoy.isoformat(), "pasos": 4000, "kcal_activas": ""})
        registro = self.registro()
        self.assertEqual((registro.pasos, registro.calorias_activas), (4000, 150))

    def test_no_pisa_lo_corregido_a_mano(self):
        RegistroDiario.objects.create(
            usuario=self.ana, fecha=self.hoy, pasos=7000, origen_pasos="manual", calorias_activas=100,
            origen_activas="salud",
        )
        respuesta = self.enviar({"fecha": self.hoy.isoformat(), "pasos": 9000, "kcal_activas": 300})
        self.assertEqual(respuesta.json()["respetados"], ["pasos"])
        self.assertEqual(respuesta.json()["pasos"], 7000)
        registro = self.registro()
        self.assertEqual((registro.pasos, registro.calorias_activas), (7000, 300))

    def test_no_toca_peso_medidas_ni_comidas(self):
        RegistroDiario.objects.create(usuario=self.ana, fecha=self.hoy, peso=Decimal("85.0"), cintura=Decimal("90"))
        Comida.objects.create(usuario=self.ana, fecha=self.hoy, tipo=1, calorias=400)
        self.enviar({"fecha": self.hoy.isoformat(), "pasos": 6000})
        registro = self.registro()
        self.assertEqual((registro.peso, registro.cintura, registro.pasos), (Decimal("85.0"), Decimal("90"), 6000))
        self.assertEqual(Comida.objects.count(), 1)

    def test_acepta_ayer_y_actualiza_ultima_sincronizacion(self):
        ayer = self.hoy - timedelta(days=1)
        self.assertEqual(self.enviar({"fecha": ayer.isoformat(), "pasos": 11000}).status_code, 200)
        self.assertEqual(self.registro(fecha=ayer).pasos, 11000)
        self.assertIsNotNone(Perfil.objects.get(usuario=self.ana).ultima_sincronizacion)

    def test_cada_token_escribe_solo_en_su_usuario(self):
        beto = crear_usuario("beto")
        token_beto = self.dar_token(beto)
        self.enviar({"fecha": self.hoy.isoformat(), "pasos": 1000})
        self.enviar({"fecha": self.hoy.isoformat(), "pasos": 2000}, token=token_beto)
        self.assertEqual(self.registro().pasos, 1000)
        self.assertEqual(self.registro(usuario=beto).pasos, 2000)

    def test_no_exige_csrf(self):
        from django.test import Client

        cliente = Client(enforce_csrf_checks=True)
        respuesta = cliente.post(
            self.url, json.dumps({"fecha": self.hoy.isoformat(), "pasos": 10}), content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {self.token}",
        )
        self.assertEqual(respuesta.status_code, 200)


class TokenEnPerfilTests(TestCase):
    def setUp(self):
        self.ana = crear_usuario("ana")
        self.client.force_login(self.ana)
        self.hoy = timezone.localdate()

    def generar(self):
        respuesta = self.client.post(reverse("generar_token_salud"))
        return respuesta, respuesta.context["token_nuevo"]

    def sincronizar(self, token):
        return self.client.post(
            reverse("api_salud"), json.dumps({"fecha": self.hoy.isoformat(), "pasos": 10}),
            content_type="application/json", HTTP_AUTHORIZATION=f"Bearer {token}",
        )

    def test_sin_token_ofrece_crearlo(self):
        respuesta = self.client.get(reverse("perfil"))
        self.assertContains(respuesta, "Crear token")
        self.assertNotContains(respuesta, "Desconectar Apple Salud")

    def test_generar_guarda_solo_el_hash_y_lo_muestra_una_vez(self):
        respuesta, token = self.generar()
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, token)
        self.assertEqual(respuesta["Cache-Control"], "no-store")
        perfil = Perfil.objects.get(usuario=self.ana)
        self.assertEqual(perfil.token_salud_hash, salud.hash_token(token))
        self.assertNotEqual(perfil.token_salud_hash, token)
        self.assertEqual(self.sincronizar(token).status_code, 200)
        # Al volver al perfil ya no aparece.
        self.assertNotContains(self.client.get(reverse("perfil")), token)

    def test_generar_no_guarda_el_formulario_del_perfil(self):
        self.generar()
        self.assertEqual(Perfil.objects.get(usuario=self.ana).peso_inicial, Decimal("90.0"))

    def test_regenerar_invalida_el_anterior(self):
        _, viejo = self.generar()
        _, nuevo = self.generar()
        self.assertNotEqual(viejo, nuevo)
        self.assertEqual(self.sincronizar(viejo).status_code, 401)
        self.assertEqual(self.sincronizar(nuevo).status_code, 200)

    def test_desconectar_revoca(self):
        _, token = self.generar()
        respuesta = self.client.post(reverse("revocar_token_salud"))
        self.assertRedirects(respuesta, f"{reverse('perfil')}#salud")
        self.assertEqual(self.sincronizar(token).status_code, 401)

    def test_generar_exige_post_y_sesion(self):
        self.assertEqual(self.client.get(reverse("generar_token_salud")).status_code, 405)
        self.client.logout()
        respuesta = self.client.post(reverse("generar_token_salud"))
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(Perfil.objects.get(usuario=self.ana).token_salud_hash, "")

    def test_perfil_muestra_la_ultima_sincronizacion(self):
        _, token = self.generar()
        self.assertContains(self.client.get(reverse("perfil")), "Todavía no")
        self.sincronizar(token)
        self.assertContains(self.client.get(reverse("perfil")), "hace un momento")
        self.assertContains(self.client.get(reverse("inicio")), "Apple Salud sincronizado hace un momento")


class OrigenEnElDiaTests(TestCase):
    def setUp(self):
        self.ana = crear_usuario("ana")
        self.client.force_login(self.ana)
        self.hoy = timezone.localdate()
        self.url = reverse("dia", args=[self.hoy.isoformat()])
        RegistroDiario.objects.create(
            usuario=self.ana, fecha=self.hoy, pasos=8000, origen_pasos="salud", calorias_activas=300,
            origen_activas="salud",
        )

    def guardar(self, **datos):
        enviados = {"pasos": "8000", "calorias_activas": "300", "pasos_mostrado": "8000",
                    "calorias_activas_mostrado": "300"}
        return self.client.post(self.url, {**enviados, **datos})

    def registro(self):
        return RegistroDiario.objects.get(usuario=self.ana, fecha=self.hoy)

    def test_muestra_la_marca_de_salud(self):
        self.assertContains(self.client.get(self.url), "dato-origen-salud", count=2)

    def test_guardar_sin_cambiar_conserva_el_origen(self):
        self.guardar(peso="85")
        registro = self.registro()
        self.assertEqual((registro.origen_pasos, registro.origen_activas), ("salud", "salud"))

    def test_corregir_a_mano_lo_marca_y_vaciar_lo_libera(self):
        self.guardar(pasos="7500")
        registro = self.registro()
        self.assertEqual((registro.origen_pasos, registro.origen_activas), ("manual", "salud"))
        self.assertContains(self.client.get(self.url), "A mano")

        self.guardar(pasos="")
        registro = self.registro()
        self.assertIsNone(registro.pasos)
        self.assertEqual(registro.origen_pasos, "")

    def test_la_pagina_lleva_las_cifras_mostradas(self):
        respuesta = self.client.get(self.url)
        self.assertContains(respuesta, '<input type="hidden" name="pasos_mostrado" value="8000">', html=True)

    def test_pestana_vieja_no_pisa_una_sincronizacion_posterior(self):
        # La página se abrió con 8000; luego el atajo sincronizó 9000.
        RegistroDiario.objects.filter(usuario=self.ana).update(pasos=9000)
        self.guardar(peso="85")
        registro = self.registro()
        self.assertEqual((registro.pasos, registro.origen_pasos), (9000, "salud"))
        self.assertEqual(registro.peso, Decimal("85"))

    def test_sin_campos_ocultos_compara_con_lo_guardado(self):
        self.client.post(self.url, {"pasos": "8000", "calorias_activas": "350"})
        registro = self.registro()
        self.assertEqual((registro.origen_pasos, registro.origen_activas), ("salud", "manual"))
        self.assertEqual(registro.calorias_activas, 350)


    def test_activas_lleva_etiqueta_corta_y_nombre_completo_para_el_lector(self):
        respuesta = self.client.get(self.url)
        self.assertContains(respuesta, '<span aria-hidden="true">Activas</span>', html=True)
        self.assertContains(respuesta, '<span class="solo-lector">Calorías activas</span>', html=True)

    def test_dejar_todo_vacio_borra_el_registro_y_salud_lo_vuelve_a_llenar(self):
        Comida.objects.create(usuario=self.ana, fecha=self.hoy, tipo=1, calorias=400)
        respuesta = self.guardar(pasos="", calorias_activas="")
        self.assertRedirects(respuesta, self.url)
        self.assertFalse(RegistroDiario.objects.exists())
        self.assertEqual(Comida.objects.count(), 1)

        token, hash_ = salud.generar_token()
        Perfil.objects.filter(usuario=self.ana).update(token_salud_hash=hash_)
        self.client.post(
            reverse("api_salud"), json.dumps({"fecha": self.hoy.isoformat(), "pasos": 5000}),
            content_type="application/json", HTTP_AUTHORIZATION=f"Bearer {token}",
        )
        registro = self.registro()
        self.assertEqual((registro.pasos, registro.origen_pasos), (5000, "salud"))

    def test_vacio_desde_pestana_vieja_no_borra_lo_sincronizado(self):
        # La página se abrió sin datos y luego llegó la sincronización.
        respuesta = self.client.post(
            self.url, {"pasos": "", "calorias_activas": "", "pasos_mostrado": "", "calorias_activas_mostrado": ""}
        )
        self.assertRedirects(respuesta, self.url)
        registro = self.registro()
        self.assertEqual((registro.pasos, registro.calorias_activas), (8000, 300))


class MigracionSyncSaludTests(TransactionTestCase):
    """0007 marca como a mano lo anotado antes, para que la sincronización no lo pise."""

    antes = [("seguimiento", "0006_tipo_y_proteina_comida")]
    despues = [("seguimiento", "0007_sync_salud")]

    def test_marca_a_mano_las_cifras_existentes(self):
        ejecutor = MigrationExecutor(connection)
        ejecutor.migrate(self.antes)
        viejos = ejecutor.loader.project_state(self.antes).apps
        usuario = viejos.get_model("auth", "User").objects.create(username="vieja")
        Registro = viejos.get_model("seguimiento", "RegistroDiario")
        Registro.objects.create(usuario_id=usuario.pk, fecha="2026-12-01", pasos=6000)
        Registro.objects.create(usuario_id=usuario.pk, fecha="2026-12-02", calorias_activas=200)

        ejecutor = MigrationExecutor(connection)
        ejecutor.loader.build_graph()
        ejecutor.migrate(self.despues)
        nuevos = ejecutor.loader.project_state(self.despues).apps
        filas = nuevos.get_model("seguimiento", "RegistroDiario").objects.order_by("fecha")
        self.assertEqual(
            [(r.origen_pasos, r.origen_activas) for r in filas], [("manual", ""), ("", "manual")]
        )
        # Deja la base en la última migración para el resto de los tests.
        ejecutor = MigrationExecutor(connection)
        ejecutor.loader.build_graph()
        ejecutor.migrate(ejecutor.loader.graph.leaf_nodes())
