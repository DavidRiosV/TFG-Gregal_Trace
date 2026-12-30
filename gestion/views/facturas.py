"""Facturas a clientes (Oficina): emitidas (en amarillo) y pagadas (en verde).
No tienen tabla propia: el número, el IVA, el vencimiento y la fecha de pago van en la certificación (anticipo,
cuota) o el ingreso del trabajo, y así el importe cuenta una sola vez en el balance."""
from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from ..forms import FacturaForm
from ..models import Certificacion, Ingreso, sin_tildes
from .comun import datos_menu
from .previa import euros, pide_previa, previa

__all__ = ['facturas', 'factura_crear', 'factura_editar', 'factura_pagada', 'factura_quitar']

COBROS = {'certificacion': Certificacion, 'ingreso': Ingreso}
SIN_FACTURA = 'sin'
# Lo que usa la lista de cada cobro: no se leen las descripciones ni el resto del trabajo
CAMPOS_LISTA = ['factura', 'fecha', 'concepto', 'importe', 'iva', 'vence', 'pagada_el', 'proyecto__nombre', 'proyecto__cliente']
POR_PAGINA = 50


def cobro_o_404(modelo, pk):
    if modelo not in COBROS:
        raise Http404
    return get_object_or_404(COBROS[modelo].objects.select_related('proyecto'), pk=pk)


def volver_de_factura(request, dato):
    """A dónde se vuelve: a la ficha del trabajo si se llegó desde ella (?ficha=1), a Tesorería si se
    pulsó allí (campo oculto «volver») o, si no, al listado."""
    desde = request.POST.get('volver', '')
    if desde.startswith(reverse('tesoreria')):
        return desde, 'Tesorería'
    if request.GET.get('ficha') == '1':
        return reverse('detalle_proyecto', args=[dato.proyecto_id]) + '#economia', dato.proyecto.nombre
    return reverse('facturas'), 'Facturas'


@permission_required('gestion.change_material')
def facturas(request):
    cobros = [dato for clase in COBROS.values() for dato in clase.objects.select_related('proyecto').only(*CAMPOS_LISTA)]
    busqueda = request.GET.get('q', '').strip()
    palabras = sin_tildes(busqueda).split()
    cobros = [c for c in cobros if all(
        p in sin_tildes(f'{c.factura} {c.proyecto.nombre} {c.proyecto.cliente} {c.concepto}') for p in palabras)]
    # Las más recientes primero; el mismo día, por número
    cobros.sort(key=lambda c: (c.fecha, c.factura), reverse=True)
    con_factura = [c for c in cobros if c.factura]
    con_certificaciones = set(Certificacion.objects.values_list('proyecto_id', flat=True))
    grupos = {
        '': con_factura,
        'emitida': [c for c in con_factura if c.estado_factura() == 'emitida'],
        'pagada': [c for c in con_factura if c.estado_factura() == 'pagada'],
        # Los ingresos de un trabajo con certificaciones no suman en su balance: no hay que facturarlos
        SIN_FACTURA: [c for c in cobros if not c.factura
                      and not (isinstance(c, Ingreso) and c.proyecto_id in con_certificaciones)],
    }
    estado = request.GET.get('estado', '')
    if estado not in grupos:
        estado = ''

    if pide_previa(request):
        return previa(grupos[estado], lambda c: (
            f'{c.factura or "Sin factura"} · {c.proyecto.nombre}',
            [c.proyecto.cliente, c.concepto, euros(c.total_con_iva() if c.factura else c.importe)],
            reverse('factura_editar', args=[c.tipo_cobro(), c.pk])))

    parametros = request.GET.copy()
    parametros.pop('pagina', None)
    base_paginas = f'?{parametros.urlencode()}&pagina=' if parametros else '?pagina='
    botones = []
    for clave, texto in (('', 'Todas'), ('emitida', 'Emitidas'), ('pagada', 'Pagadas'), (SIN_FACTURA, 'Sin facturar')):
        parametros.pop('estado', None)
        if clave:
            parametros['estado'] = clave
        botones.append({'texto': texto, 'activo': clave == estado, 'n': len(grupos[clave]), 'url': '?' + parametros.urlencode()})

    pagina = Paginator(grupos[estado], POR_PAGINA).get_page(request.GET.get('pagina'))
    return render(request, 'gestion/facturas.html', {
        'facturas': pagina.object_list,
        'pagina': pagina,
        'base_paginas': base_paginas,
        'botones': botones,
        'estado_actual': estado,
        'busqueda': busqueda,
        'por_cobrar': sum(c.total_con_iva() for c in grupos['emitida']),
        'cobrado': sum(c.total_con_iva() for c in grupos['pagada']),
        'nav_tipos': datos_menu(),
        'seccion': 'facturas',
    })


