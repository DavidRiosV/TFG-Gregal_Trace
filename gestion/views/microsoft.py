"""Entrar con la cuenta de Microsoft 365 de la empresa (ver gestion/microsoft.py).
Si la persona ya tiene usuario (mismo correo), entra con él; si no, se le crea uno de operario:
así quien tiene cuenta corporativa no tiene que registrarse a mano."""
from django.contrib import messages
from django.contrib.auth import login
from django.shortcuts import redirect
from django.urls import reverse

from .. import microsoft
from ..models import Usuario
from .empleados import poner_en_grupo_operarios

__all__ = ['microsoft_entrar', 'microsoft_vuelta']


def url_vuelta(request):
    # La misma dirección que se registra en Azure como «URI de redirección»
    return request.build_absolute_uri(reverse('microsoft_vuelta'))


def microsoft_entrar(request):
    if not microsoft.configurado():
        messages.error(request, 'El inicio de sesión con Microsoft no está configurado.')
        return redirect('login')
    state = microsoft.nuevo_state()
    request.session['microsoft_state'] = state
    request.session['microsoft_siguiente'] = request.GET.get('next', '')
    return redirect(microsoft.url_de_entrada(url_vuelta(request), state))


def nombre_de_usuario_libre(correo):
    """«pablo.garcia@instalacionesgregal.com» -> «pablo.garcia» (o «pablo.garcia2» si ya existe)."""
    base = correo.split('@')[0][:140] or 'usuario'
    nombre, numero = base, 2
    while Usuario.objects.filter(username=nombre).exists():
        nombre, numero = f'{base}{numero}', numero + 1
    return nombre


def microsoft_vuelta(request):
    # 1. Comprobaciones: que el state coincide y que Microsoft ha mandado el code
    state = request.session.pop('microsoft_state', None)
    if not state or request.GET.get('state') != state:
        messages.error(request, 'El inicio de sesión con Microsoft ha caducado. Vuelve a intentarlo.')
        return redirect('login')
    if 'error' in request.GET or not request.GET.get('code'):
        messages.error(request, 'No se ha completado el inicio de sesión con Microsoft.')
        return redirect('login')

    # 2. Code -> token -> datos de la persona
    try:
        token = microsoft.pedir_token(request.GET['code'], url_vuelta(request))
        datos = microsoft.datos_usuario(token)
    except microsoft.ErrorMicrosoft as error:
        messages.error(request, str(error))
        return redirect('login')

    # 3. Solo cuentas de la empresa
    if not microsoft.es_de_la_empresa(datos['correo']):
        messages.error(request, 'Solo se puede entrar con una cuenta de la empresa.')
        return redirect('login')

    # 4. Usuario con ese correo, o uno nuevo de operario
    usuario = Usuario.objects.filter(email__iexact=datos['correo']).first()
    if usuario is None:
        usuario = Usuario(username=nombre_de_usuario_libre(datos['correo']), email=datos['correo'],
                          first_name=datos['nombre'][:150], last_name=datos['apellidos'][:150], rol=Usuario.OFICIAL)
        usuario.set_unusable_password()     # entra siempre con Microsoft
        usuario.save()
        poner_en_grupo_operarios(usuario)
        messages.success(request, f'Bienvenido, {usuario.first_name or usuario.username}. Se ha creado tu usuario; '
                                  'Oficina puede cambiarte el puesto si hace falta.')
    elif not usuario.is_active:
        messages.error(request, 'Tu usuario está desactivado. Habla con Oficina.')
        return redirect('login')

    login(request, usuario, backend='django.contrib.auth.backends.ModelBackend')
    siguiente = request.session.pop('microsoft_siguiente', '')
    return redirect(siguiente if siguiente.startswith('/') and not siguiente.startswith('//') else 'index')
