from datetime import date, timedelta
from decimal import Decimal

from django.test import SimpleTestCase

from seguimiento import calculos


class PromedioMovilTests(SimpleTestCase):
    def test_promedia_solo_los_dias_con_pesaje_en_la_ventana(self):
        pesajes = {date(2026, 11, 1): 90.0, date(2026, 11, 4): 88.0, date(2026, 11, 7): 86.0}
        fechas = calculos.dias_entre(date(2026, 11, 7), date(2026, 11, 8))
        # El 7 entran los tres pesajes; el 8 el del día 1 ya quedó fuera de la ventana.
        self.assertEqual(calculos.promedio_movil(pesajes, fechas), [88.0, 87.0])

    def test_sin_pesajes_en_la_ventana_devuelve_none(self):
        pesajes = {date(2026, 11, 1): 90.0}
        self.assertEqual(calculos.promedio_movil(pesajes, [date(2026, 11, 10)]), [None])


class PasosSemanaTests(SimpleTestCase):
    def test_suma_de_lunes_a_hoy_e_ignora_dias_sin_pasos(self):
        hoy = date(2026, 11, 12)  # jueves
        pasos = {
            date(2026, 11, 8): 20_000,  # domingo anterior: fuera
            date(2026, 11, 9): 6_000,
            date(2026, 11, 10): None,
            date(2026, 11, 11): 9_000,
        }
        self.assertEqual(calculos.pasos_semana(pasos, hoy), 15_000)

    def test_sin_pasos_es_cero(self):
        self.assertEqual(calculos.pasos_semana({}, date(2026, 11, 12)), 0)


class ProgresoTests(SimpleTestCase):
    def test_a_mitad_de_camino(self):
        r = calculos.progreso(Decimal("90.0"), Decimal("80.0"), Decimal("85.0"))
        self.assertEqual(r["perdidos"], Decimal("5.0"))
        self.assertEqual(r["faltan"], Decimal("5.0"))
        self.assertEqual(r["fraccion"], 0.5)

    def test_por_encima_del_inicio_no_avanza(self):
        r = calculos.progreso(Decimal("90.0"), Decimal("80.0"), Decimal("91.0"))
        self.assertEqual(r["perdidos"], Decimal("-1.0"))
        self.assertEqual(r["fraccion"], 0.0)

    def test_pasada_la_meta_no_faltan_kilos(self):
        r = calculos.progreso(Decimal("90.0"), Decimal("80.0"), Decimal("79.0"))
        self.assertEqual(r["faltan"], Decimal("0"))
        self.assertEqual(r["fraccion"], 1.0)


class InicioDeRangoTests(SimpleTestCase):
    def test_rangos(self):
        hoy = date(2026, 11, 30)
        self.assertEqual(calculos.inicio_de_rango("30", hoy, None), date(2026, 11, 1))
        self.assertEqual(calculos.inicio_de_rango("todo", hoy, date(2026, 1, 5)), date(2026, 1, 5))
        self.assertEqual(calculos.inicio_de_rango("todo", hoy, None), hoy)
        self.assertEqual(calculos.inicio_de_rango("90", hoy, None), date(2026, 9, 2))


class EdadTests(SimpleTestCase):
    def test_cumple_anos_el_dia_del_cumpleanos(self):
        self.assertEqual(calculos.edad(date(1990, 5, 20), date(2026, 5, 19)), 35)
        self.assertEqual(calculos.edad(date(1990, 5, 20), date(2026, 5, 20)), 36)

    def test_nacido_el_29_de_febrero_cumple_el_1_de_marzo(self):
        self.assertEqual(calculos.edad(date(2000, 2, 29), date(2026, 2, 28)), 25)
        self.assertEqual(calculos.edad(date(2000, 2, 29), date(2026, 3, 1)), 26)


