"""Deshacer un borrado: antes de borrar se guarda en la sesión lo que se va a perder (el objeto, lo que se borra
con él y quién lo tenía apuntado) y el aviso de «eliminado» lleva un botón que lo devuelve todo a su sitio.

Lo que arrastra mucho o borra archivos (trabajos, vehículos, empleados, albaranes) no pasa por aquí: se pregunta antes."""
from datetime import timedelta
from uuid import uuid4

from django.apps import apps
from django.contrib import messages
from django.core import serializers
from django.db import IntegrityError, router, transaction
from django.db.models import F
from django.db.models.deletion import Collector
from django.utils import timezone

from .models import Consumo, Material

SESION = 'borrados'
MINUTOS = 10     # el aviso se cierra mucho antes; es por si se deja la página abierta
CUANTOS = 5      # solo los últimos


class SinUnidades(Exception):
    pass


def lo_que_se_pierde(objeto):
    """Todo lo que borra Django al borrar el objeto, y los campos que dejaría vacíos (SET_NULL) en otras tablas."""
    recogido = Collector(using=router.db_for_write(type(objeto), instance=objeto))
    recogido.collect([objeto])
    objetos = [o for grupo in recogido.data.values() for o in grupo] + [o for consulta in recogido.fast_deletes for o in consulta]
    enlaces = [[campo.model._meta.label, campo.name, [o.pk for o in grupo]]
               for (campo, valor), grupos in recogido.field_updates.items() for grupo in grupos]
    return {'objetos': serializers.serialize('json', objetos), 'enlaces': [e for e in enlaces if e[2]]}


def borrar(request, objeto, mensaje):
    """Borra el objeto y avisa con el botón «Deshacer»."""
    clave = uuid4().hex
    guardado = {'clave': clave, 'pk': objeto.pk, 'hasta': (timezone.now() + timedelta(minutes=MINUTOS)).isoformat(),
                **lo_que_se_pierde(objeto)}
    objeto.delete()
    request.session[SESION] = [*request.session.get(SESION, []), guardado][-CUANTOS:]
    messages.success(request, mensaje, extra_tags=clave)


def recuperar(request, clave):
    """Devuelve lo borrado con esa clave. Cada uno solo puede deshacer lo suyo (va en su sesión), y una sola vez."""
    borrados = request.session.get(SESION, [])
    guardado = next((b for b in borrados if b['clave'] == clave), None)
    request.session[SESION] = [b for b in borrados if b['clave'] != clave]
    if not guardado or guardado['hasta'] < timezone.now().isoformat():
        return 'Ya no se puede deshacer: ha pasado demasiado tiempo.'
    try:
        with transaction.atomic():
            objetos = list(serializers.deserialize('json', guardado['objetos']))
            for o in objetos:
                if isinstance(o.object, Consumo) and o.object.del_almacen:
                    # Al borrarlo, sus unidades volvieron al almacén: salen otra vez, si siguen allí
                    sacado = Material.objects.filter(pk=o.object.material_id, stock__gte=o.object.cantidad).update(
                        stock=F('stock') - o.object.cantidad)
                    if not sacado:
                        raise SinUnidades
                o.save(force_insert=True)
            for modelo, campo, pks in guardado['enlaces']:
                apps.get_model(modelo).objects.filter(pk__in=pks, **{campo: None}).update(**{campo: guardado['pk']})
    except SinUnidades:
        return 'No se puede deshacer: esas unidades ya no están en el almacén.'
    except IntegrityError:
        return 'No se puede deshacer: el trabajo o el material al que pertenecía ya no existe.'
    return ''
