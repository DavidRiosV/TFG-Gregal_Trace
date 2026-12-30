"""Trabajos que se acercan a su presupuesto o ya lo han pasado: salen en el Inicio de Oficina y n8n avisa por correo."""
import json

from django.http import JsonResponse
from django.urls import reverse

from ..economia import completar, con_importes
from ..models import Proyecto
from .api import api

__all__ = ['api_avisos_margen']

CERCA, PASADO = 80, 100   # % gastado a partir del que se avisa


def uso_del_presupuesto():
    """Los trabajos en proceso con presupuesto y cuánto llevan gastado, primero los que más.
    «nivel»: 0, va bien; 80, se acerca al presupuesto; 100, lo ha pasado."""
    trabajos = []
    for p in con_importes(Proyecto.objects.filter(estado='PRO', presupuesto__gt=0)):
        gastado = completar(p).gastado
        usado = int(gastado * 100 / p.presupuesto)
        nivel = PASADO if gastado > p.presupuesto else CERCA if usado >= CERCA else 0
        trabajos.append({'proyecto': p, 'usado': usado, 'gastado': gastado, 'pasado': max(gastado - p.presupuesto, 0), 'nivel': nivel})
    return sorted(trabajos, key=lambda t: -t['usado'])


@api
def api_avisos_margen(request):
    """n8n lo llama cada mañana. Sin cuerpo, devuelve los trabajos que han subido de nivel desde el último aviso;
    con {"avisados": {"12": 80}}, lo apunta (después de mandar el correo, para que no se pierda ninguno).
    De cada trabajo sale un correo al acercarse y otro al pasarse, no uno cada día."""
    try:
        avisados = json.loads(request.body or b'{}').get('avisados')
        if avisados is not None:
            avisados = {int(pk): int(nivel) for pk, nivel in avisados.items()}
            if not set(avisados.values()) <= {CERCA, PASADO}:
                raise ValueError
    except (ValueError, TypeError, AttributeError):
        return JsonResponse({'error': 'El cuerpo tiene que ser {"avisados": {"id": 80 o 100}}'}, status=400)
    if avisados is not None:
        return JsonResponse({'avisados': sum(Proyecto.objects.filter(pk=pk).update(aviso_margen=nivel) for pk, nivel in avisados.items())})

    trabajos = uso_del_presupuesto()
    # Si ha bajado (se amplió el presupuesto o se quitó un gasto), se podrá volver a avisar
    for nivel in (0, CERCA):
        Proyecto.objects.filter(pk__in=[t['proyecto'].pk for t in trabajos if t['nivel'] == nivel], aviso_margen__gt=nivel).update(aviso_margen=nivel)
    nuevos = [t for t in trabajos if t['nivel'] > t['proyecto'].aviso_margen]
    return JsonResponse({
        'total': len(nuevos),
        'avisados': {str(t['proyecto'].pk): t['nivel'] for t in nuevos},
        'trabajos': [{'nombre': t['proyecto'].nombre, 'cliente': t['proyecto'].cliente, 'usado': t['usado'],
                      'gastado': float(t['gastado']), 'presupuesto': float(t['proyecto'].presupuesto), 'pasado': float(t['pasado']),
                      'enlace': request.build_absolute_uri(reverse('detalle_proyecto', args=[t['proyecto'].pk])) + '#economia'}
                     for t in nuevos],
    })
