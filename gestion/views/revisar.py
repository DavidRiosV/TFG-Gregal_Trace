"""Materiales por revisar (Oficina): lo que sale en los albaranes y no está en el catálogo, de todas las obras
en un solo sitio. Claude prepara la ficha (gestion/clasificador.py) y aquí se aprueba, se corrige o se descarta."""
import json

from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Prefetch
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .. import clasificador
from ..forms import MaterialForm
from ..models import Categoria, LineaAlbaran, Material, ParRepetido, PropuestaMaterial, Tipo, TrabajoClaude
from .api import api
from .comun import datos_menu, proveedores_existentes

__all__ = ['materiales_por_revisar', 'preparar_materiales', 'propuestas_guardar', 'propuesta_resolver', 'lineas_apuntar',
           'linea_no_es', 'buscar_repetidos', 'repetido_resolver', 'api_materiales_dudosos']

PERMISOS = ['gestion.change_albaran', 'gestion.add_material']
DUDOSOS_POR_PAGINA = 20
NUEVOS_POR_PAGINA = 50
# Las que se enseñan de una vez para apuntar (Django no acepta formularios de más de 1.000 campos)
LISTAS_A_LA_VEZ = 400


def volver(ancla='', request=None):
    # Los botones de Claude también están en su panel: se vuelve a donde se ha pulsado
    if request and request.POST.get('volver') == 'panel':
        return redirect(reverse('panel') + '#tareas')
    return redirect(reverse('materiales_por_revisar') + ancla)


def con_sus_lineas(propuestas):
    lineas = (LineaAlbaran.objects.filter(estado='REV', material__isnull=True)
              .select_related('albaran__proyecto').order_by('-pk'))
    return (propuestas.select_related('categoria', 'tipo')
            .prefetch_related('candidatos', Prefetch('lineas', queryset=lineas, to_attr='pendientes')))


def completar(propuestas):
    """Lo que enseña cada ficha: en qué obras sale y con qué textos."""
    for propuesta in propuestas:
        obras = {}
        for linea in propuesta.pendientes:
            nombre = linea.albaran.proyecto.nombre if linea.albaran.proyecto_id else 'Sin obra'
            obras.setdefault(nombre, linea.albaran_id)
        propuesta.obras = [{'nombre': nombre, 'albaran': albaran} for nombre, albaran in obras.items()]
        propuesta.textos = sorted({linea.texto for linea in propuesta.pendientes})
        propuesta.cantidad = sum(linea.cantidad for linea in propuesta.pendientes)
        propuesta.albaran = propuesta.pendientes[0].albaran if propuesta.pendientes else None
    return propuestas


def lineas_listas():
    # Las que ya tienen material y solo falta apuntarlas en su obra
    return LineaAlbaran.objects.filter(estado='REV', material__isnull=False, albaran__proyecto__isnull=False)


def repetidos_pendientes():
    return ParRepetido.objects.filter(descartado=False)


def avisos_revisar(usuario):
    """Lo que hay por revisar, para el inicio de Oficina: solo los apartados que tienen algo."""
    if not usuario.has_perms(PERMISOS):
        return []
    propuestas = clasificador.propuestas_pendientes()
    avisos = [
        ('dudosos', 'Dudosos', 'Claude no está seguro: elige tú', propuestas.filter(decision='DUD')),
        ('nuevos', 'Nuevos', 'Con la ficha rellena, a falta de guardarlos', propuestas.filter(decision='NUE')),
        ('listas', 'Listas para apuntar', 'Ya tienen material y falta apuntarlas en su obra', lineas_listas()),
        ('repetidos', 'Posibles repetidos', 'Parecen el mismo material con otro nombre', repetidos_pendientes()),
        ('sin-preparar', 'Sin preparar', 'Líneas de albarán que Claude aún no ha mirado', clasificador.lineas_sin_preparar()),
    ]
    avisos = [{'ancla': ancla, 'titulo': titulo, 'detalle': detalle, 'total': consulta.count()}
              for ancla, titulo, detalle, consulta in avisos]
    return [aviso for aviso in avisos if aviso['total']]


