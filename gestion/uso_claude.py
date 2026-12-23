"""Lo que se gasta en Claude (API de Anthropic), para el apartado «Claude».

Hay dos fuentes:
  - lo que apunta la propia aplicación (UsoClaude) cada vez que pregunta a Claude: se sabe para qué ha sido, pero
    solo cuenta desde que existe esta tabla y es un cálculo con los precios de PRECIOS;
  - el informe de costes de Anthropic, el mismo que enseña la página Costo de la Consola: el gasto real de todo el
    mes, también el anterior. Necesita ANTHROPIC_ADMIN_KEY, una clave de administrador distinta de la normal.
"""
import logging
from datetime import date, datetime, timedelta, timezone as zona
from decimal import Decimal

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.db.models import Count, Max, Sum
from django.db.models.functions import TruncDate

from .models import UsoClaude

log = logging.getLogger(__name__)

# Dólares por millón de tokens: entrada, salida, leer de la caché y guardar en la caché
PRECIOS = {
    'claude-opus-5-5': ('4', '20', '0.20', '5'),
    'claude-opus-5-6': ('4', '20', '0.20', '5'),
    'claude-sonnet-5-5': ('2', '10', '0.10', '2.5'),
    'claude-sonnet-5-6': ('2', '10', '0.10', '2.5'),
}


def coste(modelo, uso):
    """Dólares que ha costado una respuesta, o None si no se sabe el precio del modelo."""
    if modelo not in PRECIOS:
        return None
    entrada, salida, leer, guardar = (Decimal(p) for p in PRECIOS[modelo])
    total = ((uso.input_tokens or 0) * entrada + (uso.output_tokens or 0) * salida
             + (uso.cache_read_input_tokens or 0) * leer + (uso.cache_creation_input_tokens or 0) * guardar)
    return (total / 1_000_000).quantize(Decimal('0.0001'))


def registrar(funcion, respuesta):
    """Apunta lo que ha costado una respuesta de Claude y lo devuelve. Se llama antes de mirar si la respuesta
    sirve, porque también se paga si no sirve. Si no se puede guardar, lo que se estaba haciendo sigue."""
    modelo = respuesta.model
    gasto = coste(modelo, respuesta.usage)
    uso = respuesta.usage
    try:
        with transaction.atomic():
            UsoClaude.objects.create(
                funcion=funcion, modelo=modelo[:60], coste=gasto,
                tokens_entrada=(uso.input_tokens or 0) + (uso.cache_read_input_tokens or 0) + (uso.cache_creation_input_tokens or 0),
                tokens_salida=uso.output_tokens or 0)
    except Exception:  # noqa: BLE001
        log.exception('No se ha podido apuntar el gasto de Claude')
    return gasto


# --- Lo que ha apuntado la aplicación ---

def del_mes(inicio, fin):
    return UsoClaude.objects.filter(fecha__date__gte=inicio, fecha__date__lt=fin)


def por_funcion(inicio, fin):
    """{'LEE': {'veces': 3, 'coste': Decimal, 'ultima': fecha}, ...} de los días [inicio, fin)."""
    filas = del_mes(inicio, fin).order_by().values('funcion').annotate(veces=Count('pk'), total=Sum('coste'), ultima=Max('fecha'))
    return {f['funcion']: {'veces': f['veces'], 'coste': f['total'] or Decimal(0), 'ultima': f['ultima']} for f in filas}


def apuntado_por_dia(inicio, fin):
    """{día: {'Leer albaranes': Decimal, ...}}"""
    nombres = dict(UsoClaude.FUNCIONES)
    dias = {}
    filas = del_mes(inicio, fin).order_by().annotate(dia=TruncDate('fecha')).values('dia', 'funcion').annotate(total=Sum('coste'))
    for fila in filas:
        dias.setdefault(fila['dia'], {})[nombres[fila['funcion']]] = fila['total'] or Decimal(0)
    return dias


# --- El informe de Anthropic ---

class SinInforme(Exception):
    """Anthropic no ha dado el informe de costes. El texto es para la página."""


def nombre_modelo(modelo):
    # «claude-opus-5-5» -> «Opus 5.5»
    if not modelo:
        return 'Otros'
    partes = modelo.removeprefix('claude-').split('-')
    numeros = [p for p in partes[1:] if p.isdigit() and len(p) < 3]
    return ' '.join(filter(None, [partes[0].capitalize(), '.'.join(numeros)]))


def informe_por_dia(inicio, fin, cliente=None):
    """{día: {'Opus 5.5': Decimal en dólares, ...}} según Anthropic. Sus días van en hora UTC."""
    import anthropic

    clave = f'claude-informe-{inicio:%Y-%m}'
    guardado = cache.get(clave)
    if guardado is None:
        cliente = cliente or anthropic.Anthropic(api_key=settings.ANTHROPIC_ADMIN_KEY, timeout=10, max_retries=1)
        manana = datetime.now(zona.utc).date() + timedelta(days=1)
        try:
            dias = {}
            for fila in cliente.beta.organization.analytics.cost.list(
                    starting_at=f'{inicio}T00:00:00Z', ending_at=f'{min(fin, manana)}T00:00:00Z',
                    time_bucket_width='1d', group_by=['model'], limit=1000):
                modelos = dias.setdefault(fila.starting_at.date(), {})
                nombre = nombre_modelo(fila.group.model)
                # Las cantidades vienen en céntimos de dólar
                modelos[nombre] = modelos.get(nombre, Decimal(0)) + Decimal(fila.cost.amount) / 100
            guardado = {'dias': dias}
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError):
            guardado = {'error': 'Anthropic no acepta la clave de administrador. Revisa ANTHROPIC_ADMIN_KEY en el servidor.'}
        except Exception:  # noqa: BLE001 - la página tiene que salir aunque Anthropic no conteste
            log.exception('No se ha podido pedir el informe de costes')
            guardado = {'error': 'Anthropic no ha contestado con el informe de costes. Prueba en unos minutos.'}
        # Anthropic pide no preguntar más de una vez por minuto; sus datos tardan horas en cambiar
        cache.set(clave, guardado, 60 if 'error' in guardado else 600)
    if 'error' in guardado:
        raise SinInforme(guardado['error'])
    return guardado['dias']


def limites_del_mes(texto):
    """«2026-12» -> (1 de diciembre, 1 de enero). Si no se entiende o es un mes futuro, el actual."""
    actual = date.today().replace(day=1)
    try:
        inicio = datetime.strptime(texto or '', '%Y-%m').date()
    except ValueError:
        inicio = actual
    if inicio > actual or inicio.year < 2026:
        inicio = actual
    return inicio, (inicio + timedelta(days=32)).replace(day=1)
