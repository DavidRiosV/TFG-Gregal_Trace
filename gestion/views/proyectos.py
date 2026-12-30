"""Trabajos: listados, crear, editar, eliminar, terminar y urgencias."""
from datetime import date
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.core.paginator import Paginator
from django.db.models import F, Min, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from ..forms import ProyectoForm, UrgenciaForm
from ..models import buscar_texto, Cita, Proyecto
from .comun import clientes_existentes, datos_menu, slug_del_tipo, TIPOS, volver_a
from .listas import url_cambiando
from .orden_trabajos import ordenar_trabajos, poner_importes
from .previa import fila_trabajo, pide_previa, previa

ESTADOS = [('PRE', 'Presupuestados'), ('PRO', 'En proceso'), ('TER', 'Terminados'), ('REC', 'Rechazados'), ('todos', 'Todos')]
SOLO_OFICINA = ('PRE', 'REC')   # a los operarios no les salen: ahí no hay nada que apuntar


def buscar_trabajos(proyectos, busqueda):
    # El texto en el nombre, el cliente O la descripción
    return buscar_texto(proyectos, busqueda, 'nombre', 'cliente', 'descripcion')


@permission_required('gestion.view_proyecto')
def lista_proyectos(request, tipo):
    datos_tipo = TIPOS[tipo]
    proyectos = Proyecto.objects.filter(tipo=datos_tipo['codigo'])

    # Filtro por estado: en proceso (por defecto), presupuestados, terminados, rechazados o todos
    estados = ESTADOS
    if not request.user.has_perm('gestion.change_proyecto'):
        estados = [e for e in ESTADOS if e[0] not in SOLO_OFICINA]
        proyectos = proyectos.exclude(estado__in=SOLO_OFICINA)
    estado = request.GET.get('estado', 'PRO')
    if estado not in dict(estados):
        estado = 'PRO'
    if estado != 'todos':
        proyectos = proyectos.filter(estado=estado)

    # Próxima cita de cada proyecto: la primera de hoy en adelante (las pasadas no cuentan)
    hoy = date.today()
    proyectos = proyectos.annotate(proxima_cita=Min('citas__fecha', filter=Q(citas__fecha__gte=hoy)))

    if estado == 'TER':
        # Terminados: el último que se terminó, primero
        proyectos = proyectos.order_by('-fecha_fin', '-id')
    else:
        # En proceso: primero el que tiene la cita más cercana; los que no tienen ninguna, al final
        proyectos = proyectos.order_by(F('proxima_cita').asc(nulls_last=True), '-fecha_inicio', '-id')

    busqueda = request.GET.get('q', '').strip()
    if busqueda:
        proyectos = buscar_trabajos(proyectos, busqueda)
    if pide_previa(request):
        return previa(proyectos, fila_trabajo)

    # Presupuestados: cuánto suma lo que está en estudio (solo Oficina ve importes)
    en_estudio = None
    if estado == 'PRE' and request.user.has_perm('gestion.change_material'):
        en_estudio = proyectos.aggregate(total=Sum('presupuesto'))['total']

    # De entrada, por número de menor a mayor (los que no tienen, al final). Se ordenan todos, no solo los de la página
    proyectos, orden = ordenar_trabajos(request, proyectos, de_entrada='numero', tambien='fin' if estado == 'TER' else 'cita')

    # De 25 en 25: con muchos trabajos la página no se hace eterna
    pagina = Paginator(proyectos, 25).get_page(request.GET.get('pagina'))
    parametros = {'estado': estado}
    if busqueda:
        parametros['q'] = busqueda
    if request.GET.get('orden'):
        parametros['orden'] = orden['orden_actual']

    # La próxima cita completa (con hora y motivo) de cada proyecto de la página, en una sola consulta
    proyectos = list(pagina)
    siguientes = {}
    for cita in Cita.objects.filter(proyecto__in=proyectos, fecha__gte=hoy).order_by('fecha', 'hora', 'id'):
        siguientes.setdefault(cita.proyecto_id, cita)
    for proyecto in proyectos:
        proyecto.siguiente_cita = siguientes.get(proyecto.pk)

    # Ingresos, gastos y margen de los de la página (si no se han calculado ya para ordenar).
    # Solo Oficina: los operarios no ven importes
    if request.user.has_perm('gestion.change_material') and not all(hasattr(p, 'economia') for p in proyectos):
        poner_importes(proyectos)

    return render(request, 'gestion/lista_proyectos.html', {
        'proyectos': proyectos,
        'pagina': pagina,
        'base_paginas': '?' + urlencode(parametros) + '&pagina=',
        'titulo': datos_tipo['titulo'],
        'nuevo': datos_tipo['nuevo'],
        'slug': tipo,
        'busqueda': busqueda,
        'estado_actual': estado,
        'botones_estado': [{'texto': texto, 'activa': estado == codigo,
                            'url': url_cambiando(request, estado=codigo, pagina='')} for codigo, texto in estados],
        'en_estudio': en_estudio,
        'seccion': tipo,
        'nav_tipos': datos_menu(),
    } | orden)


