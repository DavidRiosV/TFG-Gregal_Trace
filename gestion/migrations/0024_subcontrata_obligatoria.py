import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('gestion', '0023_pasar_subcontratas'),
    ]

    operations = [
        migrations.AlterField(
            model_name='gastosubcontrata',
            name='empresa',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='gastos',
                                    to='gestion.subcontrata', verbose_name='Empresa'),
        ),
        # Con valor por defecto solo para poder deshacer la migración
        migrations.AlterField(
            model_name='gastosubcontrata',
            name='empresa_texto',
            field=models.CharField(default='', max_length=120, verbose_name='Empresa'),
        ),
        migrations.RemoveField(model_name='gastosubcontrata', name='empresa_texto'),
    ]
