import unicodedata

from django.db import migrations


def clave(nombre):
    # «Pladur  Manacor» y «pladur manacor» son la misma empresa
    sin_tildes = ''.join(c for c in unicodedata.normalize('NFD', nombre) if unicodedata.category(c) != 'Mn')
    return ' '.join(sin_tildes.lower().split())


def pasar_a_la_lista(apps, schema_editor):
    """Cada empresa escrita en un gasto pasa a la lista de subcontratas, una sola vez."""
    Subcontrata = apps.get_model('gestion', 'Subcontrata')
    GastoSubcontrata = apps.get_model('gestion', 'GastoSubcontrata')
    empresas = {clave(s.nombre): s for s in Subcontrata.objects.all()}
    for gasto in GastoSubcontrata.objects.order_by('pk'):
        nombre = ' '.join(gasto.empresa_texto.split()) or 'Sin nombre'
        if clave(nombre) not in empresas:
            empresas[clave(nombre)] = Subcontrata.objects.create(nombre=nombre)
        gasto.empresa = empresas[clave(nombre)]
        gasto.save(update_fields=['empresa'])


def deshacer(apps, schema_editor):
    # Vuelve a escribir el nombre en cada gasto
    for gasto in apps.get_model('gestion', 'GastoSubcontrata').objects.select_related('empresa'):
        gasto.empresa_texto = gasto.empresa.nombre
        gasto.save(update_fields=['empresa_texto'])


class Migration(migrations.Migration):

    dependencies = [
        ('gestion', '0022_subcontrata'),
    ]

    operations = [
        migrations.RunPython(pasar_a_la_lista, deshacer),
    ]
