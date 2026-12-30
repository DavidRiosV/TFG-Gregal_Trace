"""Tesorería (Oficina): resumen del flujo de caja, compras y ventas mes a mes. Las cuentas están en tesoreria.py."""
from datetime import date
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from ..deshacer import borrar
from ..forms import PagoForm, PagoSubcontrataForm, SaldoBancoForm
from ..models import GastoSubcontrata, Pago, sin_tildes
from ..tesoreria import compras, flujo_del_anio, NOMBRES_MES, MESES, por_meses, suma, ventas
from .comun import datos_menu
from .listas import por_paginas
from .previa import euros as con_euros, pide_previa, previa

__all__ = ['tesoreria', 'tesoreria_compras', 'tesoreria_ventas', 'pago_crear', 'compra_editar', 'compra_pagada',
           'pago_eliminar']


def anio_elegido(request):
    texto = request.GET.get('anio', '')
    return int(texto) if texto.isdecimal() and 2000 <= int(texto) <= 2100 else date.today().year


def volver_al_listado(request, por_defecto='tesoreria_compras'):
    """Vuelve al listado con el mes y los filtros que tenía (campo oculto «volver»); solo dentro de Tesorería."""
    volver = request.POST.get('volver', '')
    return redirect(volver if volver.startswith(reverse('tesoreria')) else por_defecto)


def euros(importe):
    return f'{importe:.2f}'.replace('.', ',')


