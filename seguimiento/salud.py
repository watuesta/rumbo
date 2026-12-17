"""Sincronización con Apple Salud: tokens, lectura de cifras y reglas de reemplazo.

Funciones puras: la vista `api_salud` consulta la base y les pasa los objetos.
"""

import hashlib
import math
import re
import secrets
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from .models import RegistroDiario

# Mismos máximos que los validadores de RegistroDiario.
MAXIMO_PASOS = 200_000
MAXIMO_ACTIVAS = 5_000

# "12.345" o "1,234": con un solo separador seguido de tres cifras no se sabe si
# es de miles (es-CO usa el punto) o decimal.
AMBIGUO = re.compile(r"^\d{1,3}([.,]\d{3})+$")

# Campo del JSON → (campo del registro, campo de origen, máximo).
CAMPOS = {
    "pasos": ("pasos", "origen_pasos", MAXIMO_PASOS),
    "kcal_activas": ("calorias_activas", "origen_activas", MAXIMO_ACTIVAS),
}


def hash_token(token):
    return hashlib.sha256(token.encode()).hexdigest()


def generar_token():
    """Token nuevo (256 bits) y su hash; solo el hash se guarda."""
    token = secrets.token_urlsafe(32)
    return token, hash_token(token)


def token_del_header(valor):
    """El token de un header "Bearer <token>", o None si no tiene esa forma."""
    partes = (valor or "").split()
    if len(partes) != 2 or partes[0].lower() != "bearer":
        return None
    return partes[1]


def entero_no_negativo(valor, maximo):
    """Número del atajo redondeado a entero, o ValueError si no sirve.

    Acepta números y texto con punto o coma decimal ("8123,6"). Rechaza el texto
    en que no se sabe cuál es el decimal: con punto y coma a la vez ("1.234,5") o
    con un separador seguido de tres cifras ("12.345").
    """
    if isinstance(valor, bool):
        raise ValueError("no es un número")
    if isinstance(valor, str):
        texto = valor.strip()
        if ("," in texto and "." in texto) or AMBIGUO.match(texto):
            raise ValueError("no se sabe si el punto o la coma es de miles; mándalo como Número en el atajo")
        valor = texto.replace(",", ".")
    elif isinstance(valor, float):
        if not math.isfinite(valor):
            raise ValueError("no es un número")
        valor = repr(valor)
    elif not isinstance(valor, int):
        raise ValueError("no es un número")
    try:
        numero = Decimal(valor)
    except InvalidOperation:
        raise ValueError("no es un número")
    if not numero.is_finite():
        raise ValueError("no es un número")
    if numero < 0:
        raise ValueError("no puede ser negativo")
    # Antes de redondear: quantize falla con números de más de 28 cifras.
    if numero >= maximo + 1:
        raise ValueError(f"no puede pasar de {maximo}")
    entero = int(numero.quantize(Decimal(1), rounding=ROUND_HALF_UP))
    if entero > maximo:
        raise ValueError(f"no puede pasar de {maximo}")
    return entero


def aplicar_sync(registro, valores):
    """Pone en el registro las cifras de Salud que no se hayan corregido a mano.

    `valores` trae enteros ya validados con las claves del JSON (pasos,
    kcal_activas). Reemplaza, no suma: el atajo manda el total del día cada vez.
    Devuelve las claves que se respetaron por estar corregidas a mano.
    """
    respetados = []
    for clave, valor in valores.items():
        campo, campo_origen, _ = CAMPOS[clave]
        if getattr(registro, campo_origen) == RegistroDiario.Origen.MANUAL:
            respetados.append(clave)
            continue
        setattr(registro, campo, valor)
        setattr(registro, campo_origen, RegistroDiario.Origen.SALUD)
    return respetados


def cifra_tras_editar(guardada, origen, mostrada, nueva):
    """Valor y origen de una cifra después de guardar el formulario del día.

    `mostrada` es la que tenía la página al abrirse: si el envío trae esa misma,
    no se tocó y se conserva lo guardado ahora (puede haberse sincronizado
    mientras la página seguía abierta). Si se cambia, queda a mano y la
    sincronización ya no la toca; si se borra, vuelve a aceptar la sincronización.
    """
    if nueva == mostrada:
        return guardada, origen
    if nueva is None:
        return None, ""
    return nueva, RegistroDiario.Origen.MANUAL
