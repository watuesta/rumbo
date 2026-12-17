from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


def peso_field(**kwargs):
    return models.DecimalField(
        max_digits=4,
        decimal_places=1,
        validators=[MinValueValidator(20), MaxValueValidator(400)],
        **kwargs,
    )


def medida_field(verbose_name, minimo=30):
    return models.DecimalField(
        verbose_name,
        max_digits=4,
        decimal_places=1,
        null=True,
        blank=True,
        validators=[MinValueValidator(minimo), MaxValueValidator(300)],
    )


class Perfil(models.Model):
    SEXOS = [("F", "Mujer"), ("M", "Hombre")]

    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="perfil")
    peso_inicial = peso_field(verbose_name="peso inicial (kg)")
    fecha_inicio = models.DateField("fecha de inicio")
    peso_meta = peso_field(verbose_name="peso meta (kg)")
    meta_pasos = models.PositiveIntegerField(
        "meta diaria de pasos", default=8000, validators=[MinValueValidator(1), MaxValueValidator(100_000)]
    )
    # Opcionales en la base porque hay perfiles creados antes; el formulario los exige.
    sexo = models.CharField(max_length=1, choices=SEXOS, blank=True)
    fecha_nacimiento = models.DateField("fecha de nacimiento", null=True, blank=True)
    altura_cm = models.PositiveSmallIntegerField(
        "altura (cm)", null=True, blank=True, validators=[MinValueValidator(100), MaxValueValidator(250)]
    )
    # Sincronización con Apple Salud: solo se guarda el SHA-256 del token.
    token_salud_hash = models.CharField(max_length=64, blank=True, editable=False)
    token_salud_creado = models.DateTimeField("token de Salud creado", null=True, blank=True, editable=False)
    ultima_sincronizacion = models.DateTimeField("última sincronización", null=True, blank=True, editable=False)

    class Meta:
        verbose_name = "perfil"
        verbose_name_plural = "perfiles"
        constraints = [
            models.UniqueConstraint(
                fields=["token_salud_hash"], condition=~models.Q(token_salud_hash=""), name="token_salud_unico"
            ),
        ]

    def __str__(self):
        return f"Perfil de {self.usuario}"


class RegistroDiario(models.Model):
    class Origen(models.TextChoices):
        MANUAL = "manual", "A mano"
        SALUD = "salud", "Apple Salud"

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="registros")
    fecha = models.DateField()
    peso = peso_field(verbose_name="peso (kg)", null=True, blank=True)
    pasos = models.PositiveIntegerField(null=True, blank=True, validators=[MaxValueValidator(200_000)])
    calorias_activas = models.PositiveIntegerField(
        "calorías activas", null=True, blank=True, validators=[MaxValueValidator(5_000)]
    )
    # De dónde salió cada cifra: lo corregido a mano no lo pisa la sincronización.
    origen_pasos = models.CharField(max_length=6, choices=Origen.choices, blank=True)
    origen_activas = models.CharField(max_length=6, choices=Origen.choices, blank=True)
    cintura = medida_field("cintura (cm)")
    cadera = medida_field("cadera (cm)")
    # Cada medida con un mínimo realista, para atajar errores como 10,5 por 105.
    pecho = medida_field("pecho (cm)", minimo=40)
    cuello = medida_field("cuello (cm)", minimo=20)
    brazo = medida_field("brazo (cm)", minimo=10)
    antebrazo = medida_field("antebrazo (cm)", minimo=10)
    muslo = medida_field("muslo (cm)", minimo=25)
    pantorrilla = medida_field("pantorrilla (cm)", minimo=15)

    class Meta:
        verbose_name = "registro diario"
        verbose_name_plural = "registros diarios"
        ordering = ["-fecha"]
        constraints = [
            models.UniqueConstraint(fields=["usuario", "fecha"], name="un_registro_por_dia"),
        ]

    def __str__(self):
        return f"{self.usuario} · {self.fecha}"


class Comida(models.Model):
    class Tipo(models.IntegerChoices):
        # Números en el orden del día: ordenar por tipo es ordenar por hora.
        DESAYUNO = 1, "Desayuno"
        MEDIA_MANANA = 2, "Media mañana"
        ALMUERZO = 3, "Almuerzo"
        MEDIA_TARDE = 4, "Media tarde"
        CENA = 5, "Cena"

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="comidas")
    fecha = models.DateField()
    tipo = models.PositiveSmallIntegerField(choices=Tipo.choices)
    calorias = models.PositiveIntegerField(validators=[MinValueValidator(1), MaxValueValidator(10_000)])
    # Opcional: las comidas anteriores no la tienen y no siempre se conoce.
    proteina = models.DecimalField(
        "proteína (g)",
        max_digits=4,
        decimal_places=1,
        null=True,
        blank=True,
        validators=[MinValueValidator(0), MaxValueValidator(500)],
    )
    descripcion = models.CharField("descripción", max_length=250, blank=True)
    creada = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "comida"
        verbose_name_plural = "comidas"
        ordering = ["fecha", "tipo", "creada"]
        indexes = [models.Index(fields=["usuario", "fecha"])]

    def __str__(self):
        return f"{self.calorias} kcal · {self.fecha}"
