"""Tipo y proteína de las comidas, proteína mínima, reportes y la migración 0006."""

import csv
import io
import zoneinfo
from datetime import date, datetime, timedelta
from decimal import Decimal
from importlib import import_module

from django.apps import apps
from django.contrib.auth.models import User
from django.contrib.messages import get_messages
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from seguimiento import calculos
from seguimiento.models import Comida, Perfil, RegistroDiario

from .test_vistas import crear_usuario

Tipo = Comida.Tipo


class ComidaConTipoYProteinaTests(TestCase):
    def setUp(self):
        self.usuario = crear_usuario("ana")
        self.client.force_login(self.usuario)
        self.hoy = timezone.localdate()
        self.url = reverse("agregar_comida", args=[self.hoy.isoformat()])

    def test_agrega_con_tipo_y_proteina_con_coma(self):
        self.client.post(self.url, {"tipo": "2", "calorias": "300", "proteina": "22,5"})
        comida = Comida.objects.get()
        self.assertEqual(comida.tipo, Tipo.MEDIA_MANANA)
        self.assertEqual(comida.proteina, Decimal("22.5"))

    def test_tipo_es_obligatorio_y_proteina_opcional(self):
        self.client.post(self.url, {"calorias": "300"})
        self.assertFalse(Comida.objects.exists())
        self.client.post(self.url, {"tipo": "5", "calorias": "300"})
        self.assertIsNone(Comida.objects.get().proteina)

    def test_proteina_fuera_de_rango(self):
        respuesta = self.client.post(self.url, {"tipo": "1", "calorias": "300", "proteina": "501"})
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(Comida.objects.exists())

    def test_editar_cambia_tipo_y_proteina(self):
        comida = Comida.objects.create(usuario=self.usuario, fecha=self.hoy, tipo=Tipo.DESAYUNO, calorias=400)
        self.client.post(reverse("editar_comida", args=[comida.pk]), {"tipo": "4", "calorias": "400", "proteina": "30"})
        comida.refresh_from_db()
        self.assertEqual((comida.tipo, comida.proteina), (Tipo.MEDIA_TARDE, Decimal("30")))

    def test_dia_agrupa_por_tipo_en_orden_y_suma_proteina(self):
        Comida.objects.create(usuario=self.usuario, fecha=self.hoy, tipo=Tipo.CENA, calorias=600,
                              proteina=Decimal("40"), descripcion="pescado")
        Comida.objects.create(usuario=self.usuario, fecha=self.hoy, tipo=Tipo.DESAYUNO, calorias=350,
                              proteina=Decimal("25.5"), descripcion="huevos")
        Comida.objects.create(usuario=self.usuario, fecha=self.hoy, tipo=Tipo.ALMUERZO, calorias=700)
        respuesta = self.client.get(reverse("dia", args=[self.hoy.isoformat()]))
        self.assertEqual(respuesta.context["total_proteina"], Decimal("65.5"))
        contenido = respuesta.content.decode()
        posiciones = [contenido.index(f'class="lista-grupo">{t}') for t in ("Desayuno", "Almuerzo", "Cena")]
        self.assertEqual(posiciones, sorted(posiciones))
        self.assertContains(respuesta, "65,5 g<small>proteína</small>")
        self.assertContains(respuesta, "Faltan 42,5 g para el mínimo.")

    def test_formulario_de_otro_dia_no_sugiere_tipo(self):
        ayer = (self.hoy - timedelta(days=1)).isoformat()
        self.assertIsNone(self.client.get(reverse("dia", args=[ayer])).context["comida_form"]["tipo"].value())
        self.assertIsNotNone(self.client.get(reverse("dia", args=[self.hoy.isoformat()])).context["comida_form"]["tipo"].value())

    def test_historial_muestra_la_proteina_del_dia(self):
        Comida.objects.create(usuario=self.usuario, fecha=self.hoy, tipo=Tipo.ALMUERZO, calorias=700,
                              proteina=Decimal("44.6"))
        respuesta = self.client.get(reverse("historial"))
        self.assertContains(respuesta, "44,6 g")
        # El mínimo con 90 kg es 108 g: 44,6 no lo cumple y no se pinta de verde.
        self.assertNotContains(respuesta, "historial-proteina cumplida")
        self.assertFalse(respuesta.context["pagina"][0]["dias"][0]["proteina_cumplida"])