@permission_required('gestion.add_proyecto')
@permission_required('gestion.change_proyecto')
def proyecto_crear(request, tipo):
    datos_tipo = TIPOS[tipo]

    if request.method == 'POST':
        formulario = ProyectoForm(request.POST, nuevo=True, tipo=datos_tipo['codigo'])
        if formulario.is_valid():
            # commit=False: crea el objeto sin guardarlo para poder rellenar el tipo y quién lo creó
            proyecto = formulario.save(commit=False)
            proyecto.tipo = datos_tipo['codigo']
            proyecto.creado_por = request.user
            proyecto.save()
            messages.success(request, f'«{proyecto.nombre}» creado en {proyecto.get_tipo_display()}.')
            return redirect('detalle_proyecto', pk=proyecto.pk)
    else:
        # El tipo lo marca el listado desde el que se crea, y también si es un presupuesto
        formulario = ProyectoForm(nuevo=True, tipo=datos_tipo['codigo'], initial={'estado': 'PRE' if request.GET.get('estado') == 'PRE' else 'PRO'})

    return render(request, 'gestion/proyecto_form.html', {
        'formulario': formulario,
        'titulo': datos_tipo['nuevo'],
        'slug_volver': tipo,
        'texto_volver': datos_tipo['titulo'],
        'clientes': clientes_existentes(),
        'nav_tipos': datos_menu(),
        'seccion': tipo,
    })


@permission_required('gestion.change_proyecto')
def proyecto_editar(request, pk):
    proyecto = get_object_or_404(Proyecto, pk=pk)

    if request.method == 'POST':
        # Mismo formulario que crear, pero con instance: modifica este proyecto en vez de crear otro
        formulario = ProyectoForm(request.POST, instance=proyecto)
        if formulario.is_valid():
            formulario.save()
            messages.success(request, f'«{proyecto.nombre}» actualizado.')
            return redirect('detalle_proyecto', pk=proyecto.pk)
    else:
        formulario = ProyectoForm(instance=proyecto)

    slug = slug_del_tipo(proyecto)
    return render(request, 'gestion/proyecto_form.html', {
        'formulario': formulario,
        'proyecto': proyecto,
        'titulo': f'Editar «{proyecto.nombre}»',
        'slug_volver': slug,
        'texto_volver': proyecto.get_tipo_display(),
        'clientes': clientes_existentes(),
        'nav_tipos': datos_menu(),
        'seccion': slug or 'urgencias',
    })


@permission_required('gestion.delete_proyecto')
def proyecto_eliminar(request, pk):
    proyecto = get_object_or_404(Proyecto, pk=pk)
    # Solo se elimina desde el formulario (POST); si llega por un enlace (GET) vuelve al detalle
    if request.method != 'POST':
        return redirect('detalle_proyecto', pk=proyecto.pk)

    slug = slug_del_tipo(proyecto)
    nombre = proyecto.nombre
    # Si era el último proyecto abierto, se quita de la sesión para que no quede un enlace roto
    if 'ultimo_proyecto' in request.session and request.session['ultimo_proyecto'] == proyecto.pk:
        del request.session['ultimo_proyecto']
        del request.session['ultimo_nombre']
    # Los PDF de sus albaranes se borran del disco; las filas, con on_delete=CASCADE
    for albaran in proyecto.albaranes.all():
        albaran.archivo.delete(save=False)
    # Borra también sus apuntes, notas, citas y albaranes (on_delete=CASCADE)
    proyecto.delete()
    messages.success(request, f'«{nombre}» eliminado.')

    if slug:
        return volver_a(request, reverse('lista_proyectos', args=[slug]))
    # Si no tiene apartado es que era una urgencia
    return redirect('urgencias')


