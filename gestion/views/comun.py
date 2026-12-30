"""Lo que comparten varias vistas: los tipos de trabajo, el menú y funciones de ayuda."""
from urllib.parse import urlencode, urlsplit

from django.contrib import messages
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import redirect
from django.urls import reverse

from ..models import clave_nombre, Categoria, Contacto, Material, PrecioProveedor, Proyecto, Tipo


# Apartados de listado: traduce la palabra de la URL al código guardado en la base de datos
TIPOS = {
    'obras': {'codigo': 'OBR', 'titulo': 'Obras', 'corto': 'Obras', 'nuevo': 'Nueva obra', 'imagen': 'img/procesos/obras.jpg'},
    'intervenciones': {'codigo': 'INT', 'titulo': 'Intervenciones', 'corto': 'Interv.', 'nuevo': 'Nueva intervención', 'imagen': 'img/procesos/intervenciones.jpg'},
    'mantenimientos': {'codigo': 'MAN', 'titulo': 'Mantenimientos', 'corto': 'Mant.', 'nuevo': 'Nuevo mantenimiento', 'imagen': 'img/procesos/mantenimientos.jpg'},
    # Solo sale en el menú de Oficina y de los ingenieros
    'ingenieria': {'codigo': 'ING', 'titulo': 'Ingeniería', 'corto': 'Ing.', 'nuevo': 'Nuevo trabajo de ingeniería', 'imagen': ''},
}


def datos_menu():
    # Una sola consulta: agrupa los proyectos por tipo y estado y los cuenta (GROUP BY en SQL).
    # Antes eran 6 count() (en proceso y terminados de cada apartado) en cada página.
    conteo = {}
    for fila in Proyecto.objects.values('tipo', 'estado').annotate(n=Count('id')):
        conteo[(fila['tipo'], fila['estado'])] = fila['n']

    nav_tipos = {}
    for slug, datos in TIPOS.items():
        nav_tipos[slug] = {
            'titulo': datos['titulo'],
            'corto': datos['corto'],
            'imagen': datos['imagen'],
            # get(..., 0): si no hay ningún proyecto de ese tipo y estado, la pareja no sale en la consulta
            'en_proceso': conteo.get((datos['codigo'], 'PRO'), 0),
            'terminados': conteo.get((datos['codigo'], 'TER'), 0),
        }
    return nav_tipos


def guardado(request, lista, mensaje, ok=True, **datos):
    """Respuesta al guardar una casilla de una lista (unidades en Almacén, precio en Material/Precios).
    acciones.js la pide en JSON para no recargar la página; sin él, aviso y de vuelta a la misma lista."""
    if request.headers.get('X-Requested-With') == 'fetch':
        return JsonResponse({'ok': ok, 'mensaje': mensaje, **datos})
    (messages.success if ok else messages.error)(request, mensaje)
    volver = request.POST.get('volver', '')
    return redirect(volver if volver.startswith(reverse(lista)) else lista)


def volver_a(request, destino):
    """Redirige a destino, pero con la búsqueda, los filtros y la página que tenía cuando se salió de él.
    posicion.js manda las últimas direcciones (volver_a); solo vale una de la misma página que destino."""
    partes = urlsplit(destino)
    for url in request.POST.getlist('volver_a'):
        antes = urlsplit(url)
        if not antes.scheme and not antes.netloc and antes.path == partes.path:
            return redirect(partes.path + (f'?{antes.query}' if antes.query else '') + (f'#{partes.fragment}' if partes.fragment else ''))
    return redirect(destino)


def con_contactos(tipo, usados):
    # Los nombres de Contactos y los ya usados, sin repetir (de dos formas de escribirlo, vale la de Contactos)
    nombres = {clave_nombre(n): n for n in usados}
    nombres.update({clave_nombre(n): n for n in Contacto.objects.filter(tipo=tipo).values_list('nombre', flat=True)})
    return [nombres[clave] for clave in sorted(nombres)]


def clientes_existentes():
    # Clientes de Contactos o ya escritos en algún proyecto, para sugerirlos al crear o editar (<datalist>)
    return con_contactos(Contacto.CLIENTE, Proyecto.objects.exclude(cliente='').values_list('cliente', flat=True))


def proveedores_existentes():
    # Proveedores de Contactos o ya escritos en algún material, para sugerirlos al crear o editar (<datalist>)
    usados = [*PrecioProveedor.objects.values_list('proveedor', flat=True).distinct(),
              *Material.objects.exclude(proveedor='').values_list('proveedor', flat=True).distinct()]
    return con_contactos(Contacto.PROVEEDOR, usados)


def slug_del_tipo(proyecto):
    # Apartado al que pertenece el proyecto ('obras', 'intervenciones'...); None si es una urgencia
    for slug, datos in TIPOS.items():
        if datos['codigo'] == proyecto.tipo:
            return slug
    return None


def filtros_material(request, categoria_por_defecto=''):
    """Lo que ha elegido Oficina para encontrar el material: familia (?categoria=FON),
    tipo (&tipo=3) y texto buscado (?buscar=valvula). Llega por GET o con el formulario (POST)."""
    categoria = request.POST.get('categoria') or request.GET.get('categoria') or categoria_por_defecto
    if not Categoria.objects.filter(pk=categoria).exists():
        categoria = ''
    tipo = request.POST.get('tipo') or request.GET.get('tipo', '')
    if not (tipo.isdigit() and categoria and Tipo.objects.filter(pk=tipo, categoria=categoria).exists()):
        tipo = ''
    busqueda = (request.POST.get('buscar') or request.GET.get('buscar', '')).strip()
    tipos = []
    if categoria:
        # Tipos de la familia con cuántos materiales tiene cada uno (las horas no salen aquí)
        tipos = (Tipo.objects.filter(categoria=categoria)
                 .annotate(n=Count('materiales', filter=~Q(materiales__unidad='H')))
                 .filter(n__gt=0).order_by('nombre'))
    return {
        'categorias': Categoria.objects.values_list('codigo', 'nombre'),
        'categoria_actual': categoria,
        'tipos_familia': tipos,
        'tipo_actual': tipo,
        'busqueda_material': busqueda,
    }


def url_con_filtros(pk, filtros, ancla):
    # URL del detalle con los mismos filtros, para seguir apuntando desde el mismo sitio
    parametros = {}
    if filtros['busqueda_material']:
        parametros['buscar'] = filtros['busqueda_material']
    elif filtros['categoria_actual']:
        parametros['categoria'] = filtros['categoria_actual']
        if filtros['tipo_actual']:
            parametros['tipo'] = filtros['tipo_actual']
    url = reverse('detalle_proyecto', args=[pk])
    if parametros:
        url += '?' + urlencode(parametros)
    return url + ancla