class ProteinaEnInicioYPerfilTests(TestCase):
    def setUp(self):
        self.usuario = crear_usuario("ana")  # peso inicial 90: mínimo 108 g
        self.client.force_login(self.usuario)
        self.hoy = timezone.localdate()

    def test_inicio_muestra_lo_que_falta_para_el_minimo(self):
        Comida.objects.create(usuario=self.usuario, fecha=self.hoy, tipo=Tipo.ALMUERZO, calorias=700,
                              proteina=Decimal("60"))
        Comida.objects.create(usuario=self.usuario, fecha=self.hoy - timedelta(days=1), tipo=Tipo.ALMUERZO,
                              calorias=700, proteina=Decimal("90"))
        respuesta = self.client.get(reverse("inicio"))
        # La tarjeta Hoy es la misma del día: solo cuenta lo de hoy.
        self.assertEqual(respuesta.context["total_proteina"], Decimal("60"))
        self.assertEqual(respuesta.context["proteina_estado"], {"estado": "bajo", "faltan": 48})
        self.assertContains(respuesta, "Faltan 48 g para el mínimo.")
        for seccion in ("Peso", "Hoy", "Esta semana"):
            self.assertContains(respuesta, f">{seccion}</h2>")

    def test_inicio_marca_el_minimo_cumplido(self):
        Comida.objects.create(usuario=self.usuario, fecha=self.hoy, tipo=Tipo.ALMUERZO, calorias=700,
                              proteina=Decimal("120"))
        respuesta = self.client.get(reverse("inicio"))
        self.assertContains(respuesta, 'class="logro"')
        self.assertContains(respuesta, "Faltan 24 g para el ideal.")

    def test_boton_flotante_en_todas_las_secciones(self):
        boton = f'class="fab" href="{reverse("hoy")}"'
        for nombre in ("inicio", "historial", "graficas", "perfil", "cambiar_contrasena"):
            self.assertContains(self.client.get(reverse(nombre)), boton, msg_prefix=nombre)

    def test_sin_boton_flotante_en_las_paginas_de_un_dia(self):
        comida = Comida.objects.create(usuario=self.usuario, fecha=self.hoy, tipo=Tipo.ALMUERZO, calorias=700)
        for url in (reverse("dia", args=[self.hoy.isoformat()]), reverse("editar_comida", args=[comida.pk])):
            self.assertNotContains(self.client.get(url), 'class="fab"', msg_prefix=url)

    def test_sin_boton_flotante_al_crear_el_perfil(self):
        self.client.force_login(User.objects.create_user("nuevo"))
        self.assertNotContains(self.client.get(reverse("perfil")), 'class="fab"')

    def test_perfil_calcula_con_el_ultimo_pesaje(self):
        RegistroDiario.objects.create(usuario=self.usuario, fecha=self.hoy, peso=Decimal("80.0"))
        respuesta = self.client.get(reverse("perfil"))
        self.assertEqual(respuesta.context["proteina"]["minimo"], 96)
        self.assertEqual(respuesta.context["proteina"]["ideal"], 128)
        self.assertContains(respuesta, "Proteína al día")


