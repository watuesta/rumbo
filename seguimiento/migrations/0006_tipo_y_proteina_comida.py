import django.core.validators
from django.db import migrations, models
from django.utils import timezone

DESAYUNO, ALMUERZO, CENA = 1, 3, 5
# Copia de calculos.HORAS_POR_TIPO: la migración no debe cambiar si esa tabla cambia.
HORAS_POR_TIPO = [(18, CENA), (15, 4), (12, ALMUERZO), (10, 2), (0, DESAYUNO)]
# Si la comida se anotó otro día, la hora no dice cuándo se comió: se usa el
# orden en que se crearon ese día (se anotaban unas tres comidas al día).
TIPOS_POR_ORDEN = [DESAYUNO, ALMUERZO]


def tipo_de(comida, posicion):
    creada = timezone.localtime(comida.creada)
    if creada.date() == comida.fecha:
        return next(tipo for desde, tipo in HORAS_POR_TIPO if creada.hour >= desde)
    return TIPOS_POR_ORDEN[posicion] if posicion < len(TIPOS_POR_ORDEN) else CENA


def asignar_tipos(apps, schema_editor):
    Comida = apps.get_model("seguimiento", "Comida")
    cambiadas = []
    dia, posicion = None, 0
    for comida in Comida.objects.order_by("usuario_id", "fecha", "creada", "pk"):
        if (comida.usuario_id, comida.fecha) != dia:
            dia, posicion = (comida.usuario_id, comida.fecha), 0
        tipo = tipo_de(comida, posicion)
        posicion += 1
        if comida.tipo != tipo:
            comida.tipo = tipo
            cambiadas.append(comida)
    Comida.objects.bulk_update(cambiadas, ["tipo"], batch_size=500)


class Migration(migrations.Migration):

    dependencies = [
        ('seguimiento', '0005_medidas_cuerpo'),
    ]

    operations = [
        migrations.AlterModelOptions(
            name='comida',
            options={'ordering': ['fecha', 'tipo', 'creada'], 'verbose_name': 'comida', 'verbose_name_plural': 'comidas'},
        ),
        migrations.AddField(
            model_name='comida',
            name='proteina',
            field=models.DecimalField(blank=True, decimal_places=1, max_digits=4, null=True, validators=[django.core.validators.MinValueValidator(0), django.core.validators.MaxValueValidator(500)], verbose_name='proteína (g)'),
        ),
        migrations.AddField(
            model_name='comida',
            name='tipo',
            field=models.PositiveSmallIntegerField(choices=[(1, 'Desayuno'), (2, 'Media mañana'), (3, 'Almuerzo'), (4, 'Media tarde'), (5, 'Cena')], default=1),
            preserve_default=False,
        ),
        migrations.RunPython(asignar_tipos, migrations.RunPython.noop),
    ]
