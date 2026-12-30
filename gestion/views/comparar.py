"""Material/Precios > Proveedores: quién es más barato de media, por familia, tipo o material (Oficina).

Un proveedor vende válvulas y otro codos, así que la media de sus precios no dice nada. Se comparan solo los
materiales que venden dos o más: en cada uno, cuánto más caro es cada proveedor que el más barato. La media de
esos porcentajes es la barra de la gráfica: 0 % es «siempre el más barato»."""
from django.contrib.auth.decorators import permission_required
from django.shortcuts import render

from ..models import Material
from .comun import datos_menu
from .listas import desplegables, filtrar_lista, filtros_lista, por_paginas, url_cambiando
from .proveedores import precios_por_material

__all__ = ['comparar_proveedores']

# Con menos materiales en común (o menos de uno de cada diez de los comparados), la media dice poco:
# se avisa y no se destaca como el más barato
MINIMO = 5


def _anchos(filas, dato):
    # Largo de cada barra en % de la más larga. En texto, para que en el CSS lleve punto y no coma
    mayor = max((fila[dato] for fila in filas if fila[dato]), default=0)
    for fila in filas:
        fila['ancho'] = f'{float(fila[dato] / mayor * 100):.1f}' if mayor and fila[dato] else '0'


def _medias(materiales):
    """Una fila por proveedor, del más barato al más caro de media; los que no se pueden comparar, al final."""
    filas = {}
    minimo = max(MINIMO, sum(len(m.ofertas) > 1 for m in materiales) / 10)
    for material in materiales:
        for oferta in material.ofertas:
            fila = filas.setdefault(oferta['clave'], {'nombre': oferta['proveedor'], 'total': 0, 'gana': 0, 'demas': []})
            fila['total'] += 1
            if len(material.ofertas) > 1:
                fila['demas'].append(oferta['demas'])
                fila['gana'] += not oferta['demas']
    for fila in filas.values():
        demas = fila.pop('demas')
        fila['comparados'] = len(demas)
        fila['media'] = sum(demas) / len(demas) if demas else None
        fila['pocos'] = 0 < len(demas) < minimo
    filas = sorted(filas.values(), key=lambda f: (f['media'] is None, f['media'] or 0, -f['comparados'], f['nombre']))
    _anchos(filas, 'media')
    return filas


@permission_required('gestion.change_material')
def comparar_proveedores(request):
    precios = precios_por_material()
    todos = Material.objects.select_related('categoria', 'tipo').exclude(unidad='H').filter(
        pk__in=[pk for pk, suyos in precios.items() if any(p['precio'] for p in suyos)])
    filtros = filtros_lista(request)
    materiales = list(filtrar_lista(todos, filtros).order_by('nombre'))
    for material in materiales:
        # precios_por_material los da del más barato al más caro
        material.ofertas = [p for p in precios[material.pk] if p['precio']]
        minimo = material.ofertas[0]['precio']
        for oferta in material.ofertas:
            oferta['demas'] = (oferta['precio'] / minimo - 1) * 100

    elegido = next((m for m in materiales if str(m.pk) == request.GET.get('material', '')), None)
    if elegido:
        filas = [{'nombre': o['proveedor'], 'precio': o['precio'], 'demas': o['demas'], 'fecha': o['fecha'], 'mejor': not o['demas']}
                 for o in elegido.ofertas]
        _anchos(filas, 'precio')
        comparados = []
    else:
        filas = _medias(materiales)
        comparados = [m for m in materiales if len(m.ofertas) > 1]
        mejor = next((f for f in filas if f['media'] is not None and not f['pocos']), None)
        if mejor:
            mejor['mejor'] = True

    paginas = por_paginas(request, comparados)
    for material in paginas['pagina']:
        material.url = url_cambiando(request, material=material.pk)

    contexto = {
        'filas': filas,
        'material': elegido,
        'materiales': materiales,
        'comparados': paginas['pagina'].object_list,
        'num_comparados': len(comparados),
        # En un material puede haber empate: se nombran todos
        'mejores': ' y '.join(f['nombre'] for f in filas if f.get('mejor')),
        'con_filtros': bool(elegido or filtros['categoria_actual']),
        'url_todos': url_cambiando(request, material=''),
        'nav_tipos': datos_menu(),
        'seccion': 'materiales',
    }
    contexto.update(paginas | filtros | desplegables(todos, filtros))
    return render(request, 'gestion/comparar_proveedores.html', contexto)