class ReporteTests(TestCase):
    def setUp(self):
        self.usuario = crear_usuario("ana")
        self.client.force_login(self.usuario)
        self.hoy = timezone.localdate()
        self.ayer = self.hoy - timedelta(days=1)
        RegistroDiario.objects.create(usuario=self.usuario, fecha=self.ayer, peso=Decimal("89.5"), pasos=7000)
        Comida.objects.create(usuario=self.usuario, fecha=self.ayer, tipo=Tipo.DESAYUNO, calorias=400,
                              proteina=Decimal("30"), descripcion="avena")
        Comida.objects.create(usuario=self.usuario, fecha=self.ayer, tipo=Tipo.CENA, calorias=600,
                              proteina=Decimal("45.5"), descripcion="pollo")
        Comida.objects.create(usuario=self.usuario, fecha=self.hoy, tipo=Tipo.ALMUERZO, calorias=800)
        otro = crear_usuario("beto")
        Comida.objects.create(usuario=otro, fecha=self.hoy, tipo=Tipo.ALMUERZO, calorias=777, descripcion="arepa")

    def pedir(self, contenido, formato="csv", desde=None, hasta=None):
        return self.client.get(reverse("reporte"), {
            "contenido": contenido, "formato": formato,
            "desde": (desde or self.hoy - timedelta(days=30)).isoformat(), "hasta": (hasta or self.hoy).isoformat(),
        })

    def filas_csv(self, respuesta):
        texto = respuesta.content.decode("utf-8")
        self.assertTrue(texto.startswith("﻿"))
        return list(csv.reader(io.StringIO(texto[1:]), delimiter=";"))

    def test_comidas_en_csv(self):
        respuesta = self.pedir("comidas")
        self.assertEqual(respuesta["Content-Type"], "text/csv; charset=utf-8")
        self.assertIn("attachment;", respuesta["Content-Disposition"])
        filas = self.filas_csv(respuesta)
        self.assertEqual(filas[0], ["Fecha", "Día", "Tipo", "Descripción", "Kcal", "Proteína (g)"])
        self.assertEqual(len(filas), 4)
        self.assertEqual(filas[2][2:], ["Cena", "pollo", "600", "45,5"])
        self.assertNotIn("arepa", respuesta.content.decode())

    def test_por_dia_suma_kcal_proteina_y_kcal_por_tipo(self):
        filas = self.filas_csv(self.pedir("dias"))
        encabezados, ayer = filas[0], filas[1]
        fila = dict(zip(encabezados, ayer))
        self.assertEqual(fila["Fecha"], self.ayer.isoformat())
        self.assertEqual(fila["Peso (kg)"], "89,5")
        self.assertEqual(fila["Kcal consumidas"], "1000")
        self.assertEqual(fila["Proteína (g)"], "75,5")
        self.assertEqual(fila["Proteína mínima (g)"], "107")  # 1,2 × 89,5 = 107,4
        self.assertEqual(fila["Kcal desayuno"], "400")
        self.assertEqual(fila["Kcal almuerzo"], "")
        self.assertEqual(fila["Comidas"], "2")
        self.assertEqual(len(filas), 3)

    def test_por_tipo_reparte_las_kcal(self):
        filas = self.filas_csv(self.pedir("tipos"))
        self.assertEqual([f[0] for f in filas[1:]], ["Desayuno", "Almuerzo", "Cena"])
        self.assertEqual(filas[2][4], "44,4")  # 800 de 1800 kcal

    def test_todo_en_excel_trae_una_hoja_por_reporte(self):
        respuesta = self.pedir("todo", formato="xlsx")
        self.assertIn("spreadsheetml", respuesta["Content-Type"])
        libro = load_workbook(io.BytesIO(respuesta.content))
        self.assertEqual(libro.sheetnames, ["Comidas", "Por día", "Por semana", "Por mes", "Por tipo de comida"])
        hoja = libro["Comidas"]
        self.assertEqual(hoja["A1"].value, "Fecha")
        self.assertEqual(hoja["A2"].value.date(), self.ayer)
        self.assertEqual(hoja["F3"].value, 45.5)
        self.assertEqual(hoja.max_row, 4)

    def test_rango_sin_datos_trae_solo_encabezados(self):
        lejos = self.hoy - timedelta(days=400)
        filas = self.filas_csv(self.pedir("comidas", desde=lejos, hasta=lejos + timedelta(days=5)))
        self.assertEqual(len(filas), 1)

    def test_rango_invertido_vuelve_a_graficas_con_error(self):
        respuesta = self.pedir("comidas", desde=self.hoy, hasta=self.ayer)
        self.assertRedirects(respuesta, reverse("graficas") + "#reportes", fetch_redirect_response=False)

    def test_todo_en_csv_no_se_permite(self):
        respuesta = self.pedir("todo", formato="csv")
        self.assertEqual(respuesta.status_code, 302)

    def test_fecha_futura_no_se_permite(self):
        respuesta = self.pedir("comidas", hasta=self.hoy + timedelta(days=1))
        self.assertEqual(respuesta.status_code, 302)

    def test_campo_vacio_dice_cual_es(self):
        respuesta = self.client.get(reverse("reporte"), {
            "contenido": "comidas", "formato": "csv", "desde": self.ayer.isoformat(), "hasta": "",
        })
        mensajes = [str(m) for m in get_messages(respuesta.wsgi_request)]
        self.assertEqual(len(mensajes), 1)
        self.assertTrue(mensajes[0].startswith("Hasta: "))

    def test_descripcion_que_parece_formula_queda_como_texto(self):
        Comida.objects.create(usuario=self.usuario, fecha=self.hoy, tipo=Tipo.CENA, calorias=300,
                              descripcion="=2 huevos\x0b")
        hoja = load_workbook(io.BytesIO(self.pedir("comidas", formato="xlsx").content))["Comidas"]
        celda = hoja.cell(row=hoja.max_row, column=4)
        self.assertEqual(celda.value, "=2 huevos")
        self.assertEqual(celda.data_type, "s")
        self.assertEqual(self.filas_csv(self.pedir("comidas"))[-1][3], "'=2 huevos\x0b")

    def test_semanas_y_meses_no_pasan_del_rango(self):
        desde = self.hoy - timedelta(days=30)
        for contenido in ("semanas", "meses"):
            filas = self.filas_csv(self.pedir(contenido, desde=desde))[1:]
            self.assertTrue(filas)
            self.assertGreaterEqual(filas[0][0], desde.isoformat())
            self.assertLessEqual(filas[-1][1], self.hoy.isoformat())

    def test_graficas_ofrecen_el_formulario(self):
        self.assertContains(self.client.get(reverse("graficas")), 'action="/graficas/reporte/"')

    def test_sin_sesion_no_descarga(self):
        self.client.logout()
        self.assertEqual(self.pedir("comidas").status_code, 302)


