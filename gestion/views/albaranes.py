"""Albaranes y fotos de la obra: verlos, borrarlos y el listado de Oficina."""
from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.db.models import Count, Max, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from ..lector import apuntar, asignar_obra, lanzar_lectura, lectura_activada
from ..models import Albaran, Categoria, LineaAlbaran, Material, Proyecto
from .comun import datos_menu, TIPOS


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
        messages.success(request, f'Albarán «{nombre}»{texto} eliminado.')
    return volver_al_albaran(albaran)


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
        # Urgencias solo sale si tiene alguno
        if slug != 'urgencias' or n or seccion == 'urgencias':
            pestanas.append({'slug': slug, 'titulo': datos['titulo'], 'n': n})

    proyectos = (Proyecto.objects.filter(tipo=secciones[seccion]['codigo'])
                 .annotate(num_albaranes=Count('albaranes'), ultimo_albaran=Max('albaranes__fecha'))
                 .filter(num_albaranes__gt=0)
                 .order_by('-ultimo_albaran'))
    busqueda = request.GET.get('q', '').strip()
    if busqueda:
        proyectos = proyectos.filter(Q(nombre__icontains=busqueda) | Q(cliente__icontains=busqueda))

    hoy = date.today()
    # Los que llegaron de OneDrive y Claude no supo de qué obra son
    sin_obra = (Albaran.objects.filter(proyecto__isnull=True).select_related('subido_por')
                .prefetch_related('lineas__material'))
    return render(request, 'gestion/albaranes.html', {
        'sin_obra': sin_obra,
        'trabajos_abiertos': Proyecto.objects.filter(estado='PRO').order_by('tipo', 'nombre') if sin_obra else [],
        'proyectos': proyectos,
        'pestanas': pestanas,
        'tipo_actual': seccion,
        'titulo_tipo': secciones[seccion]['titulo'],
        'busqueda': busqueda,
        'total_albaranes': sum(conteo.values()),
        'albaranes_mes': Albaran.objects.filter(fecha__year=hoy.year, fecha__month=hoy.month).count(),
        'nav_tipos': datos_menu(),
        'seccion': 'albaranes',
    })


def volver_al_albaran(albaran):
    # A la ficha de su trabajo o, si aún no tiene obra, a la lista de albaranes sin obra
    if not albaran.proyecto_id:
        return redirect(reverse('lista_albaranes') + '#sin-obra')
    return redirect(reverse('detalle_proyecto', args=[albaran.proyecto_id]) + '#albaranes')


@permission_required('gestion.change_albaran')
def albaran_leer(request, pk):
    # Vuelve a leer el albarán (si falló o se ha añadido material al catálogo). Las líneas ya apuntadas se quedan
    albaran = get_object_or_404(Albaran, pk=pk)
    if request.method == 'POST':
        if not lectura_activada():
            messages.error(request, 'La lectura automática de albaranes no está activada.')
        elif albaran.tipo != 'ALB':
            messages.error(request, 'Las fotos de la obra no se leen.')
        else:
            lanzar_lectura(albaran)
            messages.success(request, 'Leyendo el albarán. Recarga la página en unos segundos.')
    return volver_al_albaran(albaran)


@permission_required('gestion.change_albaran')
def linea_albaran_apuntar(request, pk):
    # Oficina elige el material de una línea que no se había reconocido y se apunta
    linea = get_object_or_404(LineaAlbaran.objects.select_related('albaran__proyecto'), pk=pk, estado='REV')
    if request.method == 'POST':
        material = Material.objects.exclude(unidad='H').filter(pk=request.POST.get('material') or None).first()
        if not linea.albaran.proyecto_id:
            messages.error(request, 'Primero di de qué obra es el albarán.')
        elif not material:
            messages.error(request, 'Elige el material del catálogo.')
        else:
            linea.material = material
            linea.consumo = apuntar(linea)
            linea.estado = 'APU'
            linea.save()
            messages.success(request, f'Apuntado: {linea.consumo.cantidad_texto()} de {material.nombre}.')
    return volver_al_albaran(linea.albaran)


@permission_required(['gestion.change_albaran', 'gestion.add_material'])
def linea_albaran_crear_material(request, pk):
    # La línea no está en el catálogo: se crea el material con el nombre y el precio del albarán y se apunta.
    # Desde ahora, cuando llegue otro albarán con ese material, se reconoce solo
    linea = get_object_or_404(LineaAlbaran.objects.select_related('albaran__proyecto'), pk=pk, estado='REV')
    if request.method == 'POST':
        nombre = ' '.join(linea.texto.split())[:100]
        material = Material.objects.filter(nombre__iexact=nombre).first()
        creado = material is None
        if creado:
            categoria, _ = Categoria.objects.get_or_create(codigo='OTR', defaults={'nombre': 'Otros'})
            material = Material.objects.create(nombre=nombre, categoria=categoria, unidad='UD', precio=linea.precio or 0)
        linea.material = material
        if linea.albaran.proyecto_id:
            linea.consumo = apuntar(linea)
            linea.estado = 'APU'
        linea.save()
        texto = f'«{material.nombre}» guardado en el catálogo (familia Otros, {material.precio} €). Revisa su familia y unidad en Materiales.' \
            if creado else f'«{material.nombre}» ya estaba en el catálogo: se ha usado ese.'
        messages.success(request, texto)
    return volver_al_albaran(linea.albaran)


@permission_required('gestion.change_albaran')
def linea_albaran_descartar(request, pk):
    # Una línea que no es material de la obra (portes, algo devuelto...): no se apunta
    linea = get_object_or_404(LineaAlbaran.objects.select_related('albaran'), pk=pk, estado='REV')
    if request.method == 'POST':
        linea.estado = 'DES'
        linea.save(update_fields=['estado'])
        messages.success(request, f'Línea «{linea.texto}» descartada.')
    return volver_al_albaran(linea.albaran)


@permission_required('gestion.change_albaran')
def albaran_asignar(request, pk):
    # Un albarán que llegó de OneDrive sin obra: Oficina elige el trabajo y se apunta su material
    albaran = get_object_or_404(Albaran, pk=pk, proyecto__isnull=True)
    if request.method == 'POST':
        proyecto = Proyecto.objects.filter(pk=request.POST.get('proyecto') or None).first()
        if not proyecto:
            messages.error(request, 'Elige el trabajo.')
            return volver_al_albaran(albaran)
        apuntadas = asignar_obra(albaran, proyecto)
        aviso = f' Se han apuntado {apuntadas} líneas de material.' if apuntadas else ''
        messages.success(request, f'Albarán asignado a {proyecto.nombre}.{aviso}')
    return volver_al_albaran(albaran)
