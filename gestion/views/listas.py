"""Lo que comparten las listas: «Ordenar por» y, en Precios y Almacén, los desplegables de familia y tipo."""
from urllib.parse import urlencode

from django.core.paginator import Paginator
from django.db.models import Case, Count, F, Value, When

from ..models import Categoria, Tipo
from .comun import filtros_material


def url_cambiando(request, **cambios):
    # La URL actual (?categoria=...&q=...) cambiando solo algunos parámetros; los vacíos se quitan.
    # Con otro filtro u otro orden se empieza por la primera página
    parametros = request.GET.dict() | {'pagina': ''}
    parametros.update(cambios)
    parametros = {clave: valor for clave, valor in parametros.items() if valor}
    return '?' + urlencode(parametros)


# Lo que falta (sin tipo, sin precio) va siempre al final, se ordene en el sentido que se ordene
SIN_PRECIO = Case(When(precio=0, then=Value(1)), default=Value(0))
TIPO = F('tipo__nombre').asc(nulls_last=True)
ORDENES = {
    'familia': ('categoria__orden', 'categoria__nombre', TIPO, 'nombre'),
    '-familia': ('-categoria__orden', '-categoria__nombre', TIPO, 'nombre'),
    'tipo': (TIPO, 'categoria__orden', 'nombre'),
    '-tipo': (F('tipo__nombre').desc(nulls_last=True), 'categoria__orden', 'nombre'),
    'nombre': ('nombre',),
    '-nombre': ('-nombre',),
    'precio': (SIN_PRECIO, 'precio', 'nombre'),
    '-precio': (SIN_PRECIO, '-precio', 'nombre'),
    'cantidad': ('stock', 'nombre'),
    '-cantidad': ('-stock', 'nombre'),
    'total': (F('precio') * F('stock'), 'nombre'),
    '-total': ((F('precio') * F('stock')).desc(), 'nombre'),
}
# Opciones de «Ordenar por», con el sentido en el que empieza cada una (la cantidad, de más a menos)
OPCIONES_ORDEN = [('familia', 'Familia'), ('tipo', 'Tipo'), ('nombre', 'Nombre'), ('precio', 'Precio'),
                  ('-cantidad', 'Cantidad en almacén')]
# Solo en Almacén: lo que valen las unidades que hay de cada material
ORDEN_TOTAL = ('-total', 'Precio total')
SENTIDOS = {
    'familia': 'por familia y tipo', '-familia': 'por familia, empezando por la última',
    'tipo': 'por tipo, de la A a la Z', '-tipo': 'por tipo, de la Z a la A',
    'nombre': 'por nombre, de la A a la Z', '-nombre': 'por nombre, de la Z a la A',
    'precio': 'del más barato al más caro', '-precio': 'del más caro al más barato',
    'cantidad': 'de menos a más unidades', '-cantidad': 'de más a menos unidades',
    'total': 'de menos a más precio total', '-total': 'de más a menos precio total',
}


def _del_reves(orden):
    return orden[1:] if orden.startswith('-') else '-' + orden


def datos_orden(request, opciones, orden, sentidos):
    """Lo que necesitan el desplegable «Ordenar por» y las cabeceras de la tabla, que ordenan al pulsarlas."""
    campo = orden.lstrip('-')
    cabeceras = {}
    for codigo, _ in opciones:
        suyo = codigo.lstrip('-')
        activa = suyo == campo
        # Pulsar la cabecera por la que ya está ordenado le da la vuelta
        destino = _del_reves(orden) if activa else codigo
        cabeceras[suyo] = {'activa': activa, 'url': url_cambiando(request, orden=destino, pagina=''),
                           'flecha': '↓' if (orden if activa else codigo).startswith('-') else '↑'}
    return {
        'orden_actual': orden,
        # La opción elegida lleva el sentido actual, para no perderlo al buscar o cambiar de familia
        'opciones_orden': [{'valor': orden if codigo.lstrip('-') == campo else codigo, 'texto': texto,
                            'elegida': codigo.lstrip('-') == campo} for codigo, texto in opciones],
        'texto_orden': sentidos[orden],
        'cabeceras': cabeceras,
        # Sin el sentido contrario (la próxima cita, por ejemplo) no sale el botón de invertir
        'url_invertir': cabeceras[campo]['url'] if _del_reves(orden) in sentidos else '',
    }


