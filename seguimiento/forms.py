from decimal import Decimal

from django import forms
from django.contrib.auth.models import User
from django.utils import timezone

from . import calculos
from .models import Comida, Perfil, RegistroDiario


class DecimalFlexible(forms.DecimalField):
    """Acepta coma o punto como separador decimal, según el teclado del iPhone."""

    def to_python(self, value):
        if isinstance(value, str):
            value = value.strip().replace(",", ".")
        return super().to_python(value)


class DecimalInput(forms.TextInput):
    """Muestra 88.0 como 88 y 88.5 como 88,5, igual que se escribe en el iPhone."""

    def format_value(self, value):
        if isinstance(value, Decimal):
            return f"{value.normalize():f}".replace(".", ",")
        return super().format_value(value)


def decimal_widget(placeholder=""):
    return DecimalInput(attrs={"inputmode": "decimal", "autocomplete": "off", "placeholder": placeholder})


def entero_widget(placeholder=""):
    return forms.NumberInput(
        attrs={"inputmode": "numeric", "pattern": "[0-9]*", "autocomplete": "off", "placeholder": placeholder}
    )


class UsuarioForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ["first_name", "email"]
        labels = {"first_name": "Nombre", "email": "Email"}
        widgets = {
            "first_name": forms.TextInput(attrs={"autocomplete": "given-name"}),
            "email": forms.EmailInput(attrs={"autocomplete": "email", "placeholder": "Opcional"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["first_name"].required = True


class PerfilForm(forms.ModelForm):
    EDAD_MINIMA, EDAD_MAXIMA = 14, 100

    class Meta:
        model = Perfil
        fields = [
            "sexo", "fecha_nacimiento", "altura_cm",
            "peso_inicial", "fecha_inicio", "peso_meta", "meta_pasos",
        ]
        field_classes = {"peso_inicial": DecimalFlexible, "peso_meta": DecimalFlexible}
        labels = {"fecha_nacimiento": "Fecha de nacimiento", "altura_cm": "Altura (cm)"}
        widgets = {
            "fecha_nacimiento": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "altura_cm": entero_widget(),
            "peso_inicial": decimal_widget(),
            "peso_meta": decimal_widget(),
            "fecha_inicio": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "meta_pasos": entero_widget(),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for nombre in ("sexo", "fecha_nacimiento", "altura_cm"):
            self.fields[nombre].required = True
        self.fields["sexo"].choices = [("", "Elige"), *Perfil.SEXOS]

    def clean_fecha_nacimiento(self):
        nacimiento = self.cleaned_data["fecha_nacimiento"]
        anos = calculos.edad(nacimiento, timezone.localdate())
        if not self.EDAD_MINIMA <= anos <= self.EDAD_MAXIMA:
            raise forms.ValidationError("Revisa la fecha de nacimiento.")
        return nacimiento

    def clean(self):
        datos = super().clean()
        inicial, meta = datos.get("peso_inicial"), datos.get("peso_meta")
        if inicial is not None and meta is not None and meta >= inicial:
            self.add_error("peso_meta", "La meta debe ser menor que el peso inicial.")
        return datos


# Medidas del cuerpo en el orden en que se ven junto a la figura: el bíceps va
# a la derecha, al lado del brazo flexionado.
MEDIDAS_IZQUIERDA = ["cuello", "pecho", "antebrazo", "muslo"]
MEDIDAS_DERECHA = ["brazo", "cintura", "cadera", "pantorrilla"]
MEDIDAS = MEDIDAS_IZQUIERDA + MEDIDAS_DERECHA


class RegistroDiarioForm(forms.ModelForm):
    class Meta:
        model = RegistroDiario
        fields = ["peso", "pasos", "calorias_activas", *MEDIDAS]
        field_classes = {"peso": DecimalFlexible, **{m: DecimalFlexible for m in MEDIDAS}}
        labels = {
            "peso": "Peso", "pasos": "Pasos", "calorias_activas": "Calorías activas",
            # El campo se llama brazo, pero lo que se mide es el bíceps.
            **{m: m.capitalize() for m in MEDIDAS}, "brazo": "Bíceps",
        }
        widgets = {
            "peso": decimal_widget(),
            "pasos": entero_widget(),
            "calorias_activas": entero_widget(),
            **{m: decimal_widget("--") for m in MEDIDAS},
        }
        # Mensajes cortos: caben bajo los campos angostos de las medidas.
        error_messages = {
            m: {
                "min_value": "Mínimo %(limit_value)s cm.",
                "max_value": "Máximo %(limit_value)s cm.",
                "max_digits": "Máximo 300 cm.",
                "max_whole_digits": "Máximo 300 cm.",
                "max_decimal_places": "Usa un solo decimal.",
            }
            for m in MEDIDAS
        }

    @property
    def medidas_izquierda(self):
        return [self[m] for m in MEDIDAS_IZQUIERDA]

    @property
    def medidas_derecha(self):
        return [self[m] for m in MEDIDAS_DERECHA]

    medidas_total = len(MEDIDAS)

    @property
    def medidas_anotadas(self):
        """Medidas con valor; tras un POST con errores no cuenta las inválidas."""
        return sum(1 for m in MEDIDAS if self[m].value() not in (None, "") and not self[m].errors)

    @property
    def medidas_con_error(self):
        return [self[m] for m in MEDIDAS if self[m].errors]

    @property
    def medidas_abiertas(self):
        """El desplegable de medidas y peso se abre si ya tiene datos o algún error."""
        hay_peso = self["peso"].value() not in (None, "")
        return bool(hay_peso or self["peso"].errors or self.medidas_anotadas or self.medidas_con_error)

    @classmethod
    def vacio(cls, datos):
        return all(datos.get(c) is None for c in cls.Meta.fields)

    def clean(self):
        datos = super().clean()
        # Un día que ya tiene datos sí se puede enviar vacío: es borrarlos (y que
        # Apple Salud vuelva a llenar pasos y activas).
        if not self.errors and self.instance.pk is None and self.vacio(datos):
            raise forms.ValidationError("Escribe al menos un dato para guardar el día.")
        return datos


class ComidaForm(forms.ModelForm):
    class Meta:
        model = Comida
        fields = ["tipo", "calorias", "proteina", "descripcion"]
        field_classes = {"proteina": DecimalFlexible}
        labels = {"tipo": "Comida del día", "calorias": "Calorías", "proteina": "Proteína (g)",
                  "descripcion": "Qué comiste"}
        widgets = {
            "calorias": entero_widget(),
            "proteina": decimal_widget("Opcional"),
            "descripcion": forms.Textarea(attrs={"rows": 2, "placeholder": "Opcional", "autocomplete": "off"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["tipo"].choices = [("", "Elige"), *Comida.Tipo.choices]


class ReporteForm(forms.Form):
    """Qué reporte descargar, de qué fechas y en qué formato. Se envía por GET."""

    CONTENIDOS = [
        ("comidas", "Comidas"),
        ("dias", "Por día"),
        ("semanas", "Por semana"),
        ("meses", "Por mes"),
        ("tipos", "Por tipo de comida"),
        ("todo", "Todo"),
    ]
    FORMATOS = [("xlsx", "Excel"), ("csv", "CSV")]

    contenido = forms.ChoiceField(label="Qué descargar", choices=CONTENIDOS, widget=forms.RadioSelect)
    desde = forms.DateField(label="Desde", widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))
    hasta = forms.DateField(label="Hasta", widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))
    formato = forms.ChoiceField(label="Formato", choices=FORMATOS, widget=forms.RadioSelect)

    def clean(self):
        datos = super().clean()
        desde, hasta = datos.get("desde"), datos.get("hasta")
        hoy = timezone.localdate()
        if desde and hasta:
            if desde > hasta:
                raise forms.ValidationError("La fecha inicial debe ser anterior a la final.")
            if desde < calculos.PRIMERA_FECHA or hasta > hoy:
                raise forms.ValidationError("Elige fechas entre el año 2000 y hoy.")
        if datos.get("contenido") == "todo" and datos.get("formato") == "csv":
            raise forms.ValidationError("El reporte completo trae varias tablas: descárgalo en Excel.")
        return datos
