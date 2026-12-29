from django.db import migrations

from gestion.numeros import con_numero, separar_numero


def separar_numeros(apps, schema_editor):
    """Los trabajos con el número solo escrito en el nombre pasan a tenerlo en su campo, y los que lo tienen
    en su campo lo llevan también delante del nombre. Si dos tienen el mismo número, el segundo no se toca."""
    Proyecto = apps.get_model('gestion', 'Proyecto')
    usados = set(Proyecto.objects.exclude(numero='').values_list('numero', flat=True))
    for proyecto in Proyecto.objects.order_by('pk'):
        numero = proyecto.numero
        if not numero:
            numero = separar_numero(proyecto.nombre)[0]
            if not numero or numero in usados:
                continue
            usados.add(numero)
        nombre = con_numero(numero, proyecto.nombre)[:150]
        if (numero, nombre) != (proyecto.numero, proyecto.nombre):
            Proyecto.objects.filter(pk=proyecto.pk).update(numero=numero, nombre=nombre)


class Migration(migrations.Migration):

    dependencies = [
        ('gestion', '0035_material_del_almacen'),
    ]

    operations = [
        migrations.RunPython(separar_numeros, migrations.RunPython.noop),
    ]