@permission_required(PERMISOS)
def materiales_por_revisar(request):
    pendientes = clasificador.propuestas_pendientes()
    # Desde una línea de una obra se llega a su ficha: ?propuesta=12
    una = request.GET.get('propuesta', '')
    una = una if una.isdigit() else ''
    if una:
        pendientes = pendientes.filter(pk=una)
    dudosos = Paginator(con_sus_lineas(pendientes.filter(decision='DUD')), DUDOSOS_POR_PAGINA).get_page(request.GET.get('dudosos'))
    nuevos = Paginator(con_sus_lineas(pendientes.filter(decision='NUE')), NUEVOS_POR_PAGINA).get_page(request.GET.get('nuevos'))
    completar(dudosos.object_list)
    completar(nuevos.object_list)

    # Las listas para apuntar, por obra
    listas = (lineas_listas().select_related('material', 'albaran__proyecto')
              .order_by('albaran__proyecto__nombre', 'albaran', 'pk'))
    obras = []
    for linea in ([] if una else listas[:LISTAS_A_LA_VEZ]):
        if not obras or obras[-1]['proyecto'] != linea.albaran.proyecto:
            obras.append({'proyecto': linea.albaran.proyecto, 'lineas': [], 'total': 0})
        obras[-1]['lineas'].append(linea)
        obras[-1]['total'] += linea.importe()

    return render(request, 'gestion/materiales_revisar.html', {
        'una': una,
        'dudosos': dudosos,
        'nuevos': nuevos,
        'obras': obras,
        'num_listas': listas.count(),
        'repetidos': [] if una else (repetidos_pendientes()
                                     .select_related('uno__categoria', 'uno__tipo', 'otro__categoria', 'otro__tipo')),
        'sin_preparar': clasificador.lineas_sin_preparar().count(),
        'claude_activo': clasificador.activado(),
        'preparando': clasificador.en_marcha('PRE'),
        'buscando': clasificador.en_marcha('REP'),
        'ultimo': TrabajoClaude.objects.exclude(estado='PEN').first(),
        'familias': Categoria.objects.exclude(pk='MOB'),
        'tipos': Tipo.objects.exclude(categoria='MOB').select_related('categoria').order_by('categoria__orden', 'nombre'),
        'unidades': [u for u in Material.UNIDADES if u[0] != 'H'],
        'clases': Material.CLASES,
        'catalogo': Material.objects.exclude(unidad='H').order_by('nombre').values_list('nombre', flat=True) if dudosos else [],
        'proveedores': proveedores_existentes(),
        'nav_tipos': datos_menu(),
        'seccion': 'por_revisar',
    })


@permission_required(PERMISOS)
@require_POST
def preparar_materiales(request):
    # Con «limite» prepara solo unos pocos materiales, para ver cómo sale y cuánto cuesta antes de hacer el resto
    limite = request.POST.get('limite', '')
    if not clasificador.activado():
        messages.error(request, 'Claude no está activado en el servidor.')
    elif clasificador.lanzar('PRE', int(limite) if limite.isdigit() else None):
        messages.success(request, 'Claude está preparando los materiales. Recarga la página en un minuto.')
    else:
        messages.info(request, 'Claude ya los está preparando. Recarga la página en un minuto.')
    return volver(request=request)


@permission_required(PERMISOS)
@require_POST
def propuestas_guardar(request):
    """Aprueba las fichas marcadas: crea los materiales (con lo que se haya corregido) y se los pone a sus líneas."""
    marcadas = [pk for pk in request.POST.getlist('propuesta') if pk.isdigit()]
    creados = usados = 0
    for propuesta in clasificador.propuestas_pendientes().filter(pk__in=marcadas, decision='NUE'):
        prefijo = f'p{propuesta.pk}'
        nombre = ' '.join(request.POST.get(f'{prefijo}-nombre', '').split())
        with transaction.atomic():
            material = Material.objects.exclude(unidad='H').filter(nombre__iexact=nombre).first()
            if material:
                usados += 1
            else:
                formulario = MaterialForm(request.POST, prefix=prefijo)
                if not formulario.is_valid():
                    errores = ' '.join(e for lista in formulario.errors.values() for e in lista)
                    messages.error(request, f'«{nombre or propuesta.texto}» no se ha guardado: {errores}')
                    continue
                material = formulario.save()
                creados += 1
            clasificador.resolver(propuesta, material)
    if creados or usados:
        texto = f'{creados} materiales guardados en Materiales.' if creados != 1 else '1 material guardado en Materiales.'
        if usados:
            texto += f' {usados} ya estaban con ese nombre: se han usado los que había.'
        messages.success(request, texto + ' Sus líneas están en «Listas para apuntar».')
    elif not marcadas:
        messages.info(request, 'No has marcado ningún material.')
    return volver('#nuevos')


@permission_required(PERMISOS)
@require_POST
def propuesta_resolver(request, pk):
    """Lo que Oficina dice de un material dudoso: es uno del catálogo, es nuevo o no es un material."""
    propuesta = get_object_or_404(PropuestaMaterial, pk=pk)
    ancla = '#dudosos' if propuesta.decision == 'DUD' else '#nuevos'
    eleccion = request.POST.get('eleccion', '')
    catalogo = Material.objects.exclude(unidad='H')
    if eleccion == 'nuevo':
        propuesta.decision = 'NUE'
        propuesta.save(update_fields=['decision'])
        messages.success(request, f'«{propuesta.nombre}» está en «Nuevos»: revisa su ficha y guárdalo.')
        return volver(ancla)
    if eleccion == 'descartar':
        n = propuesta.lineas.filter(estado='REV', material__isnull=True).update(estado='DES')
        messages.success(request, f'«{propuesta.texto}» descartado ({n} línea{"s" if n != 1 else ""}).')
        return volver(ancla)
    if eleccion == 'otro':
        material = catalogo.filter(nombre__iexact=' '.join(request.POST.get('otro', '').split())).first()
    else:
        material = catalogo.filter(pk=eleccion).first() if eleccion.isdigit() else None
    if not material:
        messages.error(request, 'Elige un material de la lista.')
        return volver(ancla)
    n = clasificador.resolver(propuesta, material)
    messages.success(request, f'«{propuesta.texto}» es «{material.nombre}» ({n} línea{"s" if n != 1 else ""}). La próxima vez se reconocerá solo.')
    return volver(ancla)


