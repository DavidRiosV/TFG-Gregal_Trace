"""Editar los apuntes económicos de un trabajo: certificaciones (anticipos, cuotas), ingresos, gastos de subcontrata y presupuesto."""
from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from ..forms import CertificacionForm, EconomiaForm, GastoSubcontrataForm, IngresoForm
from ..models import Certificacion, GastoSubcontrata, Ingreso, Proyecto, Subcontrata
from .comun import datos_menu, slug_del_tipo

__all__ = ['economia_editar']


@permission_required('gestion.change_material')
def economia_editar(request, modelo, pk):
    """Cambia un apunte económico (Oficina). Los totales no se guardan: se calculan al abrir la ficha."""
    if modelo == 'certificacion':
        dato = get_object_or_404(Certificacion.objects.select_related('proyecto'), pk=pk)
        cobros = dato.proyecto.cobros()   # certificación, anticipo o cuota, según el tipo de trabajo
        nombre = cobros['singular']
        formulario = CertificacionForm(request.POST or None, instance=dato, cobros=cobros)
    elif modelo == 'ingreso':
        dato = get_object_or_404(Ingreso.objects.select_related('proyecto'), pk=pk)
        nombre = 'Ingreso'
        formulario = IngresoForm(request.POST or None, instance=dato)
    elif modelo == 'subcontrata':
        dato = get_object_or_404(GastoSubcontrata.objects.select_related('proyecto', 'empresa'), pk=pk)
        nombre = 'Gasto de subcontrata'
        formulario = GastoSubcontrataForm(request.POST or None, instance=dato)
    elif modelo == 'presupuesto':
        # El presupuesto es un dato del propio trabajo: aquí pk es el del trabajo
        dato = get_object_or_404(Proyecto, pk=pk)
        nombre = 'Presupuesto'
        formulario = EconomiaForm(request.POST or None, instance=dato)
    else:
        return redirect('index')

    proyecto = dato if modelo == 'presupuesto' else dato.proyecto
    url_volver = reverse('detalle_proyecto', args=[proyecto.pk]) + '#economia'
    if request.method == 'POST' and formulario.is_valid():
        formulario.save()
        messages.success(request, f'{nombre}: cambios guardados.')
        return redirect(url_volver)

    return render(request, 'gestion/economia_form.html', {
        'formulario': formulario,
        'titulo': f'Editar {nombre.lower()}',
        'proyecto': proyecto,
        'subcontratas': Subcontrata.objects.all() if modelo == 'subcontrata' else None,
        'url_volver': url_volver,
        'nav_tipos': datos_menu(),
        'seccion': slug_del_tipo(proyecto) or 'urgencias',
    })
