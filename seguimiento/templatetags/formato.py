from django import template
from django.template.defaultfilters import floatformat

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
