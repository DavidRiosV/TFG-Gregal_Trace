from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('gestion', '0025_subcontrata_pactado_factura'),
    ]

    operations = [
        migrations.CreateModel(
            name='Contacto',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('tipo', models.CharField(choices=[('CLI', 'Cliente'), ('PRO', 'Proveedor')], max_length=3)),
                ('nombre', models.CharField(max_length=150, verbose_name='Nombre')),
                ('persona', models.CharField(blank=True, max_length=120, verbose_name='Persona de contacto')),
                ('telefono', models.CharField(blank=True, max_length=30, verbose_name='Teléfono')),
                ('correo', models.EmailField(blank=True, max_length=254, verbose_name='Correo')),
                ('direccion', models.CharField(blank=True, max_length=200, verbose_name='Dirección')),
            ],
            options={'ordering': ['nombre']},
        ),
        migrations.AddConstraint(
            model_name='contacto',
            constraint=models.UniqueConstraint(fields=('tipo', 'nombre'), name='contacto_unico'),
        ),
    ]
