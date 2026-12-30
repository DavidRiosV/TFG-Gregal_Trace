"""Proveedores de cada material y su precio: el filtro de Almacén y los cambios desde la misma lista (Oficina)."""
from datetime import date
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_POST

from ..models import clave_nombre, Material, PrecioProveedor
from .comun import proveedores_existentes

__all__ = ['material_proveedores']


def precios_por_material():
    """{pk del material: [{'proveedor', 'clave', 'precio', 'fecha', 'propio'}]}, del más barato al más caro.
    El proveedor habitual del material cuenta con el precio del material si no tiene el suyo apuntado."""
    precios = {}
    for fila in PrecioProveedor.objects.values('material_id', 'proveedor', 'precio', 'fecha'):
        precios.setdefault(fila.pop('material_id'), []).append(
            fila | {'clave': clave_nombre(fila['proveedor']), 'propio': True})
    for pk, proveedor, precio in Material.objects.exclude(proveedor='').values_list('pk', 'proveedor', 'precio'):
        suyos = precios.setdefault(pk, [])
        clave = clave_nombre(proveedor)
        if all(p['clave'] != clave for p in suyos):
            suyos.append({'proveedor': proveedor, 'clave': clave, 'precio': precio or None, 'fecha': None, 'propio': False})
    for suyos in precios.values():
        suyos.sort(key=lambda p: (p['precio'] is None, p['precio'] or 0))
    return precios


def filtro_proveedor(request, encontrados, materiales):
    """Aplica ?proveedor=... y devuelve los materiales y lo que necesitan el desplegable y la tabla."""
    precios = precios_por_material()
    # Cuántos de los encontrados (con la búsqueda y los demás filtros) tiene cada proveedor
    opciones = {}
    visibles = set(materiales.values_list('pk', flat=True))
    for pk, suyos in precios.items():
        for p in suyos:
            opcion = opciones.setdefault(p['clave'], {'nombre': p['proveedor'], 'n': 0})
            opcion['n'] += pk in visibles
    clave = clave_nombre(request.GET.get('proveedor', ''))
    actual = opciones[clave]['nombre'] if clave in opciones else ''
    if actual:
        suyos = [pk for pk, lista in precios.items() if any(p['clave'] == clave for p in lista)]
        materiales, encontrados = materiales.filter(pk__in=suyos), encontrados.filter(pk__in=suyos)
    return encontrados, materiales, precios, {
        'proveedor_actual': actual,
        'opciones_proveedor': [opciones[c] for c in sorted(opciones) if opciones[c]['n'] or c == clave],
        'proveedores': proveedores_existentes(),
    }


def poner_proveedores(materiales, precios, actual, orden):
    """Los proveedores de cada material de la lista y, con uno elegido, su precio (y el orden por ese precio)."""
    materiales = list(materiales)
    clave = clave_nombre(actual)
    for material in materiales:
        material.proveedores = precios.get(material.pk, [])
        material.precio_lista = material.precio
        for p in material.proveedores:
            p['elegido'] = bool(actual) and p['clave'] == clave
            if p['elegido']:
                material.precio_lista = p['precio']
        # Lo que valen las unidades que hay, como en el Excel del almacén: precio x unidades
        material.valor = (material.precio_lista or 0) * material.stock
    if actual and orden in ('precio', '-precio'):
        con_precio = [m for m in materiales if m.precio_lista]
        con_precio.sort(key=lambda m: m.precio_lista, reverse=orden == '-precio')
        materiales = con_precio + [m for m in materiales if not m.precio_lista]
    if actual and orden in ('total', '-total'):
        materiales.sort(key=lambda m: m.valor, reverse=orden == '-total')
    return materiales


def _leer(proveedor, precio, nombres):
    """(nombre, precio) de una fila del formulario; precio None es quitarlo. ValueError si está mal."""
    nombre = ' '.join(proveedor.split())
    precio = precio.strip().replace(',', '.')
    if not nombre or len(nombre) > 100:
        raise ValueError
    nombre = nombres.get(clave_nombre(nombre), nombre)
    if not precio:
        return nombre, None
    try:
        valor = Decimal(precio)
    except InvalidOperation:
        raise ValueError
    if not valor.is_finite() or valor < Decimal('0.01') or valor >= Decimal('1e8'):
        raise ValueError
    return nombre, valor.quantize(Decimal('0.01'))


@require_POST
@permission_required('gestion.change_material')
def material_proveedores(request, pk):
    """Guarda de una vez los precios de los proveedores de un material. Con el precio vacío, se quita ese proveedor."""
    material = get_object_or_404(Material.objects.exclude(unidad='H'), pk=pk)
    volver = request.POST.get('volver', '')
    if not volver.startswith(reverse('almacen')):
        volver = reverse('almacen')
    nombres = {clave_nombre(n): n for n in proveedores_existentes()}
    filas = [f for f in zip(request.POST.getlist('proveedor'), request.POST.getlist('precio')) if ''.join(f).strip()]
    try:
        filas = [_leer(proveedor, precio, nombres) for proveedor, precio in filas]
    except ValueError:
        messages.error(request, f'No se ha guardado nada de «{material.nombre}»: cada proveedor lleva su nombre y un precio de al menos 0,01 €.')
        return redirect(volver)
    with transaction.atomic():
        antes = {p.proveedor: p for p in material.precios_proveedor.all()}
        for nombre, precio in filas:
            anterior = antes.get(nombre)
            if precio is None:
                if anterior:
                    anterior.delete()
            elif not anterior or anterior.precio != precio:
                PrecioProveedor.objects.update_or_create(material=material, proveedor=nombre,
                                                         defaults={'precio': precio, 'fecha': date.today()})
    messages.success(request, f'Proveedores de «{material.nombre}» guardados.')
    return redirect(volver)
