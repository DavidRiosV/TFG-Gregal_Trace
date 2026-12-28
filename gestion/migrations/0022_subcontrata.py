import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('gestion', '0021_uso_claude'),
    ]

    operations = [
        migrations.CreateModel(
            name='Subcontrata',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('nombre', models.CharField(max_length=120, unique=True, verbose_name='Nombre')),
                ('oficio', models.CharField(blank=True, max_length=120, verbose_name='A qué se dedica')),
                ('telefono', models.CharField(blank=True, max_length=30, verbose_name='Teléfono')),
                ('correo', models.EmailField(blank=True, max_length=254, verbose_name='Correo')),
            ],
            options={'verbose_name': 'subcontrata', 'verbose_name_plural': 'subcontratas', 'ordering': ['nombre']},
        ),
        # El nombre escrito a mano se guarda aparte hasta pasarlo a la lista (0023)
        migrations.RenameField(model_name='gastosubcontrata', old_name='empresa', new_name='empresa_texto'),
        migrations.AddField(
            model_name='gastosubcontrata',
            name='empresa',
            field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name='gastos',
                                    to='gestion.subcontrata', verbose_name='Empresa'),
        ),
    ]
