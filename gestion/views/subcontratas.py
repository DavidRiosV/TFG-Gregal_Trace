"""Subcontratas (Oficina): lo que se le paga a cada empresa en cada trabajo (precio pactado o factura
recibida) y la lista de empresas. También se añaden y se cambian desde la ficha de cada trabajo."""
from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.db.models import Count, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from ..forms import GastoSubcontrataForm, SubcontrataForm
from ..models import GastoSubcontrata, Proyecto, sin_tildes, Subcontrata
from .comun import datos_menu

__all__ = ['subcontratas', 'gasto_subcontrata_editar', 'gasto_subcontrata_eliminar',
           'lista_subcontratas', 'subcontrata_editar', 'subcontrata_eliminar']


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
        if clave:
            parametros['estado'] = clave
        botones.append({'texto': texto, 'activo': clave == estado, 'url': '?' + parametros.urlencode(),
                        'n': sum(1 for g in gastos if not clave or g.forma == clave)})
    if estado:
        gastos = [g for g in gastos if g.forma == estado]

    return render(request, 'gestion/subcontratas.html', {
        'gastos': gastos,
        'total': sum(g.importe for g in gastos),
        'botones': botones,
        'estado_actual': estado,
        'busqueda': busqueda,
        'proyecto': proyecto,
        'formulario': formulario,
        'nav_tipos': datos_menu(),
        'seccion': 'subcontratas',
    })


@permission_required('gestion.change_material')
def gasto_subcontrata_editar(request, pk):
    """Cambia un gasto. Con ?factura=1 sale ya marcado «Factura recibida» y con la fecha de hoy."""
    gasto = get_object_or_404(GastoSubcontrata.objects.select_related('proyecto', 'empresa'), pk=pk)
    url_volver = volver_de(request, gasto)
    texto_volver = gasto.proyecto.nombre if request.GET.get('ficha') == '1' else 'Subcontratas'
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
        'seccion': 'subcontratas',
    })


@permission_required('gestion.change_material')
def gasto_subcontrata_eliminar(request, pk):
    gasto = get_object_or_404(GastoSubcontrata, pk=pk)
    url_volver = volver_de(request, gasto)
    if request.method == 'POST':
        gasto.delete()
        messages.success(request, f'Gasto de {gasto.empresa} borrado.')
    return redirect(url_volver)


@permission_required('gestion.change_material')
def lista_subcontratas(request):
    # Añadir una subcontrata desde el formulario de la misma página
    formulario = SubcontrataForm(request.POST or None)
    if request.method == 'POST' and formulario.is_valid():
        subcontrata = formulario.save()
        messages.success(request, f'«{subcontrata.nombre}» añadida a la lista de empresas.')
        return redirect('lista_subcontratas')

    busqueda = request.GET.get('q', '').strip()
    subcontratas = Subcontrata.objects.annotate(
        num_gastos=Count('gastos'), num_trabajos=Count('gastos__proyecto', distinct=True),
        total=Sum('gastos__importe')).order_by('nombre')
    palabras = sin_tildes(busqueda).split()
    subcontratas = [s for s in subcontratas
                    if all(p in sin_tildes(f'{s.nombre} {s.oficio} {s.telefono} {s.correo}') for p in palabras)]
    return render(request, 'gestion/subcontratas_empresas.html', {
        'subcontratas': subcontratas,
        'busqueda': busqueda,
        'formulario': formulario,
        'nav_tipos': datos_menu(),
        'seccion': 'subcontratas',
    })


@permission_required('gestion.change_material')
def subcontrata_editar(request, pk):
    subcontrata = get_object_or_404(Subcontrata, pk=pk)
    nombre = subcontrata.nombre
    # Se puede llegar desde Contactos: se vuelve al mismo sitio
    contactos = request.GET.get('contactos') == '1'
    url_volver = reverse('contactos', args=['subcontratas']) if contactos else reverse('lista_subcontratas')
    formulario = SubcontrataForm(request.POST or None, instance=subcontrata)
    if request.method == 'POST' and formulario.is_valid():
        formulario.save()
        messages.success(request, f'Subcontrata «{subcontrata.nombre}» actualizada.')
        return redirect(url_volver)
    return render(request, 'gestion/catalogo_form.html', {
        'formulario': formulario,
        'titulo': f'Editar «{nombre}»',
        'url_lista': url_volver,
        'texto_lista': 'Contactos' if contactos else 'Empresas',
        'nav_tipos': datos_menu(),
        'seccion': 'contactos' if contactos else 'subcontratas',
    })


@permission_required('gestion.change_material')
def subcontrata_eliminar(request, pk):
    subcontrata = get_object_or_404(Subcontrata, pk=pk)
    if request.method == 'POST':
        # PROTECT: con gastos apuntados no se puede borrar
        if subcontrata.gastos.exists():
            messages.error(request, f'«{subcontrata.nombre}» no se puede eliminar porque tiene gastos apuntados.')
        else:
            subcontrata.delete()
            messages.success(request, f'Subcontrata «{subcontrata.nombre}» eliminada.')
    if request.GET.get('contactos') == '1':
        return redirect('contactos', 'subcontratas')
    return redirect('lista_subcontratas')
