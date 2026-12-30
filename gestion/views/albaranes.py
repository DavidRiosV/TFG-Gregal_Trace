"""Albaranes y fotos de la obra: verlos, borrarlos y el listado de Oficina."""
from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.db.models import Count, Max
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse

from .. import clasificador
from ..forms import agrupar_por_tipo, MaterialAlbaranForm
from ..lector import apuntar, asignar_obra, lanzar_lectura, lectura_activada
from ..models import Albaran, buscar_texto, Categoria, LineaAlbaran, Material, Proyecto
from .comun import datos_menu, TIPOS, volver_a
from .listas import por_paginas
from .previa import pide_previa, previa


# Albaranes sin obra que se enseñan de una vez: cada uno lleva la lista de todos los trabajos abiertos
SIN_OBRA_A_LA_VEZ = 10


@permission_required('gestion.view_albaran')
def albaran_ver(request, pk):
    # Abre el PDF o la foto en el navegador. Pasa por esta vista (y no por una URL pública de /media/)
    # para que solo lo vean usuarios con sesión iniciada
    albaran = get_object_or_404(Albaran, pk=pk)
    try:
        archivo = albaran.archivo.open('rb')
    except FileNotFoundError:
        raise Http404('El archivo de este albarán ya no está en el servidor')
    # Las fotos HEIC no se ven en el navegador: se descargan
    return FileResponse(archivo, content_type=albaran.tipo_mime(), filename=albaran.nombre_archivo(),
                        as_attachment=not albaran.se_ve_en_navegador())


@permission_required('gestion.delete_albaran')
def albaran_eliminar(request, pk):
    albaran = get_object_or_404(Albaran.objects.select_related('proyecto'), pk=pk)
    if request.method == 'POST':
        nombre = albaran.descripcion or albaran.nombre_archivo()
        # Los apuntes de material que salieron de este albarán se borran con él
        apuntes = [linea.consumo for linea in albaran.lineas.select_related('consumo') if linea.consumo]
        # Primero el PDF del disco y después la fila de la base de datos
        albaran.archivo.delete(save=False)
        albaran.delete()
        for apunte in apuntes:
            apunte.delete()
        texto = f' y sus {len(apuntes)} apuntes de material' if len(apuntes) > 1 else (' y su apunte de material' if apuntes else '')
        messages.success(request, f'{albaran.get_tipo_display()} «{nombre}»{texto} {"eliminada" if albaran.tipo == "FOT" else "eliminado"}.')
    return volver_al_albaran(request, albaran)


@permission_required('gestion.change_albaran')
def lista_albaranes(request):
    # Apartado Albaranes de Oficina: los proyectos que tienen albaranes, separados por tipo
    secciones = dict(TIPOS)
    secciones['urgencias'] = {'codigo': 'URG', 'titulo': 'Urgencias'}
    seccion = request.GET.get('tipo', 'obras')
    if seccion not in secciones:
        seccion = 'obras'

    # Cuántos albaranes hay en cada apartado. order_by() vacío: si no, el ordering del Meta rompe el GROUP BY
    conteo = {}
    for fila in Albaran.objects.values('proyecto__tipo').annotate(n=Count('id')).order_by():
        conteo[fila['proyecto__tipo']] = fila['n']
    pestanas = []
    for slug, datos in secciones.items():
        n = conteo.get(datos['codigo'], 0)
        # Urgencias e Ingeniería solo salen si tienen alguno
        if slug not in ('urgencias', 'ingenieria') or n or seccion == 'urgencias':
            pestanas.append({'slug': slug, 'titulo': datos['titulo'], 'n': n})

    proyectos = (Proyecto.objects.filter(tipo=secciones[seccion]['codigo'])
                 .annotate(num_albaranes=Count('albaranes'), ultimo_albaran=Max('albaranes__fecha'))
                 .filter(num_albaranes__gt=0)
                 .order_by('-ultimo_albaran'))
    busqueda = request.GET.get('q', '').strip()
    if busqueda:
        proyectos = buscar_texto(proyectos, busqueda, 'nombre', 'cliente')
    if pide_previa(request):
        return previa(proyectos, lambda p: (
            p.nombre, [p.cliente, f'{p.num_albaranes} {"archivo" if p.num_albaranes == 1 else "archivos"}'],
            reverse('detalle_proyecto', args=[p.pk]) + '#albaranes'))

    hoy = date.today()
    # Los que llegaron de OneDrive y Claude no supo de qué obra son
    sin_obra = (Albaran.objects.filter(proyecto__isnull=True).select_related('subido_por')
                .prefetch_related('lineas__material'))
    paginas = por_paginas(request, proyectos, por_pagina=25)
    return render(request, 'gestion/albaranes.html', {
        'sin_obra': sin_obra[:SIN_OBRA_A_LA_VEZ],
        'num_sin_obra': sin_obra.count(),
        'trabajos_abiertos': agrupar_por_tipo(Proyecto.objects.filter(estado='PRO').exclude(tipo='ING').order_by('nombre')) if sin_obra.exists() else [],
        'proyectos': paginas['pagina'].object_list,
        'pestanas': pestanas,
        'tipo_actual': seccion,
        'titulo_tipo': secciones[seccion]['titulo'],
        'busqueda': busqueda,
        'total_albaranes': sum(conteo.values()),
        'albaranes_mes': Albaran.objects.filter(fecha__year=hoy.year, fecha__month=hoy.month).count(),
        'nav_tipos': datos_menu(),
        'seccion': 'albaranes',
    } | paginas)


