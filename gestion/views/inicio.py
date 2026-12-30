"""Página de inicio (Oficina y oficiales y peones) y buscador global (Ctrl+K)."""
from datetime import date, datetime, timedelta

from django.contrib.auth.decorators import permission_required
from django.db.models import Case, IntegerField, Max, Sum, When
from django.http import JsonResponse
from django.shortcuts import render
from django.urls import reverse

from ..models import Asignacion, buscar_materiales, buscar_texto, Cita, Consumo, horas_texto, Material, Proyecto, Usuario, Vehiculo
from ..economia import completar, con_importes
from ..tesoreria import compras, suma, ventas
from .comun import datos_menu
from .revisar import avisos_revisar
from .terminados import avisos_terminados
from .vehiculos import avisos_aceite, avisos_papeles


CERCA_DEL_PRESUPUESTO = 80   # % gastado a partir del que se avisa


def quienes(movimientos):
    """«Hotel Sol, Marta Pons y 2 más», sin repetir."""
    nombres = list(dict.fromkeys(m.quien for m in movimientos))
    return ', '.join(nombres[:2]) + (f' y {len(nombres) - 2} más' if len(nombres) > 2 else '')


def pide_atencion(hoy):
    """Lo de dinero que hay que mirar hoy: facturas sin cobrar ya vencidas, pagos atrasados o de los próximos
    7 días, y trabajos en proceso que se acercan a su presupuesto o ya lo han pasado."""
    vencidas = sorted((m for m in ventas(hoy) if m.atrasado), key=lambda m: m.vence)
    pagos = sorted((m for m in compras(hoy) if not m.pagado and m.vence and m.vence <= hoy + timedelta(days=7)), key=lambda m: m.vence)
    trabajos = []
    for p in con_importes(Proyecto.objects.filter(estado='PRO', presupuesto__gt=0)):
        gastado = completar(p).gastado
        usado = int(gastado * 100 / p.presupuesto)
        if usado >= CERCA_DEL_PRESUPUESTO:
            trabajos.append({'proyecto': p, 'usado': usado, 'gastado': gastado, 'pasado': max(gastado - p.presupuesto, 0)})
    trabajos.sort(key=lambda t: -t['usado'])
    return {
        'vencidas': {'n': len(vencidas), 'total': suma(vencidas), 'quienes': quienes(vencidas)},
        'pagos': {'n': len(pagos), 'total': suma(pagos), 'quienes': quienes(pagos), 'atrasados': sum(1 for m in pagos if m.atrasado)},
        'trabajos': trabajos[:5], 'trabajos_mas': len(trabajos) - 5,
        'algo': bool(vencidas or pagos or trabajos),
    }


