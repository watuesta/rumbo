from django import template
from django.template.defaultfilters import floatformat
from django.utils import timezone
from django.utils.formats import date_format

from seguimiento import calculos

register = template.Library()


@register.filter
def kg(valor):
    """Peso o medida con un decimal y coma decimal: 84,2."""
    return "" if valor is None else floatformat(valor, 1)


@register.filter
def kg_abs(valor):
    return "" if valor is None else floatformat(abs(valor), 1)


@register.filter
def absoluto(valor):
    return "" if valor is None else abs(valor)


@register.filter
def gramos(valor):
    """Gramos sin decimal si es entero y con uno si no: 85 o 85,5."""
    return "" if valor is None else floatformat(valor, -1)


@register.filter
def hace(momento):
    """Tiempo desde un datetime, en corto: "hace 2 h", "ayer a las 21:04"."""
    if momento is None:
        return ""
    local, ahora = timezone.localtime(momento), timezone.localtime()
    texto = calculos.hace_cuanto(local, ahora)
    if texto is None:
        formato = r"j \d\e F" if local.year == ahora.year else r"j \d\e F \d\e Y"
        texto = f"el {date_format(local, formato).lower()}"
    return texto


@register.filter
def porcentaje(valor, total):
    """Porcentaje entero de valor sobre total: {{ comidas|porcentaje:objetivo }}."""
    resultado = calculos.porcentaje(valor, total)
    return "" if resultado is None else resultado