class CaloriasObjetivoTests(SimpleTestCase):
    def test_mujer_con_deficit_de_500(self):
        # Reposo: 10·70 + 6,25·165 − 5·30 − 161 = 1420,25; mantenimiento ×1,2 = 1704,3.
        calorias = calculos.calorias_objetivo("F", Decimal("70"), 165, 30)
        self.assertEqual((calorias["reposo"], calorias["mantenimiento"], calorias["objetivo"]), (1420, 1704, 1204))

    def test_hombre_con_deficit_de_500(self):
        # Reposo: 10·90 + 6,25·180 − 5·35 + 5 = 1855; mantenimiento ×1,2 = 2226.
        calorias = calculos.calorias_objetivo("M", Decimal("90"), 180, 35)
        self.assertEqual((calorias["mantenimiento"], calorias["objetivo"]), (2226, 1726))

    def test_objetivo_no_baja_del_minimo_seguro(self):
        self.assertEqual(calculos.calorias_objetivo("F", Decimal("50"), 150, 60)["objetivo"], 1200)
        self.assertEqual(calculos.calorias_objetivo("M", Decimal("55"), 160, 70)["objetivo"], 1500)

    def test_sin_datos_completos_no_hay_objetivo(self):
        self.assertIsNone(calculos.calorias_objetivo("", Decimal("70"), 165, 30))
        self.assertIsNone(calculos.calorias_objetivo("X", Decimal("70"), 165, 30))
        self.assertIsNone(calculos.calorias_objetivo("F", Decimal("70"), None, 30))
        self.assertIsNone(calculos.calorias_objetivo("F", Decimal("70"), 165, None))


class ObjetivoDelDiaTests(SimpleTestCase):
    def test_suma_las_calorias_activas(self):
        self.assertEqual(calculos.objetivo_del_dia(1500, 350), 1850)

    def test_sin_calorias_activas_queda_el_objetivo(self):
        self.assertEqual(calculos.objetivo_del_dia(1500, None), 1500)


