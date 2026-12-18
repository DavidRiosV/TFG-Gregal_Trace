# Almacén: unidades de cada material que hay en el almacén
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('gestion', '0014_vehiculo_itv_seguro'),
    ]

    operations = [
        migrations.AddField(
            model_name='material',
            name='stock',
            field=models.DecimalField(decimal_places=2, default=0, max_digits=10, verbose_name='En almacén'),
        ),
    ]
