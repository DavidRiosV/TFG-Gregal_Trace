"""Subcontratas (Oficina): lista de empresas para elegir al añadir un gasto de subcontrata."""
from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.db.models import Count, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from ..forms import SubcontrataForm
from ..models import sin_tildes, Subcontrata
from .comun import datos_menu

__all__ = ['lista_subcontratas', 'subcontrata_editar', 'subcontrata_eliminar']


@permission_required('gestion.change_material')
def lista_subcontratas(request):
    # Añadir una subcontrata desde el formulario de la misma página
    formulario = SubcontrataForm(request.POST or None)
    if request.method == 'POST' and formulario.is_valid():
        subcontrata = formulario.save()
        messages.success(request, f'«{subcontrata.nombre}» añadida a la lista de subcontratas.')
        return redirect('lista_subcontratas')

    busqueda = request.GET.get('q', '').strip()
    subcontratas = Subcontrata.objects.annotate(
        num_gastos=Count('gastos'), num_trabajos=Count('gastos__proyecto', distinct=True),
        total=Sum('gastos__importe')).order_by('nombre')
    palabras = sin_tildes(busqueda).split()
    subcontratas = [s for s in subcontratas
                    if all(p in sin_tildes(f'{s.nombre} {s.oficio} {s.telefono} {s.correo}') for p in palabras)]
    return render(request, 'gestion/subcontratas.html', {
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
    formulario = SubcontrataForm(request.POST or None, instance=subcontrata)
    if request.method == 'POST' and formulario.is_valid():
        formulario.save()
        messages.success(request, f'Subcontrata «{subcontrata.nombre}» actualizada.')
        return redirect('lista_subcontratas')
    return render(request, 'gestion/catalogo_form.html', {
        'formulario': formulario,
        'titulo': f'Editar «{nombre}»',
        'url_lista': reverse('lista_subcontratas'),
        'texto_lista': 'Subcontratas',
        'nav_tipos': datos_menu(),
        'seccion': 'subcontratas',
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
    return redirect('lista_subcontratas')