class CaloriasSemanaTests(SimpleTestCase):
    # El 16 de noviembre de 2026 es lunes.
    LUNES = date(2026, 11, 16)

    def test_el_lunes_cuenta_los_siete_dias(self):
        semana = calculos.calorias_semana(1500, {self.LUNES: 600}, {}, self.LUNES)
        self.assertEqual(semana["presupuesto"], 7 * 1500)
        self.assertEqual(semana["restan"], 7 * 1500 - 600)
        self.assertEqual(semana["restan_hoy"], 900)
        self.assertEqual(semana["dias_siguientes"], 6)
        self.assertEqual(semana["primer_dia_siguiente"], self.LUNES + timedelta(days=1))
        # Las 900 que quedan hoy se reservan para hoy: de martes a domingo, el objetivo completo.
        self.assertEqual(semana["por_dia"], 1500)
        self.assertEqual(semana["domingo"], date(2026, 11, 22))

    def test_dia_pasado_sin_comidas_sale_del_presupuesto(self):
        miercoles = self.LUNES + timedelta(days=2)
        calorias = {self.LUNES: 1400, self.LUNES - timedelta(days=1): 3000}
        semana = calculos.calorias_semana(1500, calorias, {}, miercoles)
        # Cuentan lunes, hoy y los cuatro que faltan; el martes no. El domingo anterior es de otra semana.
        self.assertEqual(semana["presupuesto"], 6 * 1500)
        self.assertEqual(semana["consumidas"], 1400)
        self.assertEqual(semana["dias_sin_comidas"], 1)
        self.assertEqual(semana["dias_siguientes"], 4)

    def test_el_domingo_no_reparte_entre_dias_siguientes(self):
        domingo = self.LUNES + timedelta(days=6)
        calorias = {self.LUNES + timedelta(days=i): 1500 for i in range(6)}
        semana = calculos.calorias_semana(1500, calorias, {self.LUNES: 300, domingo: 200}, domingo)
        self.assertEqual(semana["presupuesto"], 7 * 1500 + 500)
        self.assertEqual(semana["restan"], 1500 + 500)
        self.assertEqual(semana["dias_siguientes"], 0)
        self.assertIsNone(semana["primer_dia_siguiente"])
        self.assertIsNone(semana["por_dia"])

    def test_por_dia_no_cuenta_lo_que_queda_de_hoy(self):
        # Como en el mockup: un martes con lo de hoy sin terminar.
        martes = self.LUNES + timedelta(days=1)
        calorias = {self.LUNES: 1735, martes: 1862}
        semana = calculos.calorias_semana(2000, calorias, {}, martes)
        self.assertEqual(semana["restan"], 14000 - 3597)
        self.assertEqual(semana["restan_hoy"], 138)
        # Lo que queda menos lo de hoy, entre miércoles y domingo; el texto usa los mismos 5 días.
        self.assertEqual(semana["por_dia"], round((14000 - 3597 - 138) / 5))
        self.assertEqual(semana["por_dia"] * semana["dias_siguientes"] + semana["restan_hoy"], semana["restan"])

    def test_si_hoy_te_pasaste_el_exceso_sale_de_los_dias_siguientes(self):
        miercoles = self.LUNES + timedelta(days=2)
        calorias = {self.LUNES: 1500, self.LUNES + timedelta(days=1): 1500, miercoles: 2000}
        semana = calculos.calorias_semana(1500, calorias, {}, miercoles)
        self.assertEqual(semana["restan_hoy"], -500)
        self.assertEqual(semana["por_dia"], (4 * 1500 - 500) / 4)

    def test_por_dia_reparte_el_margen_de_los_dias_pasados(self):
        miercoles = self.LUNES + timedelta(days=2)
        calorias = {self.LUNES: 1200, self.LUNES + timedelta(days=1): 1300, miercoles: 800}
        semana = calculos.calorias_semana(1500, calorias, {}, miercoles)
        # Lunes y martes dejaron 500 kcal de margen para los cuatro días después de hoy.
        self.assertEqual(semana["por_dia"], 1625)

    def test_restan_negativo_si_te_pasas(self):
        sabado = self.LUNES + timedelta(days=5)
        calorias = {self.LUNES + timedelta(days=i): 3000 for i in range(6)}
        semana = calculos.calorias_semana(1500, calorias, {}, sabado)
        self.assertEqual(semana["restan"], 7 * 1500 - 6 * 3000)

    def test_avisa_si_el_por_dia_queda_bajo_el_minimo(self):
        miercoles = self.LUNES + timedelta(days=2)
        calorias = {self.LUNES: 2300, self.LUNES + timedelta(days=1): 2300, miercoles: 600}
        semana = calculos.calorias_semana(1500, calorias, {}, miercoles, minimo=1200)
        # Quedan 5.300; 900 son de hoy y el resto da 1.100 por día de jueves a domingo.
        self.assertEqual(semana["por_dia"], 1100)
        self.assertTrue(semana["bajo_minimo"])

    def test_avisa_aunque_lo_que_queda_sea_solo_lo_de_hoy(self):
        miercoles = self.LUNES + timedelta(days=2)
        calorias = {self.LUNES: 4500, self.LUNES + timedelta(days=1): 4500, miercoles: 300}
        semana = calculos.calorias_semana(1500, calorias, {}, miercoles, minimo=1200)
        self.assertGreaterEqual(semana["restan"], 0)
        self.assertLessEqual(semana["por_dia"], 0)
        self.assertTrue(semana["bajo_minimo"])

    def test_el_domingo_compara_lo_que_habia_para_hoy(self):
        domingo = self.LUNES + timedelta(days=6)
        pasados = {self.LUNES + timedelta(days=i): 1550 for i in range(6)}
        # Quedan 200 de la semana, pero con 1.000 ya comidos hoy, hoy tenía 1.200: el mínimo justo.
        semana = calculos.calorias_semana(1500, {**pasados, domingo: 1000}, {}, domingo, minimo=1200)
        self.assertEqual(semana["restan"], 200)
        self.assertFalse(semana["bajo_minimo"])
        # Con 1.600 por día hasta el sábado, el domingo empieza con 900: bajo el mínimo.
        pasados = {self.LUNES + timedelta(days=i): 1600 for i in range(6)}
        semana = calculos.calorias_semana(1500, pasados, {}, domingo, minimo=1200)
        self.assertEqual(semana["restan"], 900)
        self.assertTrue(semana["bajo_minimo"])

    def test_no_avisa_con_margen_ni_si_ya_te_pasaste(self):
        miercoles = self.LUNES + timedelta(days=2)
        holgada = calculos.calorias_semana(1500, {miercoles: 500}, {}, miercoles, minimo=1200)
        self.assertFalse(holgada["bajo_minimo"])
        pasada = calculos.calorias_semana(1500, {self.LUNES: 9000, miercoles: 500}, {}, miercoles, minimo=1200)
        self.assertLess(pasada["restan"], 0)
        self.assertFalse(pasada["bajo_minimo"])
        self.assertFalse(calculos.calorias_semana(1500, {}, {}, miercoles)["bajo_minimo"])

    def test_trae_los_siete_dias_con_su_objetivo(self):
        miercoles = self.LUNES + timedelta(days=2)
        calorias = {self.LUNES: 1800, self.LUNES + timedelta(days=1): 1400}
        dias = calculos.calorias_semana(1500, calorias, {self.LUNES: 200}, miercoles)["dias"]
        self.assertEqual(len(dias), 7)
        self.assertEqual([d["cuando"] for d in dias], ["pasado", "pasado", "hoy", *["futuro"] * 4])
        self.assertEqual((dias[0]["objetivo"], dias[0]["pasado_del_objetivo"]), (1700, True))
        self.assertFalse(dias[1]["pasado_del_objetivo"])
        self.assertIsNone(dias[2]["kcal"])


