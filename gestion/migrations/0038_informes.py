from django.db import migrations, models


class Migration(migrations.Migration):
    # Solo cambia la lista de opciones: no toca los datos

    dependencies = [
        ('gestion', '0037_indices_rendimiento'),
    ]

    operations = [
        migrations.AlterField(
            model_name='albaran',
            name='tipo',
            field=models.CharField(choices=[('ALB', 'Albarán'), ('INF', 'Informe'), ('FOT', 'Foto de la obra')], default='ALB', max_length=3),
        ),
    ]
