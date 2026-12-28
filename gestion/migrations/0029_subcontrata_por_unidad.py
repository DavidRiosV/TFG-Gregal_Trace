from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('gestion', '0028_ingenieria'),
    ]

    operations = [
        # Precio fijo por unidad. Los gastos que ya estaban se quedan vacíos: son un importe total
        migrations.AddField(
            model_name='gastosubcontrata',
            name='unidades',
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=10, null=True, verbose_name='Unidades'),
        ),
        migrations.AddField(
            model_name='gastosubcontrata',
            name='precio_unidad',
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=10, null=True,
                                      verbose_name='Precio por unidad (€)'),
        ),
    ]
