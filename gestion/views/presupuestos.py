"""Montaje de presupuestos (Oficina): portada de Gregal con el resumen de Presto y las notas,
delante del presupuesto completo de Presto.

Todo el trabajo con los PDF se hace en el navegador (pdf-lib y pdf.js, en static/presupuestos/):
los PDF de Presto no se suben al servidor ni se guardan en ningún sitio."""
from django.contrib.auth.decorators import permission_required
from django.shortcuts import render

from .comun import datos_menu

__all__ = ['presupuestos']


@permission_required('gestion.change_proyecto')
def presupuestos(request):
    return render(request, 'gestion/presupuestos.html', {
        'seccion': 'presupuestos',
        'nav_tipos': datos_menu(),
    })