@permission_required('gestion.change_proyecto')
def cambiar_estado(request, pk):
    proyecto = get_object_or_404(Proyecto, pk=pk)
    # Solo cambia si llega por POST (desde el botón); por un enlace (GET) no hace nada
    if request.method == 'POST':
        # Cada botón manda a qué estado pasa. Sin él, el paso normal: terminar o volver a ponerlo en proceso
        nuevo = request.POST.get('estado') or proyecto.PASOS[proyecto.estado][0]
        if nuevo not in proyecto.PASOS[proyecto.estado]:
            messages.error(request, f'Un trabajo {proyecto.get_estado_display().lower()} no puede pasar a ese estado.')
        elif nuevo == 'REC':
            proyecto.estado = 'REC'
            messages.success(request, f'«{proyecto.nombre}» marcado como rechazado.')
        elif nuevo == 'PRE':
            proyecto.estado = 'PRE'
            messages.success(request, f'«{proyecto.nombre}» vuelve a estar presupuestado.')
        elif proyecto.estado == 'PRE':
            # Aceptado: empieza hoy (la fecha que tenía era la del presupuesto)
            proyecto.estado = 'PRO'
            proyecto.fecha_inicio = date.today()
            messages.success(request, f'«{proyecto.nombre}» aceptado: ya está en proceso, con inicio hoy. Si empieza otro día, cámbialo en «Editar datos».')
        elif proyecto.estado == 'TER':
            proyecto.estado = 'PRO'
            proyecto.fecha_fin = None
            messages.success(request, f'«{proyecto.nombre}» vuelve a estar en proceso.')
        else:
            proyecto.estado = 'TER'
            proyecto.fecha_fin = date.today()
            # Una urgencia terminada pasa al tipo que se eligió al abrirla, con todos sus apuntes
            if proyecto.tipo == 'URG' and proyecto.tipo_destino:
                proyecto.tipo = proyecto.tipo_destino
                proyecto.save()
                messages.success(request, f'Urgencia terminada. Ya está en {proyecto.get_tipo_display()}, con todos sus apuntes.')
                # Se lleva a Oficina al listado donde ha quedado, con el filtro Terminados
                return redirect(reverse('lista_proyectos', args=[slug_del_tipo(proyecto)]) + '?estado=TER')
            messages.success(request, f'«{proyecto.nombre}» marcado como terminado.')
        proyecto.save()
    return redirect('detalle_proyecto', pk=proyecto.pk)


@permission_required('gestion.add_proyecto')
def urgencias(request):
    if request.method == 'POST':
        formulario = UrgenciaForm(request.POST)
        if formulario.is_valid():
            urgencia = formulario.save(commit=False)
            # El tipo y el autor no salen en el formulario: los pone la vista
            urgencia.tipo = 'URG'
            urgencia.creado_por = request.user
            urgencia.save()
            messages.success(request, f'Urgencia «{urgencia.nombre}» creada.')
            return redirect('urgencias')
    else:
        formulario = UrgenciaForm()

    abiertas = Proyecto.objects.filter(tipo='URG', estado='PRO').select_related('creado_por').order_by('-fecha_inicio', '-id')
    total = abiertas.count()
    busqueda = request.GET.get('q', '').strip()
    if busqueda:
        abiertas = buscar_trabajos(abiertas, busqueda)
    if pide_previa(request):
        return previa(abiertas, fila_trabajo)
    abiertas, orden = ordenar_trabajos(request, abiertas, de_entrada='-inicio')
    if request.user.has_perm('gestion.change_material') and not all(hasattr(p, 'economia') for p in abiertas):
        poner_importes(abiertas)

    return render(request, 'gestion/urgencias.html', {
        'formulario': formulario,
        'proyectos': abiertas,
        'total': total,
        'busqueda': busqueda,
        'clientes': clientes_existentes(),
        'nav_tipos': datos_menu(),
        'seccion': 'urgencias',
    } | orden)
