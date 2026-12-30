"""Empleados (Oficina): alta, edición y baja de cuentas, y agenda de oficiales y peones."""
from datetime import date, datetime, timedelta
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import permission_required
from django.contrib.auth.models import Group
from django.db import transaction
from django.db.models import Count, Max, ProtectedError, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from ..avisos import avisar_asignacion
from ..deshacer import borrar
from ..forms import AsignacionForm, EmpleadoForm
from ..models import Asignacion, buscar_texto, Oficina, Operario, Usuario
from .comun import datos_menu, volver_a
from .previa import pide_previa, previa


# ---------------------------------------------------------------------------
# Empleados (Oficina): Oficina da de alta, edita y da de baja a oficiales, peones
# y a la gente de oficina. Nadie se crea la cuenta él mismo (ya no hay registro público).
# ---------------------------------------------------------------------------
ROLES_EN_URL = {'oficial': Usuario.OFICIAL, 'peon': Usuario.PEON, 'oficina': Usuario.OFICINA,
                'ingeniero': Usuario.INGENIERO}
# Grupo de permisos de cada rol (grupos.json)
GRUPOS_ROL = {Usuario.OFICIAL: 'Operarios', Usuario.PEON: 'Operarios', Usuario.OFICINA: 'Oficina',
              Usuario.INGENIERO: 'Oficina'}


def empleados_gestionables():
    # El administrador (superusuario) no se toca desde aquí, solo desde /admin
    return Usuario.objects.filter(is_superuser=False).exclude(rol=Usuario.ADMIN)


def guardar_empleado(formulario):
    """Guarda el usuario, su perfil (Operario u Oficina) y su grupo de permisos en una sola
    transacción: si falla cualquier paso (por ejemplo, no existe el grupo), se deshace todo
    y no se queda un usuario a medias que puede entrar pero no tiene permisos."""
    with transaction.atomic():
        empleado = formulario.save()
        # Perfil: el de su rol. Si ha cambiado de rol, se quita el otro
        if empleado.rol in Usuario.ROLES_OFICINA:
            Operario.objects.filter(usuario=empleado).delete()
            Oficina.objects.get_or_create(usuario=empleado)
        else:
            Oficina.objects.filter(usuario=empleado).delete()
            Operario.objects.get_or_create(usuario=empleado)
        # Grupo de permisos: get() lanza Group.DoesNotExist si no existe, y eso deshace la transacción
        grupo = Group.objects.get(name=GRUPOS_ROL[empleado.rol])
        empleado.groups.remove(*Group.objects.filter(name__in=set(GRUPOS_ROL.values())))
        empleado.groups.add(grupo)
    return empleado


def poner_en_grupo_operarios(empleado):
    """Para los que entran por primera vez con Microsoft: ficha de Operario y grupo «Operarios»."""
    Operario.objects.get_or_create(usuario=empleado)
    grupo = Group.objects.filter(name='Operarios').first()
    if grupo:
        grupo.user_set.add(empleado)


@permission_required('gestion.view_usuario')
def lista_empleados(request):
    empleados = Usuario.objects.filter(rol__in=Usuario.ROLES_OPERARIO).annotate(
        num_apuntes=Count('consumos'),
        horas=Sum('consumos__cantidad', filter=Q(consumos__material__unidad='H')),
        ultimo_apunte=Max('consumos__fecha'),
    )
    # Cuántos hay de cada rol, para los botones de arriba
    total = empleados.count()
    por_rol = {codigo: empleados.filter(rol=Usuario.OFICIAL if codigo == 'oficial' else Usuario.PEON).count()
               for codigo in ('oficial', 'peon')}

    rol_actual = request.GET.get('rol', '')
    if rol_actual in ('oficial', 'peon'):
        empleados = empleados.filter(rol=ROLES_EN_URL[rol_actual])
    else:
        rol_actual = ''
    busqueda = request.GET.get('q', '').strip()
    if busqueda:
        empleados = buscar_texto(empleados, busqueda, 'first_name', 'last_name', 'username', 'email')
    if pide_previa(request):
        return previa(empleados.order_by('-is_active', 'first_name', 'last_name'), lambda e: (
            e.get_full_name() or e.username, [e.get_rol_display(), '' if e.is_active else 'Desactivado'],
            reverse('empleado_editar', args=[e.pk])))

    botones = [{'texto': 'Todos', 'codigo': '', 'n': total}]
    botones += [{'texto': 'Oficiales', 'codigo': 'oficial', 'n': por_rol['oficial']},
                {'texto': 'Peones', 'codigo': 'peon', 'n': por_rol['peon']}]
    for boton in botones:
        parametros = {'rol': boton['codigo']} if boton['codigo'] else {}
        if busqueda:
            parametros['q'] = busqueda
        boton['url'] = '?' + urlencode(parametros) if parametros else '?'
        boton['activo'] = boton['codigo'] == rol_actual

    # Dónde trabaja hoy cada uno (agenda de empleados)
    hoy = {}
    for asignacion in Asignacion.objects.filter(fecha=date.today()).select_related('proyecto'):
        hoy.setdefault(asignacion.empleado_id, []).append(asignacion)
    empleados = list(empleados.order_by('-is_active', 'first_name', 'last_name'))
    for empleado in empleados:
        empleado.hoy = hoy.get(empleado.pk, [])

    return render(request, 'gestion/empleados.html', {
        'empleados': empleados,
        'botones_rol': botones,
        'rol_actual': rol_actual,
        'busqueda': busqueda,
        'vista': 'obra',
        'seccion': 'empleados',
        'nav_tipos': datos_menu(),
    })


