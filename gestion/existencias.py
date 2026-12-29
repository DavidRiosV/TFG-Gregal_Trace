"""Unidades del almacén: se descuentan al apuntar material que sale de él y vuelven si se cambia el apunte.
(Al borrar un apunte las devuelve `devolver_al_almacen`, en models.py.)"""
from django.db import transaction
from django.db.models import F

from .models import Consumo, Material


class NoHaySuficiente(Exception):
    """Se quiere sacar del almacén más de lo que queda."""
    def __init__(self, material, quedan):
        self.mensaje = aviso(material, quedan)
        super().__init__(self.mensaje)


def aviso(material, quedan):
    if quedan <= 0:
        return f'No queda «{material.nombre}» en el almacén. Apúntalo sin marcar «Sale del almacén».'
    return f'En el almacén solo quedan {material.cantidad_texto(quedan)}. Baja la cantidad o quita «Sale del almacén».'


@transaction.atomic
def guardar(consumo):
    """Guarda el apunte y ajusta el almacén: devuelve lo que ese apunte había sacado y saca lo de ahora.
    Si no hay suficiente no cambia nada y salta NoHaySuficiente."""
    if consumo.pk:
        # Lo guardado de verdad (bloqueado), no lo que traía la página: así dos cambios a la vez no descuadran
        antes = Consumo.objects.select_for_update().get(pk=consumo.pk)
        if antes.del_almacen:
            Material.objects.filter(pk=antes.material_id).update(stock=F('stock') + antes.cantidad)
    if consumo.del_almacen:
        # La condición va en la misma orden que la resta: nunca se queda en negativo
        sacado = Material.objects.filter(pk=consumo.material_id, stock__gte=consumo.cantidad).update(
            stock=F('stock') - consumo.cantidad)
        if not sacado:
            raise NoHaySuficiente(consumo.material, Material.objects.get(pk=consumo.material_id).stock)
    consumo.save()


def lo_que_queda(material):
    quedan = Material.objects.get(pk=material.pk).stock
    return f'Quedan {material.cantidad_texto(quedan)} en el almacén.' if quedan > 0 else 'Ya no queda en el almacén.'
