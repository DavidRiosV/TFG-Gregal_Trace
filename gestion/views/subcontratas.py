"""Subcontratas (Oficina): lo que se le paga a cada empresa en cada trabajo (precio pactado o factura
recibida). Se abre desde Contactos → Subcontratas, donde está la lista de empresas (views/contactos.py).
También se añaden y se cambian desde la ficha de cada trabajo."""
from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from ..deshacer import borrar
from ..forms import GastoSubcontrataForm, SubcontrataForm
from ..models import GastoSubcontrata, Proyecto, sin_tildes, Subcontrata
from .comun import datos_menu, volver_a
from .listas import por_paginas
from .previa import euros, pide_previa, previa

__all__ = ['subcontratas', 'gasto_subcontrata_editar', 'gasto_subcontrata_eliminar',
           'subcontrata_editar', 'subcontrata_eliminar']


def proyecto_elegido(request):
    """El trabajo de ?proyecto=5 (se llega así desde su ficha); None si no hay."""
    pk = request.GET.get('proyecto', '')
    return Proyecto.objects.filter(pk=pk).first() if pk.isdecimal() else None


def url_subcontratas(proyecto):
    return reverse('subcontratas') + (f'?proyecto={proyecto.pk}' if proyecto else '')


def volver_de(request, gasto):
    """A dónde se vuelve tras cambiar o borrar un gasto: a la ficha si se llegó desde ella (?ficha=1)."""
    if request.GET.get('ficha') == '1':
        return reverse('detalle_proyecto', args=[gasto.proyecto_id]) + '#economia'
    return url_subcontratas(proyecto_elegido(request))


def guardar_gasto(request, formulario):
    """Guarda el gasto y avisa de lo que ha pasado."""
    gasto = formulario.save(commit=False)
    if gasto.pk is None:
        gasto.creado_por = request.user
    gasto.save()
    importe = f'{gasto.importe:.2f}'.replace('.', ',')
    aviso = f' «{gasto.empresa}» se ha añadido a la lista de empresas.' if formulario.empresa_nueva else ''
    messages.success(request, f'{gasto.empresa}: {gasto.get_forma_display().lower()} de {importe} € en «{gasto.proyecto.nombre}».{aviso}')


@permission_required('gestion.change_material')
def subcontratas(request):
    proyecto = proyecto_elegido(request)
    formulario = GastoSubcontrataForm(request.POST or None, proyecto=proyecto)
    if request.method == 'POST' and formulario.is_valid():
        guardar_gasto(request, formulario)
        return redirect(url_subcontratas(proyecto))

    gastos = GastoSubcontrata.objects.select_related('proyecto', 'empresa')
    if proyecto:
        gastos = gastos.filter(proyecto=proyecto)
    busqueda = request.GET.get('q', '').strip()
    palabras = sin_tildes(busqueda).split()
    gastos = [g for g in gastos if all(
        p in sin_tildes(f'{g.empresa} {g.proyecto.nombre} {g.proyecto.cliente} {g.concepto}') for p in palabras)]

    # Botones Todas / Pactadas / Facturadas, con cuántas hay de cada una
    estado = request.GET.get('estado', '')
    if estado not in dict(GastoSubcontrata.FORMAS):
        estado = ''
    botones = []
    for clave, texto in (('', 'Todas'), (GastoSubcontrata.PACTADO, 'Pactadas'), (GastoSubcontrata.FACTURA, 'Con factura')):
        parametros = request.GET.copy()
        parametros.pop('estado', None)
        parametros.pop('pagina', None)
        if clave:
            parametros['estado'] = clave
        botones.append({'texto': texto, 'activo': clave == estado, 'url': '?' + parametros.urlencode(),
                        'n': sum(1 for g in gastos if not clave or g.forma == clave)})
    if estado:
        gastos = [g for g in gastos if g.forma == estado]
    if pide_previa(request):
        return previa(gastos, lambda g: (str(g.empresa), [g.proyecto.nombre, g.concepto, euros(g.importe)],
                                         reverse('gasto_subcontrata_editar', args=[g.pk])))

    paginas = por_paginas(request, gastos)
    return render(request, 'gestion/subcontratas.html', {
        'gastos': paginas['pagina'].object_list,
        'total': sum(g.importe for g in gastos),
        'botones': botones,
        'estado_actual': estado,
        'busqueda': busqueda,
        'proyecto': proyecto,
        'formulario': formulario,
        'nav_tipos': datos_menu(),
        'seccion': 'contactos',
    } | paginas)


