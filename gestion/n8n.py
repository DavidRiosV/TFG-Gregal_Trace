"""Los flujos de n8n en el panel: si están encendidos, cuántas veces han funcionado y qué ha fallado.

Usa la API pública de n8n (N8N_URL y N8N_API_KEY en el .env; la clave se crea en n8n, Settings > n8n API).
La dirección se cambia en el .env el día que n8n pase al servidor. La API no permite lanzar un flujo a mano:
sí encenderlo, apagarlo y repetir una ejecución que ha fallado.
"""
import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone as zona

from django.conf import settings
from django.core.cache import cache

log = logging.getLogger(__name__)

DIAS = 30
# Hasta 10.000 ejecuciones: con más, el resumen se queda con las últimas
PAGINAS = 40
FALLOS_A_LA_VEZ = 8
CLAVE_RESUMEN = 'n8n-resumen'


class ErrorN8n(Exception):
    """n8n no ha contestado bien. El texto es para la página."""


def configurado():
    return bool(settings.N8N_URL and settings.N8N_API_KEY)


def pedir(ruta, metodo='GET', **parametros):
    direccion = f'{settings.N8N_URL.rstrip("/")}/api/v1/{ruta}'
    if parametros:
        direccion += '?' + urllib.parse.urlencode(parametros)
    peticion = urllib.request.Request(direccion, method=metodo, data=b'{}' if metodo == 'POST' else None, headers={
        'X-N8N-API-KEY': settings.N8N_API_KEY, 'Accept': 'application/json', 'Content-Type': 'application/json',
        'User-Agent': 'GregalTrace'})
    try:
        with urllib.request.urlopen(peticion, timeout=10) as respuesta:
            return json.loads(respuesta.read() or b'{}')
    except urllib.error.HTTPError as error:
        if error.code in (401, 403):
            raise ErrorN8n('n8n no acepta la clave o le falta permiso para esto. Revisa N8N_API_KEY en el servidor.')
        log.warning('n8n ha contestado %s a %s', error.code, ruta)
        raise ErrorN8n(f'n8n ha contestado con un error ({error.code}).')
    except (OSError, ValueError):
        log.exception('No se ha podido hablar con n8n')
        raise ErrorN8n('No se ha podido conectar con n8n. Prueba en unos minutos.')


def paginas(ruta, maximo):
    """Va dando los elementos de una lista de n8n, página a página."""
    cursor = None
    for _ in range(maximo):
        datos = pedir(ruta, limit=250, **({'cursor': cursor} if cursor else {}))
        yield from datos.get('data', [])
        cursor = datos.get('nextCursor')
        if not cursor:
            return


def cuando(texto):
    # n8n da las fechas en UTC; la aplicación trabaja con la hora local, sin zona (USE_TZ = False)
    return datetime.fromisoformat(texto).astimezone().replace(tzinfo=None) if texto else None


def ejecuciones_del_mes():
    """Las que cuenta n8n este mes (se guardan aunque borre las ejecuciones antiguas), o None si su plan no lo da."""
    inicio = datetime.now().astimezone().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    try:
        datos = pedir('insights/summary', startDate=inicio.astimezone(zona.utc).strftime('%Y-%m-%dT%H:%M:%SZ'))
        return {'total': int(datos['total']['value']), 'fallos': int(datos['failed']['value'])}
    except (ErrorN8n, KeyError, TypeError, ValueError):
        return None


def resumen():
    """Los flujos con sus ejecuciones de los últimos DIAS días, y los últimos fallos sin arreglar."""
    guardado = cache.get(CLAVE_RESUMEN)
    if guardado:
        return guardado
    flujos = {f['id']: {'id': f['id'], 'nombre': f['name'], 'encendido': f.get('active', False), 'bien': 0, 'fallos': 0,
                        'ultima': None, 'ultima_mal': False, 'enlace': f'{settings.N8N_URL.rstrip("/")}/workflow/{f["id"]}'}
              for f in paginas('workflows', PAGINAS) if not f.get('isArchived')}
    hoy = date.today()
    desde = hoy - timedelta(days=DIAS - 1)
    dias = {desde + timedelta(days=n): [0, 0] for n in range(DIAS)}
    fallos = []
    # n8n las da de la más nueva a la más antigua
    for ejecucion in paginas('executions', PAGINAS):
        fecha = cuando(ejecucion.get('startedAt'))
        if not fecha:
            continue
        if fecha.date() < desde:
            break
        estado = ejecucion.get('status')
        mal = estado in ('error', 'crashed')
        if not mal and estado != 'success':
            continue
        if fecha.date() in dias:
            dias[fecha.date()][mal] += 1
        flujo = flujos.get(ejecucion.get('workflowId'))
        if not flujo:
            continue
        flujo['fallos' if mal else 'bien'] += 1
        if not flujo['ultima']:
            flujo['ultima'], flujo['ultima_mal'] = fecha, mal
        if mal and not ejecucion.get('retrySuccessId') and len(fallos) < FALLOS_A_LA_VEZ:
            fallos.append({'id': ejecucion['id'], 'flujo': flujo['nombre'], 'fecha': fecha,
                           'enlace': f'{flujo["enlace"]}/executions/{ejecucion["id"]}'})
    datos = {
        'flujos': sorted(flujos.values(), key=lambda f: (not f['encendido'], f['nombre'].lower())),
        'encendidos': sum(f['encendido'] for f in flujos.values()),
        'fallos': fallos,
        'bien': sum(d[0] for d in dias.values()),
        'mal': sum(d[1] for d in dias.values()),
        'mes': ejecuciones_del_mes(),
        'grafico': {'dias': [f'{d.day}/{d.month}' for d in dias],
                    'series': [{'nombre': 'Bien', 'datos': [d[0] for d in dias.values()]},
                               {'nombre': 'Con error', 'datos': [d[1] for d in dias.values()]}]},
    }
    cache.set(CLAVE_RESUMEN, datos, 60)
    return datos


def encender(flujo, encendido):
    pedir(f'workflows/{urllib.parse.quote(flujo, safe="")}/{"activate" if encendido else "deactivate"}', 'POST')
    cache.delete(CLAVE_RESUMEN)


def reintentar(ejecucion):
    pedir(f'executions/{int(ejecucion)}/retry', 'POST')
    cache.delete(CLAVE_RESUMEN)
