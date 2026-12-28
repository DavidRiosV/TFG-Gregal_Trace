from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('gestion', '0026_contacto'),
    ]

    operations = [
        migrations.AlterField(
            model_name='usuario',
            name='rol',
            field=models.PositiveSmallIntegerField(
                choices=[(1, 'Oficial'), (3, 'Peón'), (2, 'Oficina'), (5, 'Ingeniero'), (4, 'Administrador')], default=1),
        ),
    ]