@permission_required('gestion.view_usuario')
def empleados_oficina(request):
    empleados = (empleados_gestionables().filter(rol__in=Usuario.ROLES_OFICINA)
                 .annotate(num_apuntes=Count('consumos'))
                 .order_by('-is_active', 'first_name', 'last_name'))
    return render(request, 'gestion/empleados.html', {
        'empleados': empleados,
        'rol_actual': 'oficina',
        'vista': 'oficina',
        'seccion': 'empleados',
        'nav_tipos': datos_menu(),
    })


def url_lista_de(empleado):
    return 'empleados_oficina' if empleado.rol in Usuario.ROLES_OFICINA else 'lista_empleados'


@permission_required('gestion.add_usuario')
def empleado_crear(request):
    if request.method == 'POST':
        formulario = EmpleadoForm(request.POST)
        if formulario.is_valid():
            try:
                empleado = guardar_empleado(formulario)
            except Group.DoesNotExist:
                messages.error(request, 'No se ha creado el empleado: faltan los grupos de permisos. Carga grupos.json (loaddata grupos).')
            else:
                messages.success(request, f'{empleado.get_full_name()} ya puede entrar como {empleado.get_rol_display().lower()} con el usuario «{empleado.username}».')
                if request.POST.get('otro'):
                    return redirect('empleado_crear')
                return redirect(url_lista_de(empleado))
    else:
        # Si se viene desde «Peones» u «Oficina», el rol ya sale marcado
        formulario = EmpleadoForm(initial={'rol': ROLES_EN_URL.get(request.GET.get('rol'), Usuario.OFICIAL)})
    return render(request, 'gestion/empleado_form.html', {
        'formulario': formulario,
        'titulo': 'Nuevo empleado',
        'seccion': 'empleados',
        'nav_tipos': datos_menu(),
    })


@permission_required('gestion.change_usuario')
def empleado_editar(request, pk):
    empleado = get_object_or_404(empleados_gestionables(), pk=pk)
    es_el_mismo = empleado == request.user
    if request.method == 'POST':
        formulario = EmpleadoForm(request.POST, instance=empleado)
        # Uno mismo no puede quitarse el acceso ni un rol de gestión (Oficina o Ingeniero): se quedaría sin poder gestionar nada
        if es_el_mismo and formulario.is_valid():
            if not formulario.cleaned_data['is_active']:
                formulario.add_error('is_active', 'No puedes quitarte el acceso a ti mismo.')
            if formulario.cleaned_data['rol'] not in Usuario.ROLES_OFICINA:
                formulario.add_error('rol', 'No puedes quitarte el rol de Oficina a ti mismo.')
        if formulario.is_valid():
            try:
                empleado = guardar_empleado(formulario)
            except Group.DoesNotExist:
                messages.error(request, 'No se han guardado los cambios: faltan los grupos de permisos. Carga grupos.json (loaddata grupos).')
            else:
                if es_el_mismo and formulario.cleaned_data.get('password1'):
                    # Al cambiar la contraseña Django cierra la sesión; así sigue dentro con la nueva
                    update_session_auth_hash(request, empleado)
                messages.success(request, f'Datos de {empleado.get_full_name() or empleado.username} guardados.')
                return volver_a(request, reverse(url_lista_de(empleado)))
    else:
        formulario = EmpleadoForm(instance=empleado)
    return render(request, 'gestion/empleado_form.html', {
        'formulario': formulario,
        'empleado': empleado,
        'es_el_mismo': es_el_mismo,
        'num_apuntes': empleado.consumos.count(),
        'titulo': f'Editar a {empleado.get_full_name() or empleado.username}',
        'url_lista': reverse(url_lista_de(empleado)),
        'seccion': 'empleados',
        'nav_tipos': datos_menu(),
    })


