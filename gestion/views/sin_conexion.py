"""Apuntar horas sin cobertura. El móvil se guarda los trabajos abiertos (horas_datos) y, al volver
la red, envía los apuntes que se hicieron sin ella (horas_enviar). La parte del móvil: static/js/horas_cola.js."""
import json
import uuid

from django.db import transaction
from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from ..forms import HorasForm
from ..models import CampoHora, EnvioMovil, Proyecto, puestos_de_horas
from .apuntes import guardar_horas, puesto_del_rol, puesto_para

__all__ = ['horas_datos', 'horas_enviar']


def rechazo(motivo):
    # 422: este apunte no se puede guardar. El móvil deja de enviarlo y enseña el motivo.
    # Con cualquier otro error (sin sesión, servidor caído...) lo deja pendiente y lo intenta más tarde
    return JsonResponse({'motivo': motivo}, status=422)


@never_cache
@require_GET
def horas_datos(request):
    """Lo que necesita el móvil para apuntar horas sin cobertura. Se queda guardado en él: nada de precios."""
    # Aquí no vale @permission_required: mandaría al login y el móvil necesita saber que no hay sesión
    if not request.user.is_authenticated:
        return JsonResponse({'motivo': 'Hay que iniciar sesión.'}, status=401)
    if not request.user.has_perm('gestion.add_consumo'):
        return JsonResponse({'motivo': 'No puedes apuntar horas.'}, status=403)

    puesto_fijo = puesto_del_rol(request.user)
    puestos = [puesto_fijo] if puesto_fijo else puestos_de_horas()
    trabajos = Proyecto.objects.filter(estado='PRO').exclude(tipo='ING').order_by('nombre')
    return JsonResponse({
        'usuario': {'id': request.user.pk, 'nombre': request.user.first_name or request.user.username},
        'csrf': get_token(request),
        'puesto_fijo': puesto_fijo is not None,
        'puestos': [{'id': p.pk, 'nombre': p.nombre_puesto()} for p in puestos],
        'campos': [{'id': c.pk, 'nombre': c.nombre} for c in CampoHora.objects.all()],
        'trabajos': [{'id': t.pk, 'nombre': t.nombre, 'cliente': t.cliente, 'tipo': t.get_tipo_display()} for t in trabajos],
    })


@require_POST
def horas_enviar(request):
    """Recibe un apunte de horas hecho sin cobertura (JSON) con las mismas comprobaciones que en la ficha."""
    if not request.user.is_authenticated:
        return JsonResponse({'motivo': 'Hay que iniciar sesión.'}, status=401)
    try:
        datos = json.loads(request.body)
        codigo = uuid.UUID(datos['codigo'])
        usuario = int(datos['usuario'])
        proyecto_id = int(datos['proyecto'])
    except (ValueError, TypeError, KeyError, AttributeError):
        return rechazo('Los datos del apunte no son válidos.')

    # Los móviles se comparten: lo que apuntó uno no se guarda a nombre del que ha entrado después
    if usuario != request.user.pk:
        return JsonResponse({'motivo': 'Este apunte es de otro usuario.'}, status=409)
    if not request.user.has_perm('gestion.add_consumo'):
        return rechazo('No tienes permiso para apuntar horas.')

    # El código y el apunte se guardan juntos o no se guarda ninguno. Si el código ya estaba, es un reenvío
    # (el móvil perdió la red antes de recibir la respuesta): se contesta que sí sin apuntarlo otra vez
    with transaction.atomic():
        _, nuevo = EnvioMovil.objects.get_or_create(codigo=codigo, defaults={'usuario': request.user})
        if not nuevo:
            return JsonResponse({'estado': 'repetido'})
        motivo = apuntar(request.user, proyecto_id, datos)
        if motivo:
            transaction.set_rollback(True)
    return rechazo(motivo) if motivo else JsonResponse({'estado': 'apuntado'})


def apuntar(usuario, proyecto_id, datos):
    """Guarda el apunte. Devuelve el motivo si no se puede, o None si ha ido bien."""
    proyecto = Proyecto.objects.filter(pk=proyecto_id).first()
    if proyecto is None:
        return 'Este trabajo ya no existe. Háblalo con Oficina.'
    if not proyecto.admite_apuntes():
        return f'Este trabajo está {proyecto.get_estado_display().lower()} y no admite apuntes. Háblalo con Oficina.'
    if proyecto.es_ingenieria() and not usuario.has_perm('gestion.change_proyecto'):
        return 'Las horas de Ingeniería las apuntan Oficina y los ingenieros.'
    campos = {nombre: str(datos.get(nombre) or '') for nombre in ('material', 'campo', 'cantidad', 'fecha')}
    formulario = HorasForm(campos, puesto_fijo=puesto_para(usuario, proyecto))
    if not formulario.is_valid():
        return ' '.join(error for errores in formulario.errors.values() for error in errores)
    guardar_horas(formulario, proyecto, usuario)
    return None