@permission_required('gestion.change_material')
def gasto_subcontrata_editar(request, pk):
    """Cambia un gasto. Con ?factura=1 sale ya marcado «Factura recibida» y con la fecha de hoy."""
    gasto = get_object_or_404(GastoSubcontrata.objects.select_related('proyecto', 'empresa'), pk=pk)
    url_volver = volver_de(request, gasto)
    texto_volver = gasto.proyecto.nombre if request.GET.get('ficha') == '1' else 'Gastos de subcontratas'
    con_factura = request.GET.get('factura') == '1' and gasto.forma == GastoSubcontrata.PACTADO
    inicial = {'forma': GastoSubcontrata.FACTURA, 'fecha': date.today()} if con_factura else None
    pactado = gasto.pactado   # el formulario cambia el gasto al comprobarlo
    formulario = GastoSubcontrataForm(request.POST or None, instance=gasto, initial=inicial)
    if request.method == 'POST' and formulario.is_valid():
        guardar_gasto(request, formulario)
        return redirect(url_volver)
    return render(request, 'gestion/subcontrata_gasto_form.html', {
        'formulario': formulario,
        'titulo': 'Factura recibida' if con_factura else 'Editar subcontrata',
        'pactado': pactado,
        'url_volver': url_volver,
        'texto_volver': texto_volver,
        'nav_tipos': datos_menu(),
        'seccion': 'contactos',
    })


@permission_required('gestion.change_material')
def gasto_subcontrata_eliminar(request, pk):
    gasto = get_object_or_404(GastoSubcontrata, pk=pk)
    url_volver = volver_de(request, gasto)
    if request.method == 'POST':
        borrar(request, gasto, f'Gasto de {gasto.empresa} borrado.')
    return redirect(url_volver)


@permission_required('gestion.change_material')
def subcontrata_editar(request, pk):
    subcontrata = get_object_or_404(Subcontrata, pk=pk)
    nombre = subcontrata.nombre
    # ?ver=1: se ha llegado desde su página, y se vuelve a ella
    url_volver = (reverse('subcontrata_ver', args=[pk]) if request.GET.get('ver') == '1'
                  else reverse('contactos', args=['subcontratas']))
    formulario = SubcontrataForm(request.POST or None, instance=subcontrata)
    if request.method == 'POST' and formulario.is_valid():
        formulario.save()
        messages.success(request, f'Subcontrata «{subcontrata.nombre}» actualizada.')
        return redirect(url_volver)
    return render(request, 'gestion/catalogo_form.html', {
        'formulario': formulario,
        'titulo': f'Editar «{nombre}»',
        'url_lista': url_volver,
        'texto_lista': 'Contactos',
        'nav_tipos': datos_menu(),
        'seccion': 'contactos',
    })


@permission_required('gestion.change_material')
def subcontrata_eliminar(request, pk):
    subcontrata = get_object_or_404(Subcontrata, pk=pk)
    if request.method == 'POST':
        # PROTECT: con gastos apuntados no se puede borrar
        if subcontrata.gastos.exists():
            messages.error(request, f'«{subcontrata.nombre}» no se puede eliminar porque tiene gastos apuntados.')
        else:
            borrar(request, subcontrata, f'Subcontrata «{subcontrata.nombre}» eliminada.')
    return volver_a(request, reverse('contactos', args=['subcontratas']))
