"""
Inicio de sesión con la cuenta de Microsoft 365 de la empresa (Microsoft Entra ID).

Es el flujo «authorization code» de OAuth 2.0, el que usan todos los «Entrar con Microsoft»:
1. La web manda al usuario a la página de Microsoft (url_de_entrada), con un «state» al azar.
2. El usuario entra con su cuenta de empresa y Microsoft lo devuelve a la web con un «code».
3. La web cambia ese code por un token (pedir_token) llamando a Microsoft desde el servidor.
4. Con el token pregunta a Microsoft Graph quién es (datos_usuario): nombre, apellidos y correo.

Como el calendario de Outlook, solo usa la biblioteca estándar de Python (urllib y json).
Los datos de la aplicación registrada en Azure van en el .env (el secreto nunca en el código).
"""
import json
import secrets
import urllib.parse
import urllib.request

from django.conf import settings

AUTORIZAR = 'https://login.microsoftonline.com/{inquilino}/oauth2/v2.0/authorize'
TOKEN = 'https://login.microsoftonline.com/{inquilino}/oauth2/v2.0/token'
YO = 'https://graph.microsoft.com/v1.0/me?$select=displayName,givenName,surname,mail,userPrincipalName'
# Permisos que se piden: iniciar sesión y leer el perfil básico
PERMISOS = 'openid profile email User.Read'


class ErrorMicrosoft(Exception):
    """Algo ha fallado al hablar con Microsoft (se le enseña un mensaje al usuario)."""


def configurado():
    """Solo se enseña el botón si en el .env están los datos de la aplicación de Azure."""
    return bool(settings.MICROSOFT_CLIENT_ID and settings.MICROSOFT_CLIENT_SECRET and settings.MICROSOFT_TENANT_ID)


def nuevo_state():
    """Texto al azar que se guarda en la sesión: al volver, Microsoft lo devuelve igual.
    Así se comprueba que la vuelta viene de un inicio de sesión que empezó en esta web."""
    return secrets.token_urlsafe(24)


def url_de_entrada(url_vuelta, state):
    parametros = {
        'client_id': settings.MICROSOFT_CLIENT_ID,
        'response_type': 'code',
        'redirect_uri': url_vuelta,
        'response_mode': 'query',
        'scope': PERMISOS,
        'state': state,
        'prompt': 'select_account',
        # Sugerencia: que salgan las cuentas de la empresa
        'domain_hint': settings.MICROSOFT_DOMINIO,
    }
    return AUTORIZAR.format(inquilino=settings.MICROSOFT_TENANT_ID) + '?' + urllib.parse.urlencode(parametros)


def _pedir(peticion):
    try:
        with urllib.request.urlopen(peticion, timeout=10) as respuesta:
            return json.loads(respuesta.read().decode('utf-8'))
    except (OSError, ValueError) as error:
        raise ErrorMicrosoft(f'No se ha podido conectar con Microsoft ({error}).') from error


def pedir_token(code, url_vuelta):
    """Cambia el code que devuelve Microsoft por un token de acceso."""
    datos = urllib.parse.urlencode({
        'client_id': settings.MICROSOFT_CLIENT_ID,
        'client_secret': settings.MICROSOFT_CLIENT_SECRET,
        'grant_type': 'authorization_code',
        'code': code,
        'redirect_uri': url_vuelta,
        'scope': PERMISOS,
    }).encode('utf-8')
    respuesta = _pedir(urllib.request.Request(TOKEN.format(inquilino=settings.MICROSOFT_TENANT_ID), data=datos))
    if 'access_token' not in respuesta:
        raise ErrorMicrosoft('Microsoft no ha dado acceso.')
    return respuesta['access_token']


def datos_usuario(token):
    """Nombre, apellidos y correo de la cuenta de Microsoft (API Microsoft Graph, /me)."""
    perfil = _pedir(urllib.request.Request(YO, headers={'Authorization': f'Bearer {token}'}))
    correo = (perfil.get('mail') or perfil.get('userPrincipalName') or '').strip().lower()
    return {
        'correo': correo,
        'nombre': perfil.get('givenName') or (perfil.get('displayName') or '').split(' ')[0],
        'apellidos': perfil.get('surname') or '',
    }


def es_de_la_empresa(correo):
    return correo.endswith('@' + settings.MICROSOFT_DOMINIO.lower())
