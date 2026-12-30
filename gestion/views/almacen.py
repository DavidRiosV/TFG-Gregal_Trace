"""Almacén: cuántas unidades hay de cada material. Cualquier trabajador lo consulta (buscar, filtrar por
familia y ver qué hay y qué no); Oficina además cambia las unidades desde la misma lista."""
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode

from django.contrib.auth.decorators import permission_required
from django.db.models import Count, DecimalField, ExpressionWrapper, F, Q, Sum
from django.shortcuts import get_object_or_404, render
from django.template.defaultfilters import floatformat
from django.urls import reverse
from django.views.decorators.http import require_POST

from ..models import buscar_materiales, Material
from .comun import datos_menu, guardado
from .listas import desplegables, filtrar_lista, filtros_lista, ordenar_lista, paginar, url_cambiando
from .previa import pide_previa, previa
from .proveedores import filtro_proveedor, poner_proveedores

# Lo que valen las unidades de un material
VALOR = ExpressionWrapper(F('precio') * F('stock'), output_field=DecimalField(max_digits=20, decimal_places=4))
# Botones «Todo / Hay / No hay»
BOTONES_HAY = [('', 'Todo'), ('si', 'Hay'), ('no', 'No hay')]


def valor_del_almacen(request, materiales):
    """Lo que vale lo que hay en la lista: la suma de cada tipo, de más a menos, y el total. Suma la base de datos,
    salvo con un proveedor elegido (una lista): entonces cuenta su precio, que ya viene puesto en cada material."""
    if isinstance(materiales, list):
        filas = [(m.tipo_id, m.tipo and m.tipo.nombre, m.tipo and m.tipo.categoria_id, 1, m.valor, not m.precio_lista)
                 for m in materiales if m.stock > 0]
    else:
        filas = (materiales.filter(stock__gt=0).order_by().values_list('tipo', 'tipo__nombre', 'tipo__categoria')
                 .annotate(n=Count('pk'), total=Sum(VALOR), sin=Count('pk', filter=Q(precio=0))))
    tipos, sin_precio = {}, 0
    for pk, nombre, categoria, n, total, sin in filas:
        tipo = tipos.setdefault(pk, {'pk': pk or 0, 'nombre': nombre or 'Sin tipo', 'n': 0, 'total': 0,
                                     'url': pk and url_cambiando(request, categoria=categoria, tipo=pk)})
        tipo['n'] += n
        tipo['total'] += total
        sin_precio += sin
    return {
        'tipos': sorted(tipos.values(), key=lambda tipo: (-tipo['total'], tipo['nombre'])),
        'total': sum(tipo['total'] for tipo in tipos.values()),
        # Los que tienen unidades pero no precio: no suman, así que se avisa
        'sin_precio': sin_precio,
    }


@permission_required('gestion.view_material')
def almacen(request):
    # Las horas (mano de obra) no se guardan en el almacén
    materiales = Material.objects.select_related('categoria', 'tipo').exclude(unidad='H')

    busqueda = request.GET.get('q', '').strip()
    if busqueda:
        materiales = buscar_materiales(materiales, busqueda)
    encontrados = materiales

    filtros = filtros_lista(request)
    materiales = filtrar_lista(materiales, filtros)

    # Los proveedores y sus precios solo los ve Oficina
    es_oficina = request.user.has_perm('gestion.change_material')
    de_proveedores = {}
    if es_oficina:
        encontrados, materiales, precios, de_proveedores = filtro_proveedor(request, encontrados, materiales)
    proveedor = de_proveedores.get('proveedor_actual', '')

    # Cuántos hay y cuántos faltan con los filtros de arriba, para los botones
    con_stock = materiales.filter(stock__gt=0).count()
    total = materiales.count()
    conteo = {'': total, 'si': con_stock, 'no': total - con_stock}

    hay = request.GET.get('hay', '')
    if hay == 'si':
        materiales, encontrados = materiales.filter(stock__gt=0), encontrados.filter(stock__gt=0)
    elif hay == 'no':
        materiales, encontrados = materiales.filter(stock__lte=0), encontrados.filter(stock__lte=0)
    else:
        hay = ''

    botones_hay = [{'codigo': codigo, 'texto': texto, 'n': conteo[codigo],
                    'url': url_cambiando(request, hay=codigo), 'activa': hay == codigo}
                   for codigo, texto in BOTONES_HAY]

    # Los precios solo los ve Oficina, así que un trabajador tampoco puede ordenar por ellos
    materiales, orden = ordenar_lista(request, materiales, con_precio=es_oficina, con_total=es_oficina)
    if pide_previa(request):
        # Al elegir uno, la lista se queda con él: ahí se ven y se cambian sus unidades
        return previa(materiales, lambda m: (
            m.nombre, [m.categoria.nombre, f"{floatformat(m.stock, '-2g')} {m.abreviatura} en almacén" if m.stock > 0 else 'No hay'],
            reverse('almacen') + '?' + urlencode({'q': m.nombre})))
    if proveedor:
        # Con su precio puesto cambian el orden y el valor: hace falta la lista entera
        materiales = poner_proveedores(materiales, precios, proveedor, orden['orden_actual'])

    contexto = {
        'busqueda': busqueda,
        'hay_actual': hay,
        'botones_hay': botones_hay,
        'con_filtros': bool(busqueda or hay or proveedor or filtros['categoria_actual']),
        'url_sin_filtros': url_cambiando(request, categoria='', tipo='', q='', hay='', proveedor=''),
        # Para volver a la misma lista (con la búsqueda y los filtros) después de cambiar unidades
        'url_actual': request.get_full_path(),
        'nav_tipos': datos_menu(),
        'seccion': 'almacen',
    }
    if es_oficina:
        contexto['valor'] = valor_del_almacen(request, materiales)
    paginas = paginar(request, materiales)
    if es_oficina and not proveedor:
        # Sin proveedor elegido basta con los de los 50 materiales de la página
        paginas['materiales'] = poner_proveedores(paginas['materiales'], precios, '', orden['orden_actual'])
    contexto.update(paginas | filtros | orden | de_proveedores | desplegables(encontrados, filtros))
    return render(request, 'gestion/almacen.html', contexto)


@require_POST
@permission_required('gestion.change_material')
def almacen_cambiar(request, pk):
    """Oficina cambia las unidades que hay de un material (lo que se ha contado en el almacén)."""
    material = get_object_or_404(Material.objects.exclude(unidad='H'), pk=pk)
    try:
        stock = Decimal(request.POST.get('stock', '').strip().replace(',', '.'))
    except InvalidOperation:
        stock = None
    if stock is None or not stock.is_finite() or stock < 0 or stock >= Decimal('1e8'):
        return guardado(request, 'almacen', f'Escribe cuántas unidades hay de «{material.nombre}» (0 o más).', ok=False)
    material.stock = stock.quantize(Decimal('0.01'))
    material.save(update_fields=['stock'])
    return guardado(request, 'almacen', f'«{material.nombre}»: {material.stock.normalize():f} {material.abreviatura()} en almacén.',
                    valor=floatformat(material.stock, '-2u'), hay=material.hay_en_almacen(),
                    texto=f"{floatformat(material.stock, '-2g')} {material.abreviatura()}" if material.hay_en_almacen() else 'No hay')