def ordenar_lista(request, materiales, con_precio=True, con_total=False):
    """Ordena los materiales por ?orden=... y devuelve también los datos de «Ordenar por»."""
    opciones = [opcion for opcion in OPCIONES_ORDEN if con_precio or opcion[0] != 'precio']
    if con_total:
        opciones.append(ORDEN_TOTAL)
    campos = [codigo.lstrip('-') for codigo, _ in opciones]
    orden = request.GET.get('orden', '')
    if orden not in ORDENES or orden.lstrip('-') not in campos:
        orden = 'familia'
    return materiales.order_by(*ORDENES[orden]), datos_orden(request, opciones, orden, SENTIDOS)


# Materiales por página: con la lista entera (900), Almacén pesaba 3,4 MB y el navegador se quedaba congelado
POR_PAGINA = 50


def por_paginas(request, lista, parametro='pagina', por_pagina=POR_PAGINA, ancla=''):
    """La página ?pagina=... de una lista o consulta y lo que necesita paginas.html. Con otro parámetro y su ancla
    puede haber varias listas en la misma página (las pestañas de un trabajo: ?apuntes=2#apuntes)."""
    pagina = Paginator(lista, por_pagina).get_page(request.GET.get(parametro))
    base = url_cambiando(request, **{parametro: ''})
    return {'pagina': pagina, 'base_paginas': base + ('&' if len(base) > 1 else '') + parametro + '=', 'ancla': ancla}


def paginar(request, materiales):
    datos = por_paginas(request, materiales)
    return datos | {'materiales': datos['pagina'].object_list}


def filtros_lista(request):
    """Familia y tipo elegidos. Si se elige un tipo sin haber elegido familia, la familia es la suya."""
    tipo = request.GET.get('tipo', '')
    suya = ''
    if not request.GET.get('categoria') and tipo.isdigit():
        suya = Tipo.objects.filter(pk=tipo).values_list('categoria', flat=True).first() or ''
    return filtros_material(request, categoria_por_defecto=suya)


def filtrar_lista(materiales, filtros):
    if filtros['categoria_actual']:
        materiales = materiales.filter(categoria=filtros['categoria_actual'])
        if filtros['tipo_actual']:
            materiales = materiales.filter(tipo=filtros['tipo_actual'])
    return materiales


def desplegables(materiales, filtros):
    """Opciones de «Familia» y «Tipo» con cuántos materiales hay en cada una (con la búsqueda ya aplicada)."""
    por_familia = dict(materiales.order_by().values_list('categoria').annotate(n=Count('id')))
    por_tipo = dict(materiales.order_by().values_list('tipo').annotate(n=Count('id')))
    tipos = Tipo.objects.select_related('categoria').order_by('categoria__orden', 'categoria__nombre', 'nombre')
    if filtros['categoria_actual']:
        tipos = tipos.filter(categoria=filtros['categoria_actual'])
    return {
        'opciones_familia': [{'codigo': codigo, 'nombre': nombre, 'n': por_familia.get(codigo, 0)}
                             for codigo, nombre in Categoria.objects.values_list('codigo', 'nombre')],
        'total_familias': sum(por_familia.values()),
        # Solo los tipos que tienen algo (y el elegido, aunque la búsqueda lo deje a cero)
        'opciones_tipo': [{'pk': str(tipo.pk), 'nombre': tipo.nombre, 'familia': tipo.categoria.nombre,
                           'n': por_tipo.get(tipo.pk, 0)}
                          for tipo in tipos if por_tipo.get(tipo.pk) or str(tipo.pk) == filtros['tipo_actual']],
    }
