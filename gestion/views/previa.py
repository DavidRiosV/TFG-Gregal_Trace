"""Previsualización de los buscadores: mientras se escribe, desplegables.js pide la misma lista con ?previa=1
y la vista devuelve los primeros resultados en JSON en vez de la página. Así son siempre los que saldrían al
pulsar «Buscar», con los mismos filtros y permisos."""
from urllib.parse import urlencode

from django.http import JsonResponse
from django.template.defaultfilters import floatformat
from django.urls import reverse

from ..models import buscar_materiales, Material

MAXIMO = 8


def pide_previa(request):
    return request.method == 'GET' and request.GET.get('previa') == '1'


def previa(encontrados, fila):
    """«encontrados» es una lista o una consulta; fila(x) da el título, el detalle y la dirección de cada uno."""
    total = len(encontrados) if isinstance(encontrados, list) else encontrados.count()
    resultados = []
    for encontrado in encontrados[:MAXIMO]:
        titulo, detalle, url = fila(encontrado)
        resultados.append({'titulo': titulo, 'detalle': ' · '.join(str(d) for d in detalle if d), 'url': url})
    respuesta = JsonResponse({'total': total, 'resultados': resultados})
    respuesta['Cache-Control'] = 'no-store'   # la página y su previsualización comparten dirección
    return respuesta


def euros(importe):
    return floatformat(importe, '2g') + ' €'


def fila_trabajo(proyecto):
    return proyecto.nombre, [proyecto.cliente, proyecto.get_estado_display()], reverse('detalle_proyecto', args=[proyecto.pk])


def previa_material(request, ancla=''):
    """Buscador de «Apuntar material»: al elegir uno, la página sale con él en la lista."""
    materiales = Material.objects.exclude(unidad='H').select_related('categoria').order_by('nombre')
    return previa(buscar_materiales(materiales, request.GET.get('buscar', '')), lambda m: (
        m.nombre, [m.categoria.nombre, m.proveedor], '?' + urlencode({'buscar': m.nombre}) + ancla))