@permission_required('gestion.delete_usuario')
def empleado_eliminar(request, pk):
    empleado = get_object_or_404(empleados_gestionables(), pk=pk)
    lista = url_lista_de(empleado)
    if request.method == 'POST':
        nombre = empleado.get_full_name() or empleado.username
        if empleado == request.user:
            messages.error(request, 'No puedes eliminar tu propia cuenta.')
            return volver_a(request, reverse(lista))
        try:
            empleado.delete()
            messages.success(request, f'{nombre} eliminado.')
        except ProtectedError:
            # Tiene apuntes o albaranes (on_delete=PROTECT): borrarlo haría perderlos
            messages.error(request, f'{nombre} no se puede eliminar porque tiene apuntes o albaranes. Desmarca «Puede entrar en la aplicación» para darle de baja.')
            return redirect('empleado_editar', pk=empleado.pk)
    return volver_a(request, reverse(lista))


# ---------------------------------------------------------------------------
# Agenda de empleados (Oficina): a qué trabajo abierto va cada oficial o peón cada día
# ---------------------------------------------------------------------------
def lunes_de(fecha):
    return fecha - timedelta(days=fecha.weekday())


@permission_required('gestion.add_asignacion')
def empleado_agenda(request, pk):
    empleado = get_object_or_404(Usuario, pk=pk, rol__in=Usuario.ROLES_OPERARIO)

    # Semana que se ve: la de ?semana=2026-11-23 o la actual. Siempre empieza en lunes
    try:
        lunes = lunes_de(datetime.strptime(request.GET.get('semana', ''), '%Y-%m-%d').date())
    except ValueError:
        lunes = lunes_de(date.today())

    if request.method == 'POST':
        formulario = AsignacionForm(request.POST, empleado=empleado)
        if formulario.is_valid():
            asignacion = formulario.save(commit=False)
            asignacion.empleado = empleado
            asignacion.creada_por = request.user
            asignacion.save()
            texto = f'{empleado.first_name} va a {asignacion.proyecto.nombre} el {asignacion.fecha:%d/%m} ({asignacion.get_franja_display().lower()}).'
            # Aviso por WhatsApp: solo si está configurado (WHATSAPP_WEBHOOK_URL) y tiene móvil
            if avisar_asignacion(asignacion):
                texto += ' Se le ha avisado por WhatsApp.'
            messages.success(request, texto)
            # Vuelve a la semana del día agendado
            return redirect(f"{request.path}?semana={lunes_de(asignacion.fecha):%Y-%m-%d}")
    else:
        formulario = AsignacionForm(empleado=empleado, initial={'fecha': date.today(), 'franja': 'DIA'})

    # Los 7 días de la semana con lo que tiene cada uno
    asignaciones = (Asignacion.objects.filter(empleado=empleado, fecha__range=(lunes, lunes + timedelta(days=6)))
                    .select_related('proyecto'))
    dias = []
    for numero in range(7):
        dia = lunes + timedelta(days=numero)
        dias.append({'fecha': dia, 'asignaciones': [a for a in asignaciones if a.fecha == dia]})

    return render(request, 'gestion/empleado_agenda.html', {
        'empleado': empleado,
        'formulario': formulario,
        'dias': dias,
        'lunes': lunes,
        'domingo': lunes + timedelta(days=6),
        'hoy': date.today(),
        'semana_anterior': f'{lunes - timedelta(days=7):%Y-%m-%d}',
        'semana_siguiente': f'{lunes + timedelta(days=7):%Y-%m-%d}',
        'es_esta_semana': lunes == lunes_de(date.today()),
        'seccion': 'empleados',
        'nav_tipos': datos_menu(),
    })


@permission_required('gestion.delete_asignacion')
def asignacion_eliminar(request, pk):
    asignacion = get_object_or_404(Asignacion.objects.select_related('empleado', 'proyecto'), pk=pk)
    volver = f"{reverse('empleado_agenda', args=[asignacion.empleado_id])}?semana={lunes_de(asignacion.fecha):%Y-%m-%d}"
    if request.method == 'POST':
        borrar(request, asignacion, f'Quitado: {asignacion.proyecto.nombre} el {asignacion.fecha:%d/%m}.')
    return redirect(volver)