def grafica_caja(meses):
    """Alto de las dos barras de cada mes (en % de la gráfica) y las rayas de la escala, en números redondos."""
    mayor = max([float(max(m['ventas'], m['compras'])) for m in meses])
    if not mayor:
        return None
    # Entre 2 y 5 tramos de 1, 2 o 5 por una potencia de 10
    tramo = next(t for t in (n * 10 ** e for e in range(10) for n in (1, 2, 5)) if mayor <= t * 5)
    tope = tramo * -(-mayor // tramo)
    return {
        'rayas': [{'valor': tramo * n, 'alto': f'{tramo * n * 100 / tope:.2f}'} for n in range(int(tope // tramo) + 1)],
        'meses': [{**m, 'entra': f"{float(m['ventas']) * 100 / tope:.2f}", 'sale': f"{float(m['compras']) * 100 / tope:.2f}"} for m in meses],
    }


@permission_required('gestion.change_material')
def tesoreria(request):
    """Resumen: qué entra, qué sale y con cuánto se queda la cuenta cada mes."""
    formulario = SaldoBancoForm(request.POST or None)
    if request.method == 'POST' and formulario.is_valid():
        saldo = formulario.save()
        messages.success(request, f'Saldo del banco apuntado: {euros(saldo.importe)} € el {saldo.fecha:%d/%m/%Y}.')
        return redirect('tesoreria')
    hoy, anio = date.today(), anio_elegido(request)
    flujo = flujo_del_anio(anio, hoy)
    por_cobrar = [m for m in flujo['ventas'] if not m.pagado]
    por_pagar = [m for m in flujo['compras'] if not m.pagado]

    def despues(movimientos):
        return suma([m for m in movimientos if m.fecha_caja.year > hoy.year])
    return render(request, 'gestion/tesoreria.html', {
        'anio': anio,
        'meses': flujo['meses'],
        'grafica': grafica_caja(flujo['meses']),
        'apuntado': flujo['apuntado'],
        'formulario': formulario,
        'por_cobrar': suma(por_cobrar),
        'por_pagar': suma(por_pagar),
        # Lo pendiente para el año que viene no sale en la lista de este año: se avisa aparte
        'anio_siguiente': hoy.year + 1,
        'cobrar_despues': despues(por_cobrar),
        'pagar_despues': despues(por_pagar),
        'cobros_atrasados': [m for m in por_cobrar if m.atrasado],
        'pagos_atrasados': [m for m in por_pagar if m.atrasado],
        'total_ventas': sum(m['ventas'] for m in flujo['meses']),
        'total_compras': sum(m['compras'] for m in flujo['meses']),
        'total_neto': sum(m['neto'] for m in flujo['meses']),
        'subcontratas_sin_plazo': GastoSubcontrata.objects.filter(plazo='').count(),
        'url_anio_anterior': f'?anio={anio - 1}',
        'url_anio_siguiente': f'?anio={anio + 1}',
        'nav_tipos': datos_menu(),
        'seccion': 'tesoreria',
    })


def listado(request, apartado, movimientos, extra=None):
    """Compras o ventas de un año: una casilla por mes con su total y la lista, del mes elegido o de todo el año."""
    hoy, anio = date.today(), anio_elegido(request)
    mes = request.GET.get('mes', '')
    mes = int(mes) if mes.isdecimal() and 1 <= int(mes) <= 12 else None
    estado = request.GET.get('estado', '')
    if estado not in ('pendiente', 'pagado', *((extra or {}).keys())):
        estado = ''
    busqueda = request.GET.get('q', '').strip()

    def url(**cambios):
        datos = {'anio': anio, 'mes': mes, 'estado': estado, 'q': busqueda, **cambios}
        return '?' + urlencode({clave: valor for clave, valor in datos.items() if valor})

    palabras = sin_tildes(busqueda).split()
    movimientos = [m for m in movimientos if all(
        p in sin_tildes(f"{m.quien} {m.numero} {m.detalle} {m.proyecto.nombre if m.proyecto else ''}") for p in palabras)]
    meses = por_meses(movimientos, anio)
    elegidos = meses[mes - 1] if mes else [m for lista in meses for m in lista]
    elegidos = sorted(elegidos, key=lambda m: (m.fecha_caja, m.quien))
    grupos = {'': elegidos, 'pendiente': [m for m in elegidos if not m.pagado], 'pagado': [m for m in elegidos if m.pagado]}
    es_compras = apartado == 'compras'
    textos = [('', 'Todas'), ('pendiente', 'Por pagar' if es_compras else 'Por cobrar'), ('pagado', 'Pagadas' if es_compras else 'Cobradas')]
    botones = [{'texto': texto, 'n': len(grupos[clave]), 'url': url(estado=clave), 'activo': clave == estado} for clave, texto in textos]
    return {
        'apartado': apartado,
        'anio': anio,
        'mes': mes,
        'nombre_mes': NOMBRES_MES[mes - 1] if mes else '',
        'meses': [{'corto': MESES[n], 'nombre': NOMBRES_MES[n], 'total': suma(lista), 'url': url(mes='' if mes == n + 1 else n + 1),
                   'activo': mes == n + 1, 'actual': (anio, n + 1) == (hoy.year, hoy.month)} for n, lista in enumerate(meses)],
        'movimientos': grupos.get(estado, []),
        'total': suma(grupos.get(estado, [])),
        'botones': botones,
        'estado_actual': estado,
        'busqueda': busqueda,
        'url_anio_anterior': url(anio=anio - 1, mes=''),
        'url_anio_siguiente': url(anio=anio + 1, mes=''),
        'url_sin': url(estado='sin', mes=''),
        'nav_tipos': datos_menu(),
        'seccion': 'tesoreria',
    }


def fila_movimiento(m):
    return m.quien, [m.numero, m.proyecto.nombre if m.proyecto else m.detalle, f'{m.fecha_caja:%d/%m/%Y}', con_euros(m.importe)], m.url_editar


@permission_required('gestion.change_material')
def tesoreria_ventas(request):
    contexto = listado(request, 'ventas', ventas(date.today(), anio_elegido(request)))
    if pide_previa(request):
        return previa(contexto['movimientos'], fila_movimiento)
    paginas = por_paginas(request, contexto['movimientos'])
    return render(request, 'gestion/tesoreria_lista.html', contexto | paginas | {'movimientos': paginas['pagina'].object_list})


@permission_required('gestion.change_material')
def tesoreria_compras(request):
    contexto = listado(request, 'compras', compras(date.today(), anio_elegido(request)), extra={'sin': 'Sin plazo'})
    # Subcontratas de los trabajos a las que falta decir cuándo se pagan: no cuentan hasta entonces
    palabras = sin_tildes(contexto['busqueda']).split()
    sin_plazo = [g for g in GastoSubcontrata.objects.filter(plazo='').select_related('proyecto', 'empresa')
                 if all(p in sin_tildes(f'{g.empresa} {g.proyecto.nombre} {g.concepto}') for p in palabras)]
    contexto['botones'].append({'texto': 'Subcontratas sin plazo', 'n': len(sin_plazo), 'url': contexto['url_sin'],
                                'activo': contexto['estado_actual'] == 'sin'})
    contexto['sin_plazo'] = sin_plazo
    if pide_previa(request):
        if contexto['estado_actual'] == 'sin':
            return previa(sin_plazo, lambda g: (str(g.empresa), [g.proyecto.nombre, g.concepto, con_euros(g.importe)],
                                                reverse('compra_editar', args=['subcontrata', g.pk])))
        return previa(contexto['movimientos'], fila_movimiento)
    clave = 'sin_plazo' if contexto['estado_actual'] == 'sin' else 'movimientos'
    paginas = por_paginas(request, contexto[clave])
    return render(request, 'gestion/tesoreria_lista.html', contexto | paginas | {clave: paginas['pagina'].object_list})


@permission_required('gestion.change_material')
def pago_crear(request):
    formulario = PagoForm(request.POST or None)
    if request.method == 'POST' and formulario.is_valid():
        pagos = formulario.crear(request.user)
        veces = f' {len(pagos)} meses seguidos' if len(pagos) > 1 else ''
        messages.success(request, f'Pago de {euros(pagos[0].importe)} € a {pagos[0].nombre} guardado{veces}.')
        return redirect('tesoreria_compras')
    return pagina_formulario(request, formulario, 'Nueva compra')


def pagina_formulario(request, formulario, titulo, gasto=None):
    return render(request, 'gestion/pago_form.html', {
        'formulario': formulario, 'titulo': titulo, 'gasto': gasto, 'url_volver': reverse('tesoreria_compras'),
        'nav_tipos': datos_menu(), 'seccion': 'tesoreria',
    })


def compra_o_404(modelo, pk):
    clases = {'pago': Pago, 'subcontrata': GastoSubcontrata}
    if modelo not in clases:
        raise Http404
    return get_object_or_404(clases[modelo], pk=pk)


@permission_required('gestion.change_material')
def compra_editar(request, modelo, pk):
    """Cambia un pago, o dice cuándo se le paga a una subcontrata."""
    compra = compra_o_404(modelo, pk)
    es_pago = modelo == 'pago'
    formulario = (PagoForm if es_pago else PagoSubcontrataForm)(request.POST or None, instance=compra)
    if request.method == 'POST' and formulario.is_valid():
        formulario.save()
        messages.success(request, f'{compra.nombre if es_pago else compra.empresa}: cambios guardados.')
        return redirect('tesoreria_compras')
    return pagina_formulario(request, formulario, 'Editar compra' if es_pago else 'Pago a subcontrata', None if es_pago else compra)


@permission_required('gestion.change_material')
def compra_pagada(request, modelo, pk):
    """Marca una compra como pagada hoy. Solo por POST."""
    compra = compra_o_404(modelo, pk)
    if request.method == 'POST' and compra.plazo and not compra.pagada_el:
        compra.pagada_el = date.today()
        compra.save(update_fields=['pagada_el'])
        messages.success(request, 'Marcada como pagada hoy.')
    return volver_al_listado(request)


@permission_required('gestion.change_material')
def pago_eliminar(request, pk):
    """Borra un pago. Las subcontratas se borran en su trabajo. Solo por POST."""
    pago = get_object_or_404(Pago, pk=pk)
    if request.method == 'POST':
        borrar(request, pago, f'Pago a {pago.nombre} borrado.')
    return volver_al_listado(request)