def volver_al_albaran(request, albaran):
    # A la ficha de su trabajo o, si aún no tiene obra, a la lista de albaranes sin obra
    if not albaran.proyecto_id:
        return volver_a(request, reverse('lista_albaranes') + '#sin-obra')
    return volver_a(request, reverse('detalle_proyecto', args=[albaran.proyecto_id]) + '#albaranes')


@permission_required('gestion.change_albaran')
def albaran_leer(request, pk):
    # Vuelve a leer el albarán (si falló o se ha añadido material al catálogo). Las líneas ya apuntadas se quedan
    albaran = get_object_or_404(Albaran, pk=pk)
    if request.method == 'POST':
        if not lectura_activada():
            messages.error(request, 'La lectura automática de albaranes no está activada.')
        elif albaran.tipo != 'ALB':
            messages.error(request, 'Solo se leen los albaranes.')
        else:
            lanzar_lectura(albaran)
            messages.success(request, 'Leyendo el albarán. Recarga la página en unos segundos.')
    return volver_al_albaran(request, albaran)


def responder_linea(request, linea, texto, error=False, otras=(), **datos):
    """Respuesta de los botones de una línea por revisar. Si la pide lineas_albaran.js, en JSON y con las líneas
    que han cambiado ya pintadas (no se recarga la página); si no, el mensaje y vuelta al albarán."""
    if request.headers.get('X-Requested-With') == 'fetch':
        lineas = [] if error else [
            {'id': cambiada.pk, 'html': render_to_string('gestion/linea_albaran.html', {'linea': cambiada, 'albaran': cambiada.albaran}, request)}
            for cambiada in [linea, *otras]]
        return JsonResponse({'ok': not error, 'mensaje': texto, 'lineas': lineas, **datos})
    if error:
        messages.error(request, texto)
    else:
        messages.success(request, texto)
    return volver_al_albaran(request, linea.albaran)


@permission_required('gestion.change_albaran')
def linea_albaran_apuntar(request, pk):
    # Oficina elige el material de una línea que no se había reconocido y se apunta
    linea = get_object_or_404(LineaAlbaran.objects.select_related('albaran__proyecto'), pk=pk, estado='REV')
    if request.method != 'POST':
        return volver_al_albaran(request, linea.albaran)
    elegido = request.POST.get('material', '')
    material = Material.objects.exclude(unidad='H').filter(pk=elegido).first() if elegido.isdigit() else None
    if not linea.albaran.proyecto_id:
        return responder_linea(request, linea, 'Primero di de qué obra es el albarán.', error=True)
    if not material:
        return responder_linea(request, linea, 'Elige el material del catálogo.', error=True)
    linea.material = material
    linea.consumo = apuntar(linea)
    linea.estado = 'APU'
    linea.save()
    # Vale también para las líneas iguales de las demás obras, y se recuerda para los próximos albaranes
    iguales = clasificador.resolver_iguales(linea, material)
    return responder_linea(request, linea, f'Apuntado: {linea.consumo.cantidad_texto()} de {material.nombre}.', apuntado=True,
                           otras=[otra for otra in iguales if otra.albaran.proyecto_id == linea.albaran.proyecto_id])


