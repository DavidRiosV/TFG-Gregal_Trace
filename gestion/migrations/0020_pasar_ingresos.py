from datetime import date

from django.db import migrations


def pasar_a_la_lista(apps, schema_editor):
    """El ingreso único de cada trabajo pasa a la lista de ingresos. Fecha: el día en que terminó;
    si no ha terminado, el de su último apunte o el de inicio."""
    Proyecto = apps.get_model('gestion', 'Proyecto')
    Ingreso = apps.get_model('gestion', 'Ingreso')
    Consumo = apps.get_model('gestion', 'Consumo')
    hoy = date.today()
    for proyecto in Proyecto.objects.filter(ingreso__isnull=False):
        ultimo = Consumo.objects.filter(proyecto=proyecto).order_by('-fecha').values_list('fecha', flat=True).first()
        fechas = [f for f in (proyecto.fecha_fin, ultimo, proyecto.fecha_inicio) if f and f <= hoy]
        Ingreso.objects.create(proyecto=proyecto, importe=proyecto.ingreso, fecha=fechas[0] if fechas else hoy)


def deshacer(apps, schema_editor):
    # El campo ingreso del trabajo no se borró: basta con vaciar la lista
    apps.get_model('gestion', 'Ingreso').objects.all().delete()


class Migration(migrations.Migration):

    dependencies = [
        ('gestion', '0019_ingreso'),
    ]

    operations = [
        migrations.RunPython(pasar_a_la_lista, deshacer),
    ]