class DiasEnObjetivoTests(SimpleTestCase):
    def test_cuenta_solo_dias_con_comidas(self):
        calorias = [1500, None, 2100, 1800]
        objetivos = [1700, 1700, 2050, 1800]
        # 1500 ≤ 1700 y 1800 ≤ 1800 quedan dentro; el día sin comidas no cuenta.
        self.assertEqual(calculos.dias_en_objetivo(calorias, objetivos), {"dentro": 2, "con_comidas": 3})


class CambioEnRangoTests(SimpleTestCase):
    def test_compara_la_primera_y_la_ultima_medida_aunque_lleguen_desordenadas(self):
        valores = {date(2026, 11, 15): Decimal("79.5"), date(2026, 11, 1): Decimal("82.5"), date(2026, 11, 8): Decimal("81")}
        resultado = calculos.cambio_en_rango(valores)
        self.assertEqual(resultado["desde"], date(2026, 11, 1))
        self.assertEqual(resultado["hasta"], date(2026, 11, 15))
        self.assertEqual(resultado["mediciones"], 3)
        self.assertEqual(resultado["cambio"], Decimal("-3.0"))

    def test_con_una_sola_medida_no_hay_cambio(self):
        resultado = calculos.cambio_en_rango({date(2026, 11, 1): Decimal("80")})
        self.assertEqual(resultado["mediciones"], 1)
        self.assertEqual(resultado["cambio"], 0)

    def test_sin_medidas_devuelve_none(self):
        self.assertIsNone(calculos.cambio_en_rango({}))


class ProteinaObjetivoTests(SimpleTestCase):
    def test_minimo_e_ideal_por_kilo(self):
        resultado = calculos.proteina_objetivo(Decimal("90.0"))
        self.assertEqual(resultado["minimo"], 108)  # 1,2 × 90
        self.assertEqual(resultado["ideal"], 144)  # 1,6 × 90

    def test_redondea_a_gramos_enteros(self):
        self.assertEqual(calculos.proteina_objetivo(Decimal("72.4"))["minimo"], 87)  # 86,88

    def test_sin_peso_devuelve_none(self):
        self.assertIsNone(calculos.proteina_objetivo(None))


class EstadoProteinaTests(SimpleTestCase):
    objetivo = {"minimo": 100, "ideal": 130}

    def test_bajo_el_minimo_cuenta_lo_que_falta_para_el_minimo(self):
        self.assertEqual(calculos.estado_proteina(Decimal("62.5"), self.objetivo),
                         {"estado": "bajo", "faltan": Decimal("37.5")})

    def test_sin_proteina_anotada_cuenta_como_cero(self):
        self.assertEqual(calculos.estado_proteina(None, self.objetivo), {"estado": "bajo", "faltan": 100})

    def test_en_el_minimo_cuenta_lo_que_falta_para_el_ideal(self):
        self.assertEqual(calculos.estado_proteina(100, self.objetivo), {"estado": "minimo", "faltan": 30})

    def test_en_el_ideal_o_mas_no_falta_nada(self):
        self.assertEqual(calculos.estado_proteina(130, self.objetivo), {"estado": "ideal", "faltan": 0})
        self.assertEqual(calculos.estado_proteina(160, self.objetivo), {"estado": "ideal", "faltan": 0})


class TipoPorHoraTests(SimpleTestCase):
    def test_cada_franja_del_dia(self):
        casos = {0: 1, 9: 1, 10: 2, 11: 2, 12: 3, 14: 3, 15: 4, 17: 4, 18: 5, 23: 5}
        for hora, tipo in casos.items():
            self.assertEqual(calculos.tipo_por_hora(hora), tipo, hora)


def dia(fecha, peso=None, pasos=None, calorias=None, proteina=None, minima=100):
    return {"fecha": fecha, "peso": peso, "pasos": pasos, "calorias": calorias, "proteina": proteina,
            "proteina_minima": minima}