@permission_required('gestion.view_proyecto')
def index(request):
    # Guarda en la sesión la hora en que entró por primera vez
    if not 'fecha_inicio' in request.session:
        request.session['fecha_inicio'] = datetime.now().strftime('%d/%m/%Y %H:%M')
    hoy = date.today()
    contexto = {
        'nav_tipos': datos_menu(),
        'seccion': 'inicio',
        'hoy': hoy,
        'urgencias_abiertas': Proyecto.objects.filter(tipo='URG', estado='PRO').count(),
        # Citas de hoy y de los próximos 7 días (las ven todos)
        'citas': Cita.objects.filter(fecha__range=(hoy, hoy + timedelta(days=7))).select_related('proyecto')[:8],
        # Vehículos a su cargo (de cualquier rol, también Oficina), con el último kilometraje y la próxima revisión
        'mis_vehiculos': [{'vehiculo': v, 'ultimo': v.ultimo_kilometraje(), 'proxima': v.proxima_revision(),
                           'aceite': v.estado_aceite(), 'papeles': v.avisos_papeles()}
                          for v in request.user.vehiculos.filter(activo=True)],
    }
    if request.user.has_perm('gestion.change_proyecto'):
        # Oficina: lo que hay que atender. Las próximas citas de dos semanas, agrupadas por día
        proximas = Cita.objects.filter(fecha__range=(hoy, hoy + timedelta(days=14))).select_related('proyecto')
        dias_citas = {}
        for cita in proximas:
            dias_citas.setdefault(cita.fecha, []).append(cita)
        contexto.update({
            'es_oficina': True,
            'atencion': pide_atencion(hoy) if request.user.has_perm('gestion.change_material') else None,
            # Vehículos a los que les toca o les falta poco para el cambio de aceite
            'avisos_aceite': avisos_aceite(Vehiculo.objects.all()) if request.user.has_perm('gestion.view_vehiculo') else [],
            # Vehículos con la ITV o el seguro caducados o que caducan en un mes
            'avisos_papeles': avisos_papeles(Vehiculo.objects.all()) if request.user.has_perm('gestion.view_vehiculo') else [],
            # Materiales de los albaranes que esperan una decisión
            'avisos_revisar': avisos_revisar(request.user),
            # Lo que han apuntado los operarios en trabajos ya terminados
            'avisos_terminados': avisos_terminados(),
            'en_proceso': Proyecto.objects.exclude(tipo='URG').filter(estado='PRO').count(),
            'presupuestados': Proyecto.objects.filter(estado='PRE').count(),
            'citas_hoy': sum(1 for cita in proximas if cita.fecha == hoy),
            'citas_semana': sum(1 for cita in proximas if cita.fecha <= hoy + timedelta(days=7)),
            'dias_citas': [{'fecha': fecha, 'citas': citas} for fecha, citas in dias_citas.items()],
        })
    else:
        # Oficial o peón: sus horas de hoy y de la semana y los trabajos donde ha apuntado hace poco
        lunes = hoy - timedelta(days=hoy.weekday())
        mias = Consumo.objects.filter(material__unidad='H', trabajador=request.user)
        recientes = (Proyecto.objects.filter(consumos__trabajador=request.user, estado='PRO')
                     .annotate(ultimo=Max('consumos__fecha')).order_by('-ultimo')[:5])
        contexto.update({
            'es_oficina': False,
            'horas_hoy_texto': horas_texto(mias.filter(fecha=hoy).aggregate(total=Sum('cantidad'))['total'] or 0),
            'horas_semana_texto': horas_texto(mias.filter(fecha__gte=lunes).aggregate(total=Sum('cantidad'))['total'] or 0),
            'trabajos_recientes': recientes,
            # Dónde le ha agendado Oficina hoy y los próximos 6 días
            'mi_semana': Asignacion.objects.filter(empleado=request.user, fecha__range=(hoy, hoy + timedelta(days=6)))
                                          .select_related('proyecto'),
        })
    return render(request, 'gestion/index.html', contexto)


# Buscador global (Ctrl+K): trabajos para todos; materiales y empleados, solo Oficina.
# Devuelve JSON, que main.js pinta en el cuadro de búsqueda
@permission_required('gestion.view_proyecto')
def buscar(request):
    texto = request.GET.get('q', '').strip()
    resultados = []
    if len(texto) >= 2:
        # Primero los que están en marcha
        lugar = Case(*[When(estado=e, then=n) for n, e in enumerate(Proyecto.ORDEN_ESTADOS)], output_field=IntegerField())
        proyectos = (buscar_texto(Proyecto.objects.all(), texto, 'nombre', 'cliente')
                     .order_by(lugar, '-fecha_inicio'))
        if not request.user.has_perm('gestion.change_proyecto'):
            proyectos = proyectos.exclude(estado__in=['PRE', 'REC'])
        proyectos = proyectos[:8]
        for proyecto in proyectos:
            resultados.append({
                'grupo': 'Trabajos',
                'titulo': proyecto.nombre,
                'detalle': ' · '.join(filter(None, [proyecto.get_tipo_display(), proyecto.cliente, proyecto.get_estado_display()])),
                'url': reverse('detalle_proyecto', args=[proyecto.pk]),
            })
        if request.user.has_perm('gestion.change_material'):
            for material in buscar_materiales(Material.objects.select_related('categoria'), texto)[:5]:
                resultados.append({
                    'grupo': 'Materiales',
                    'titulo': material.nombre,
                    'detalle': ' · '.join(filter(None, [material.categoria.nombre, material.proveedor])),
                    'url': reverse('material_editar', args=[material.pk]),
                })
        if request.user.has_perm('gestion.view_usuario'):
            empleados = buscar_texto(Usuario.objects.filter(rol__in=Usuario.ROLES_OPERARIO), texto,
                                     'first_name', 'last_name', 'username')[:5]
            for empleado in empleados:
                resultados.append({
                    'grupo': 'Empleados',
                    'titulo': empleado.get_full_name() or empleado.username,
                    'detalle': empleado.get_rol_display(),
                    'url': reverse('empleado_editar', args=[empleado.pk]),
                })
    return JsonResponse({'resultados': resultados})
