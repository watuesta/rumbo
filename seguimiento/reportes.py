"""Reportes descargables: tablas de comidas y resúmenes en CSV o Excel.

Las funciones reciben datos ya filtrados por usuario y rango: este módulo no
consulta la base de datos.
"""

import csv
import io
from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal
from typing import NamedTuple

from django.utils.formats import date_format
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font

from . import calculos
from .forms import MEDIDAS, RegistroDiarioForm
from .models import Comida


class Tabla(NamedTuple):
    nombre: str
    encabezados: list
    filas: list


def _dia_semana(fecha):
    return date_format(fecha, "l").capitalize()


def _redondear(valor, decimales=1):
    if valor is None:
        return None
    return round(Decimal(valor), decimales) if decimales else round(valor)


def tabla_comidas(comidas):
    """Una fila por comida, en orden de fecha y tipo."""
    filas = [
        [c.fecha, _dia_semana(c.fecha), c.get_tipo_display(), c.descripcion, c.calorias, c.proteina]
        for c in comidas
    ]
    return Tabla("Comidas", ["Fecha", "Día", "Tipo", "Descripción", "Kcal", "Proteína (g)"], filas)


def dias_del_rango(registros, comidas, pesajes, desde, hasta, objetivo_kcal, proteina_minima):
    """Un dict por cada día del rango con registro o comidas, en orden.

    `pesajes` es {fecha: peso} desde 6 días antes de `desde`, para que el
    promedio móvil arranque completo. `objetivo_kcal` es el objetivo base sin
    activas (None si el perfil está incompleto).
    """
    por_fecha = {r.fecha: r for r in registros}
    comidas_por_fecha = {}
    for c in comidas:
        comidas_por_fecha.setdefault(c.fecha, []).append(c)
    fechas = [f for f in calculos.dias_entre(desde, hasta) if f in por_fecha or f in comidas_por_fecha]
    tendencia = dict(zip(fechas, calculos.promedio_movil(pesajes, fechas)))

    dias = []
    for f in fechas:
        registro = por_fecha.get(f)
        del_dia = comidas_por_fecha.get(f, [])
        activas = registro.calorias_activas if registro else None
        calorias = sum(c.calorias for c in del_dia) if del_dia else None
        con_proteina = [c.proteina for c in del_dia if c.proteina is not None]
        objetivo = calculos.objetivo_del_dia(objetivo_kcal, activas) if objetivo_kcal is not None else None
        dias.append({
            "fecha": f,
            "peso": registro.peso if registro else None,
            "tendencia": tendencia[f],
            "pasos": registro.pasos if registro else None,
            "activas": activas,
            "calorias": calorias,
            "objetivo": objetivo,
            "diferencia": calorias - objetivo if calorias is not None and objetivo is not None else None,
            "proteina": sum(con_proteina) if con_proteina else None,
            "proteina_minima": proteina_minima,
            "comidas": len(del_dia),
            "por_tipo": {
                tipo: sum(c.calorias for c in del_dia if c.tipo == tipo) or None for tipo in Comida.Tipo.values
            },
            "medidas": [getattr(registro, m) if registro else None for m in MEDIDAS],
        })
    return dias


def tabla_dias(dias):
    etiquetas = RegistroDiarioForm.base_fields
    encabezados = [
        "Fecha", "Día", "Peso (kg)", "Peso promedio 7 días (kg)", "Pasos", "Kcal activas", "Kcal consumidas",
        "Objetivo kcal", "Diferencia kcal", "Proteína (g)", "Proteína mínima (g)", "Comidas",
        *(f"Kcal {nombre.lower()}" for nombre in Comida.Tipo.labels),
        *(f"{etiquetas[m].label} (cm)" for m in MEDIDAS),
    ]
    filas = [
        [
            d["fecha"], _dia_semana(d["fecha"]), d["peso"], _redondear(d["tendencia"], 2), d["pasos"],
            d["activas"], d["calorias"], d["objetivo"], d["diferencia"], d["proteina"], d["proteina_minima"],
            d["comidas"], *d["por_tipo"].values(), *d["medidas"],
        ]
        for d in dias
    ]
    return Tabla("Por día", encabezados, filas)


def fin_de_periodo(inicio, periodo):
    if periodo == "semana":
        return inicio + timedelta(days=6)
    return date(inicio.year, inicio.month, monthrange(inicio.year, inicio.month)[1])