class MigracionTiposTests(TestCase):
    """Las comidas anteriores a los tipos se clasifican por la hora en que se
    anotaron o, si se anotaron otro día, por su orden en el día."""

    migracion = import_module("seguimiento.migrations.0006_tipo_y_proteina_comida")

    def test_la_tabla_de_horas_coincide_con_la_de_calculos(self):
        self.assertEqual(self.migracion.HORAS_POR_TIPO, calculos.HORAS_POR_TIPO)

    def test_asigna_por_la_hora_en_que_se_anoto(self):
        ana = User.objects.create_user("ana")
        dia = date(2026, 11, 2)
        bogota = zoneinfo.ZoneInfo("America/Bogota")
        horas = {7: Tipo.DESAYUNO, 10: Tipo.MEDIA_MANANA, 13: Tipo.ALMUERZO, 16: Tipo.MEDIA_TARDE, 20: Tipo.CENA}
        comidas = {}
        for hora in horas:
            comida = Comida.objects.create(usuario=ana, fecha=dia, tipo=Tipo.DESAYUNO, calorias=100)
            Comida.objects.filter(pk=comida.pk).update(creada=datetime(2026, 11, 2, hora, 30, tzinfo=bogota))
            comidas[hora] = comida
        # Anotada pasada la medianoche: es de otro día, así que cuenta su orden (la sexta: cena).
        tarde = Comida.objects.create(usuario=ana, fecha=dia, tipo=Tipo.DESAYUNO, calorias=100)
        Comida.objects.filter(pk=tarde.pk).update(creada=datetime(2026, 11, 3, 0, 30, tzinfo=bogota))

        self.migracion.asignar_tipos(apps, None)

        for hora, tipo in horas.items():
            self.assertEqual(Comida.objects.get(pk=comidas[hora].pk).tipo, tipo, hora)
        self.assertEqual(Comida.objects.get(pk=tarde.pk).tipo, Tipo.CENA)

    def test_si_se_anoto_otro_dia_asigna_por_orden(self):
        ana = User.objects.create_user("ana")
        Perfil.objects.create(usuario=ana, peso_inicial=90, peso_meta=80, fecha_inicio=date(2026, 1, 1))
        dia, otro_dia = date(2026, 11, 2), date(2026, 11, 3)
        creadas = [Comida.objects.create(usuario=ana, fecha=dia, tipo=Tipo.DESAYUNO, calorias=100 + i) for i in range(4)]
        sola = Comida.objects.create(usuario=ana, fecha=otro_dia, tipo=Tipo.CENA, calorias=500)

        self.migracion.asignar_tipos(apps, None)

        tipos = [Comida.objects.get(pk=c.pk).tipo for c in creadas]
        self.assertEqual(tipos, [Tipo.DESAYUNO, Tipo.ALMUERZO, Tipo.CENA, Tipo.CENA])
        self.assertEqual(Comida.objects.get(pk=sola.pk).tipo, Tipo.DESAYUNO)