@permission_required('gestion.change_albaran')
@require_POST
def lineas_apuntar(request):
    """Apunta en sus obras las líneas marcadas que ya tienen material."""
    marcadas = [pk for pk in request.POST.getlist('linea') if pk.isdigit()]
    with transaction.atomic():
        lineas = list(LineaAlbaran.objects.select_for_update(of=('self',))
                      .select_related('material', 'albaran__proyecto', 'albaran__subido_por')
                      .filter(pk__in=marcadas, estado='REV', material__isnull=False, albaran__proyecto__isnull=False))
        for linea in lineas:
            linea.consumo = clasificador.apuntar(linea)
            linea.estado = 'APU'
            linea.save(update_fields=['consumo', 'estado'])
    messages.success(request, f'{len(lineas)} línea{"s apuntadas" if len(lineas) != 1 else " apuntada"} en su obra.')
    return volver('#listas')


@permission_required('gestion.change_albaran')
@require_POST
def linea_no_es(request, pk):
    linea = get_object_or_404(LineaAlbaran.objects.select_related('material__categoria', 'material__tipo'), pk=pk,
                              estado='REV', material__isnull=False)
    clasificador.no_es(linea)
    messages.success(request, f'«{linea.texto}» ha vuelto a «Dudosos».')
    return volver('#listas')


@permission_required(PERMISOS)
@require_POST
def buscar_repetidos(request):
    if not clasificador.activado():
        messages.error(request, 'Claude no está activado en el servidor.')
    elif clasificador.lanzar('REP'):
        messages.success(request, 'Claude está buscando materiales repetidos. Recarga la página en un par de minutos.')
    else:
        messages.info(request, 'Claude ya los está buscando. Recarga la página en un par de minutos.')
    return volver('#repetidos', request)


@permission_required(['gestion.change_material', 'gestion.delete_material'])
@require_POST
def repetido_resolver(request, pk):
    """Une los dos materiales (en «queda») o recuerda que son distintos."""
    par = get_object_or_404(ParRepetido.objects.select_related('uno', 'otro'), pk=pk)
    elegido = request.POST.get('queda', '')
    if elegido == 'no':
        par.descartado = True
        par.save(update_fields=['descartado'])
        messages.success(request, 'De acuerdo, son distintos. No volverán a salir.')
    elif elegido in (str(par.uno_id), str(par.otro_id)):
        queda, sobra = (par.uno, par.otro) if elegido == str(par.uno_id) else (par.otro, par.uno)
        if queda.unidad != sobra.unidad:
            messages.error(request, f'No se pueden unir: «{queda.nombre}» va por {queda.get_unidad_display().lower()} y '
                                    f'«{sobra.nombre}» por {sobra.get_unidad_display().lower()}. Cambia antes la unidad en Materiales.')
        else:
            clasificador.unir(queda, sobra)
            messages.success(request, f'Unidos en «{queda.nombre}».')
    return volver('#repetidos')


@api
def api_materiales_dudosos(request):
    """n8n lo llama cada hora para avisar por correo. Sin cuerpo, devuelve los dudosos de los que aún no se ha
    avisado; con {"avisados": [ids]}, los marca (después de mandar el correo, para que no se pierda ninguno)."""
    try:
        datos = json.loads(request.body or b'{}')
        avisados = datos.get('avisados')
        if avisados is not None:
            avisados = [int(pk) for pk in avisados]
    except (ValueError, TypeError, AttributeError):
        return JsonResponse({'error': 'El cuerpo tiene que ser {"avisados": [ids]}'}, status=400)
    if avisados is not None:
        n = PropuestaMaterial.objects.filter(pk__in=avisados, avisada__isnull=True).update(avisada=timezone.now())
        return JsonResponse({'avisados': n})

    pendientes = clasificador.propuestas_pendientes()
    dudosos = completar(list(con_sus_lineas(pendientes.filter(decision='DUD', avisada__isnull=True))))
    return JsonResponse({
        'dudosos': len(dudosos),
        'nuevos': pendientes.filter(decision='NUE').count(),
        'ids': [p.pk for p in dudosos],
        'enlace': request.build_absolute_uri(reverse('materiales_por_revisar')),
        'materiales': [{'texto': p.texto, 'motivo': p.motivo, 'obras': [o['nombre'] for o in p.obras],
                        'parecidos': [c.nombre for c in p.candidatos.all()]} for p in dudosos],
    })
