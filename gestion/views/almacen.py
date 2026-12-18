"""Almacén: cuántas unidades hay de cada material. Cualquier trabajador lo consulta (buscar, filtrar por
familia y ver qué hay y qué no); Oficina además cambia las unidades desde la misma lista."""
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from ..models import buscar_materiales, Material
from .catalogo import url_cambiando
from .comun import datos_menu, filtros_material

# Botones «Todo / Hay / No hay»
BOTONES_HAY = [('', 'Todo'), ('si', 'Hay'), ('no', 'No hay')]


@permission_required('gestion.view_material')
def almacen(request):
    # Las horas (mano de obra) no se guardan en el almacén
    materiales = Material.objects.select_related('categoria', 'tipo').exclude(unidad='H')

    filtros = filtros_material(request)
    if filtros['categoria_actual']:
        materiales = materiales.filter(categoria=filtros['categoria_actual'])
        if filtros['tipo_actual']:
            materiales = materiales.filter(tipo=filtros['tipo_actual'])

    busqueda = request.GET.get('q', '').strip()
    if busqueda:
        materiales = buscar_materiales(materiales, busqueda)

    # Cuántos hay y cuántos faltan con los filtros de arriba, para los botones
    con_stock = materiales.filter(stock__gt=0).count()
    total = materiales.count()
    conteo = {'': total, 'si': con_stock, 'no': total - con_stock}

    hay = request.GET.get('hay', '')
    if hay == 'si':
        materiales = materiales.filter(stock__gt=0)
    elif hay == 'no':
        materiales = materiales.filter(stock__lte=0)
    else:
        hay = ''

    botones_hay = [{'codigo': codigo, 'texto': texto, 'n': conteo[codigo],
                    'url': url_cambiando(request, hay=codigo), 'activa': hay == codigo}
                   for codigo, texto in BOTONES_HAY]

    contexto = {
        'materiales': materiales.order_by('categoria__orden', 'tipo__nombre', 'nombre'),
        'busqueda': busqueda,
        'hay_actual': hay,
        'botones_hay': botones_hay,
        # Para volver a la misma lista (con la búsqueda y los filtros) después de cambiar unidades
        'url_actual': request.get_full_path(),
        'nav_tipos': datos_menu(),
        'seccion': 'almacen',
    }
    contexto.update(filtros)
    return render(request, 'gestion/almacen.html', contexto)


@require_POST
@permission_required('gestion.change_material')
def almacen_cambiar(request, pk):
    """Oficina cambia las unidades que hay de un material (lo que se ha contado en el almacén)."""
    material = get_object_or_404(Material.objects.exclude(unidad='H'), pk=pk)
    volver = request.POST.get('volver', '')
    if not volver.startswith(reverse('almacen')):
        volver = reverse('almacen')
    try:
        stock = Decimal(request.POST.get('stock', '').strip().replace(',', '.'))
    except InvalidOperation:
        stock = None
    if stock is None or not stock.is_finite() or stock < 0 or stock >= Decimal('1e8'):
        messages.error(request, f'Escribe cuántas unidades hay de «{material.nombre}» (0 o más).')
        return redirect(volver)
    material.stock = stock.quantize(Decimal('0.01'))
    material.save(update_fields=['stock'])
    messages.success(request, f'«{material.nombre}»: {material.stock.normalize():f} {material.abreviatura()} en almacén.')
    return redirect(volver)