def mismo_texto(texto):
    # Para comparar líneas sin que importen las mayúsculas ni los espacios de más
    return ' '.join(texto.split()).lower()


@permission_required(['gestion.change_albaran', 'gestion.add_material'])
def linea_albaran_crear_material(request, pk):
    # La línea no está en el catálogo: se guarda en Materiales con su nombre, familia y precio por unidad.
    # La cantidad del albarán no se guarda: ni en el almacén ni apuntada en la obra. La línea sigue por revisar,
    # con el material ya elegido, por si además se quiere apuntar
    linea = get_object_or_404(LineaAlbaran.objects.select_related('albaran__proyecto'), pk=pk, estado='REV')
    if request.method != 'POST':
        return volver_al_albaran(request, linea.albaran)
    # Sin JavaScript solo llega el botón: el nombre y el precio del albarán, en la familia Otros
    datos = request.POST if 'nombre' in request.POST else {
        'nombre': ' '.join(linea.texto.split())[:100], 'precio': linea.precio or 0,
        'categoria': Categoria.objects.get_or_create(codigo='OTR', defaults={'nombre': 'Otros'})[0].pk}
    material = Material.objects.exclude(unidad='H').filter(nombre__iexact=' '.join(datos['nombre'].split())).first()
    if material:
        texto = f'«{material.nombre}» ya estaba en Materiales: se ha usado ese.'
    else:
        formulario = MaterialAlbaranForm(datos)
        if not formulario.is_valid():
            return responder_linea(request, linea, ' '.join(e for errores in formulario.errors.values() for e in errores), error=True)
        material = formulario.save()
        texto = f'«{material.nombre}» guardado en Materiales ({material.categoria.nombre}).'
    # El mismo material repetido en otros albaranes de la obra: se guarda una vez y vale para todas sus líneas
    iguales = [otra for otra in LineaAlbaran.objects.select_related('albaran__proyecto')
               .filter(albaran__proyecto=linea.albaran.proyecto_id, estado='REV', material__isnull=True).exclude(pk=linea.pk)
               if linea.albaran.proyecto_id and mismo_texto(otra.texto) == mismo_texto(linea.texto)]
    for cambiada in [linea, *iguales]:
        cambiada.material = material
        cambiada.save(update_fields=['material'])
    clasificador.resolver_iguales(linea, material)
    return responder_linea(request, linea, texto, otras=iguales,
                           material={'id': material.pk, 'nombre': material.nombre, 'familia': material.categoria.nombre})


@permission_required('gestion.change_albaran')
def linea_albaran_descartar(request, pk):
    # Una línea que no es material de la obra (portes, algo devuelto...): no se apunta
    linea = get_object_or_404(LineaAlbaran.objects.select_related('albaran'), pk=pk, estado='REV')
    if request.method != 'POST':
        return volver_al_albaran(request, linea.albaran)
    linea.estado = 'DES'
    linea.save(update_fields=['estado'])
    return responder_linea(request, linea, f'Línea «{linea.texto}» descartada.')


@permission_required('gestion.change_albaran')
def albaran_asignar(request, pk):
    # Un albarán que llegó de OneDrive sin obra: Oficina elige el trabajo y se apunta su material
    albaran = get_object_or_404(Albaran, pk=pk, proyecto__isnull=True)
    if request.method == 'POST':
        proyecto = Proyecto.objects.filter(pk=request.POST.get('proyecto') or None).first()
        if not proyecto:
            messages.error(request, 'Elige el trabajo.')
            return volver_al_albaran(request, albaran)
        apuntadas = asignar_obra(albaran, proyecto)
        aviso = f' Se han apuntado {apuntadas} líneas de material.' if apuntadas else ''
        messages.success(request, f'Albarán asignado a {proyecto.nombre}.{aviso}')
    return volver_al_albaran(request, albaran)
