"""Lo que apuntan los operarios en trabajos ya terminados: Oficina lo ve en el Inicio hasta que pulsa «Visto»,
y n8n lo manda por correo."""
import json
from itertools import groupby

from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.http import JsonResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from ..models import Consumo
from .api import api

__all__ = ['terminados_visto', 'api_apuntes_terminados']

MAXIMO = 200   # apuntes que se miran de una vez


def hay_que_avisar(usuario, proyecto):
    """Oficina no necesita que se le avise de lo que apunta ella misma."""
    return proyecto.esta_terminado() and not usuario.has_perm('gestion.change_proyecto')


def por_trabajo(consumos):
    """Los apuntes por ver, agrupados por trabajo: [{'proyecto', 'apuntes', 'ultimo'}]."""
    consumos = consumos.filter(por_ver=True).select_related('proyecto', 'material', 'campo', 'trabajador').order_by('proyecto_id', 'id')[:MAXIMO]
    grupos = []
    for proyecto, suyos in groupby(consumos, key=lambda c: c.proyecto):
        apuntes = [{'id': c.pk, 'quien': c.trabajador.get_full_name() or c.trabajador.username,
                    'que': f'{c.cantidad_texto()} de {c.descripcion()}', 'fecha': f'{c.fecha:%d/%m/%Y}'} for c in suyos]
        grupos.append({'proyecto': proyecto, 'apuntes': apuntes, 'ultimo': apuntes[-1]['id']})
    return grupos


def avisos_terminados():
    """Para el Inicio de Oficina."""
    return por_trabajo(Consumo.objects.all())


@permission_required('gestion.change_proyecto')
@require_POST
def terminados_visto(request, pk):
    # Solo hasta el último que se enseñaba: si mientras tanto ha entrado otro, ese sigue por ver
    hasta = request.POST.get('hasta', '')
    if hasta.isdecimal():
        Consumo.objects.filter(proyecto_id=pk, por_ver=True, pk__lte=int(hasta)).update(por_ver=False)
        messages.success(request, 'Marcado como visto.')
    return redirect('index')


@api
def api_apuntes_terminados(request):
    """n8n lo llama varias veces al día para avisar por correo. Sin cuerpo, devuelve lo que aún no se ha avisado;
    con {"avisados": [ids]}, lo marca (después de mandar el correo, para que no se pierda ninguno)."""
    try:
        avisados = json.loads(request.body or b'{}').get('avisados')
        if avisados is not None:
            avisados = [int(pk) for pk in avisados]
    except (ValueError, TypeError, AttributeError):
        return JsonResponse({'error': 'El cuerpo tiene que ser {"avisados": [ids]}'}, status=400)
    if avisados is not None:
        return JsonResponse({'avisados': Consumo.objects.filter(pk__in=avisados, avisado__isnull=True).update(avisado=timezone.now())})

    grupos = por_trabajo(Consumo.objects.filter(avisado__isnull=True))
    return JsonResponse({
        'total': sum(len(g['apuntes']) for g in grupos),
        'ids': [a['id'] for g in grupos for a in g['apuntes']],
        'trabajos': [{'nombre': g['proyecto'].nombre, 'cliente': g['proyecto'].cliente, 'apuntes': g['apuntes'],
                      'enlace': request.build_absolute_uri(reverse('detalle_proyecto', args=[g['proyecto'].pk])) + '#apuntes'}
                     for g in grupos],
    })
