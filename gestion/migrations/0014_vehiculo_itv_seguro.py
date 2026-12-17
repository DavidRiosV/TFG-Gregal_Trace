# Fechas de caducidad de la ITV y del seguro de cada vehículo, para avisar antes de que caduquen
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('gestion', '0013_certificaciones_y_subcontratas'),
    ]

    operations = [
        migrations.AddField(
            model_name='vehiculo',
            name='itv_hasta',
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='vehiculo',
            name='seguro_hasta',
            field=models.DateField(blank=True, null=True),
        ),
    ]
