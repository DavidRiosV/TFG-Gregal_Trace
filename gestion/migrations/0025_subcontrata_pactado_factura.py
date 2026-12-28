from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('gestion', '0024_subcontrata_obligatoria'),
    ]

    operations = [
        # Los gastos que ya estaban apuntados quedan como factura recibida
        migrations.AddField(
            model_name='gastosubcontrata',
            name='forma',
            field=models.CharField(choices=[('PAC', 'Precio pactado'), ('FAC', 'Factura recibida')], default='FAC',
                                   max_length=3, verbose_name='Qué tienes'),
        ),
        migrations.AddField(
            model_name='gastosubcontrata',
            name='pactado',
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=10, null=True,
                                      verbose_name='Precio pactado (€)'),
        ),
    ]