def tabla_periodos(dias, periodo, desde, hasta):
    """Resumen por semana (de lunes a domingo) o por mes.

    Las fechas de cada fila se recortan al rango pedido: una semana o un mes a
    medias no dice que llega más allá de `hasta`.
    """
    filas = [
        [
            max(r["inicio"], desde), min(fin_de_periodo(r["inicio"], periodo), hasta),
            r["dias_con_comidas"], r["calorias_total"],
            _redondear(r["calorias_promedio"], 0), _redondear(r["proteina_promedio"]), r["dias_proteina_cumplida"],
            _redondear(r["peso_promedio"]), r["cambio_peso"], _redondear(r["pasos_promedio"], 0),
        ]
        for r in calculos.resumen_por_periodo(dias, periodo)
    ]
    encabezados = [
        "Desde", "Hasta", "Días con comidas", "Kcal total", "Kcal promedio por día",
        "Proteína promedio por día (g)", "Días con la proteína mínima", "Peso promedio (kg)",
        "Cambio de peso (kg)", "Pasos promedio",
    ]
    return Tabla("Por semana" if periodo == "semana" else "Por mes", encabezados, filas)


def tabla_tipos(comidas):
    """Cuánto pesa cada tipo de comida en el total del rango."""
    total = sum(c.calorias for c in comidas)
    filas = []
    for tipo, nombre in Comida.Tipo.choices:
        del_tipo = [c for c in comidas if c.tipo == tipo]
        if not del_tipo:
            continue
        kcal = sum(c.calorias for c in del_tipo)
        proteinas = [c.proteina for c in del_tipo if c.proteina is not None]
        filas.append([
            nombre, len(del_tipo), kcal, round(kcal / len(del_tipo)), _redondear(Decimal(kcal * 100) / total),
            sum(proteinas) if proteinas else None,
            _redondear(sum(proteinas) / len(proteinas)) if proteinas else None,
        ])
    encabezados = [
        "Tipo", "Comidas", "Kcal total", "Kcal promedio", "% de las kcal", "Proteína total (g)",
        "Proteína promedio (g)",
    ]
    return Tabla("Por tipo de comida", encabezados, filas)


def _texto_csv(valor):
    """Fechas en ISO y decimales con coma, como los espera Excel en español."""
    if valor is None:
        return ""
    if isinstance(valor, date):
        return valor.isoformat()
    if isinstance(valor, (Decimal, float)):
        return f"{Decimal(str(valor)).normalize():f}".replace(".", ",")
    texto = str(valor)
    # Un texto que empieza así Excel lo abre como fórmula: el apóstrofo lo deja como texto.
    if texto.startswith(("=", "+", "-", "@")):
        return "'" + texto
    return texto


def a_csv(tabla):
    salida = io.StringIO()
    escritor = csv.writer(salida, delimiter=";")
    escritor.writerow(tabla.encabezados)
    escritor.writerows([_texto_csv(v) for v in fila] for fila in tabla.filas)
    # La marca BOM hace que Excel reconozca las tildes.
    return ("﻿" + salida.getvalue()).encode("utf-8")


def _valor_xlsx(valor):
    if isinstance(valor, Decimal):
        return float(valor)
    if isinstance(valor, str):
        # Los caracteres de control pegados en una descripción no caben en un Excel.
        return ILLEGAL_CHARACTERS_RE.sub("", valor)
    return valor


def a_xlsx(tablas):
    libro = Workbook()
    libro.remove(libro.active)
    negrita = Font(bold=True)
    for tabla in tablas:
        hoja = libro.create_sheet(tabla.nombre)
        hoja.append(tabla.encabezados)
        for celda in hoja[1]:
            celda.font = negrita
        for fila in tabla.filas:
            hoja.append([_valor_xlsx(v) for v in fila])
            for celda in hoja[hoja.max_row]:
                # openpyxl toma como fórmula todo texto que empieza por "=".
                if celda.data_type == "f":
                    celda.data_type = "s"
        hoja.freeze_panes = "A2"
        for columna in hoja.columns:
            for celda in columna[1:]:
                if isinstance(celda.value, date):
                    celda.number_format = "dd/mm/yyyy"
            ancho = max(len(_texto_csv(c.value)) for c in columna)
            hoja.column_dimensions[columna[0].column_letter].width = min(max(ancho + 2, 10), 45)
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()