class ResumenPorPeriodoTests(SimpleTestCase):
    def setUp(self):
        # Del domingo 8 al martes 17 de noviembre de 2026; los lunes son 2, 9 y 16.
        self.dias = [
            dia(date(2026, 11, 8), peso=Decimal("90.0"), calorias=2000, proteina=Decimal("80")),
            dia(date(2026, 11, 9), peso=Decimal("89.6"), pasos=6000, calorias=1500, proteina=Decimal("110")),
            dia(date(2026, 11, 11), pasos=8000),
            dia(date(2026, 11, 13), peso=Decimal("89.0"), calorias=1700, proteina=Decimal("100")),
            dia(date(2026, 11, 17), calorias=1600),
        ]

    def test_agrupa_por_semana_de_lunes_a_domingo(self):
        semanas = calculos.resumen_por_periodo(self.dias, "semana")
        self.assertEqual([s["inicio"] for s in semanas], [date(2026, 11, 2), date(2026, 11, 9), date(2026, 11, 16)])
        media = semanas[1]
        self.assertEqual(media["dias_con_comidas"], 2)
        self.assertEqual(media["calorias_total"], 3200)
        self.assertEqual(media["calorias_promedio"], 1600)
        self.assertEqual(media["proteina_promedio"], Decimal("105"))
        self.assertEqual(media["dias_proteina_cumplida"], 2)
        self.assertEqual(media["cambio_peso"], Decimal("-0.6"))
        self.assertEqual(media["pasos_promedio"], 7000)

    def test_semana_sin_proteina_ni_peso(self):
        ultima = calculos.resumen_por_periodo(self.dias, "semana")[-1]
        self.assertIsNone(ultima["proteina_promedio"])
        self.assertIsNone(ultima["peso_promedio"])
        self.assertIsNone(ultima["cambio_peso"])
        self.assertEqual(ultima["dias_proteina_cumplida"], 0)

    def test_agrupa_por_mes(self):
        dias = [*self.dias, dia(date(2026, 12, 1), calorias=1800)]
        meses = calculos.resumen_por_periodo(dias, "mes")
        self.assertEqual([m["inicio"] for m in meses], [date(2026, 11, 1), date(2026, 12, 1)])
        self.assertEqual(meses[0]["calorias_total"], 6800)
        self.assertEqual(meses[1]["dias_con_comidas"], 1)


class SemanasDelHistorialTests(SimpleTestCase):
    def dia(self, fecha, kcal=None, pasos=None):
        return {"fecha": fecha, "kcal": kcal, "pasos": pasos}

    def test_agrupa_de_lunes_a_domingo_y_de_la_mas_reciente(self):
        dias = [self.dia(date(2026, 12, d)) for d in (6, 7, 13, 14)]  # dom 6, lun 7, dom 13, lun 14
        semanas = calculos.semanas_del_historial(dias)
        self.assertEqual([s["lunes"] for s in semanas], [date(2026, 12, 14), date(2026, 12, 7), date(2026, 11, 30)])
        self.assertEqual([d["fecha"].day for d in semanas[1]["dias"]], [13, 7])
        self.assertEqual(semanas[1]["domingo"], date(2026, 12, 13))

    def test_promedios_solo_con_los_dias_que_tienen_el_dato(self):
        dias = [self.dia(date(2026, 12, 8), kcal=1800, pasos=6000), self.dia(date(2026, 12, 9), kcal=2001),
                self.dia(date(2026, 12, 10))]
        semana = calculos.semanas_del_historial(dias)[0]
        self.assertEqual((semana["promedio_kcal"], semana["promedio_pasos"]), (1900, 6000))

    def test_sin_datos_los_promedios_son_none(self):
        semana = calculos.semanas_del_historial([self.dia(date(2026, 12, 8))])[0]
        self.assertIsNone(semana["promedio_kcal"])
        self.assertIsNone(semana["promedio_pasos"])


class PorcentajeTests(SimpleTestCase):
    def test_redondea_y_puede_pasar_de_100(self):
        self.assertEqual(calculos.porcentaje(2107, 2147), 98)
        self.assertEqual(calculos.porcentaje(1, 8), 13)  # 12,5 redondea hacia arriba
        self.assertEqual(calculos.porcentaje(2877, 2147), 134)
        self.assertEqual(calculos.porcentaje(Decimal("132.5"), 142), 93)
        self.assertEqual(calculos.porcentaje(0, 2000), 0)

    def test_sin_total_o_sin_valor_es_none(self):
        self.assertIsNone(calculos.porcentaje(500, 0))
        self.assertIsNone(calculos.porcentaje(500, None))
        self.assertIsNone(calculos.porcentaje(None, 2000))

    def test_cada_dia_de_la_semana_trae_su_porcentaje(self):
        hoy = date(2026, 12, 17)  # jueves
        lunes = date(2026, 12, 14)
        semana = calculos.calorias_semana(2000, {lunes: 1500, hoy: 2680}, {hoy: 100}, hoy)
        porcentajes = [d["porcentaje"] for d in semana["dias"]]
        # Lunes 75 %, martes y miércoles sin comidas, hoy 2.680 de 2.100, el resto aún no llega.
        self.assertEqual(porcentajes, [75, None, None, 128, None, None, None])