@permission_required('gestion.change_material')
def factura_crear(request):
    """Factura nueva: apunta también el cobro en el trabajo, como certificación (anticipo, cuota) o como ingreso."""
    formulario = FacturaForm(request.POST or None)
    if request.method == 'POST' and formulario.is_valid():
        proyecto = formulario.proyecto
        datos = {campo: formulario.cleaned_data[campo] for campo in FacturaForm.Meta.fields}
        # Con certificaciones, los ingresos no cuentan: si el trabajo solo lleva ingresos, se apunta otro ingreso
        if proyecto.ingresos.exists() and not proyecto.certificaciones.exists():
            dato = Ingreso.objects.create(proyecto=proyecto, creado_por=request.user, **datos)
        else:
            dato = Certificacion.objects.create(proyecto=proyecto, creada_por=request.user, **datos)
        messages.success(request, f'Factura {dato.factura} guardada en «{proyecto.nombre}».')
        return redirect('facturas')
    return render(request, 'gestion/factura_form.html', {
        'formulario': formulario,
        'titulo': 'Nueva factura',
        'url_volver': reverse('facturas'),
        'texto_volver': 'Facturas',
        'nav_tipos': datos_menu(),
        'seccion': 'facturas',
    })


@permission_required('gestion.change_material')
def factura_editar(request, modelo, pk):
    """Cambia una factura, o se la pone a una certificación o ingreso que no la tenía."""
    dato = cobro_o_404(modelo, pk)
    tenia_factura = bool(dato.factura)
    url_volver, texto_volver = volver_de_factura(request, dato)
    formulario = FacturaForm(request.POST or None, instance=dato)
    if request.method == 'POST' and formulario.is_valid():
        formulario.save()
        messages.success(request, f'Factura {dato.factura} guardada en «{dato.proyecto.nombre}».')
        return redirect(url_volver)
    return render(request, 'gestion/factura_form.html', {
        'formulario': formulario,
        'dato': dato,
        'titulo': 'Editar factura' if tenia_factura else 'Poner la factura',
        'url_volver': url_volver,
        'texto_volver': texto_volver,
        'nav_tipos': datos_menu(),
        'seccion': 'facturas',
    })


@permission_required('gestion.change_material')
def factura_pagada(request, modelo, pk):
    """Marca una factura emitida como pagada hoy. La fecha se puede cambiar luego al editarla. Solo por POST."""
    dato = cobro_o_404(modelo, pk)
    if request.method == 'POST' and dato.estado_factura() == dato.EMITIDA:
        dato.pagada_el = date.today()
        dato.save(update_fields=['pagada_el'])
        messages.success(request, f'Factura {dato.factura} marcada como pagada hoy.')
    return redirect(volver_de_factura(request, dato)[0])


@permission_required('gestion.change_material')
def factura_quitar(request, modelo, pk):
    """Quita los datos de la factura. El importe sigue en el balance del trabajo. Solo por POST."""
    dato = cobro_o_404(modelo, pk)
    if request.method == 'POST' and dato.factura:
        numero = dato.factura
        dato.factura, dato.vence, dato.pagada_el = '', None, None
        dato.save(update_fields=['factura', 'vence', 'pagada_el'])
        messages.success(request, f'Factura {numero} quitada. El importe sigue en el balance de «{dato.proyecto.nombre}».')
    return redirect(volver_de_factura(request, dato)[0])
