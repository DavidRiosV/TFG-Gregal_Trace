from django.db import migrations, models

TIPOS = [('URG', 'Urgencia'), ('OBR', 'Obra'), ('INT', 'Intervención'), ('MAN', 'Mantenimiento'), ('ING', 'Ingeniería')]


class Migration(migrations.Migration):

    dependencies = [
        ('gestion', '0027_rol_ingeniero'),
    ]

    operations = [
        migrations.AlterField(
            model_name='proyecto',
            name='tipo',
            field=models.CharField(choices=TIPOS, default='OBR', max_length=3),
        ),
        migrations.AlterField(
            model_name='proyecto',
            name='tipo_destino',
            field=models.CharField(blank=True, choices=TIPOS, max_length=3),
        ),
    ]
