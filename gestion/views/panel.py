"""Panel de Claude: lo que se gasta en la API y los botones de lo que hace en la web. Solo para el administrador."""
from datetime import date, timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import user_passes_test
from django.db.models import Q
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .. import clasificador, uso_claude
from ..lector import lanzar_lecturas, lectura_activada
from ..models import Albaran, UsoClaude
from .comun import datos_menu

__all__ = ['panel', 'panel_leer_albaranes']

solo_administrador = user_passes_test(lambda usuario: usuario.is_superuser)


def albaranes_sin_leer():
    """Los que fallaron o se quedaron a medias. No los que volverían a fallar: repetidos, fotos HEIC o sin archivo."""
    atascados = Q(lectura='PEN', fecha__lt=timezone.now() - clasificador.TIEMPO_MAXIMO)
    no_se_puede = (Q(lectura_nota__startswith='Este albarán ya estaba subido') | Q(lectura_nota__startswith='Las fotos HEIC')
                   | Q(lectura_nota__startswith='El archivo ya no está'))
    return Albaran.objects.filter(Q(lectura='ERR') | atascados, tipo='ALB').exclude(no_se_puede)


def funciones_de_claude(inicio, fin):
    """Lo que hace Claude en la web, con lo que ha costado este mes."""
    gastos = uso_claude.por_funcion(inicio, fin)
    nada = {'veces': 0, 'coste': Decimal(0), 'ultima': None}
    detalles = {
        'LEE': 'Lee cada albarán que se sube y apunta su material. Lo hace solo.',
        'PRE': 'Busca si lo que no está en el catálogo ya existe con otro nombre y, si no, rellena su ficha.',
        'REP': 'Busca en el catálogo materiales que parecen el mismo con otro nombre.',
    }
    return [{'codigo': codigo, 'nombre': nombre, 'detalle': detalles[codigo], **gastos.get(codigo, nada)}
            for codigo, nombre in UsoClaude.FUNCIONES]


def grafico_de_gasto(dias, inicio, fin):
    """Las series para Chart.js y las filas de la tabla, con todos los días del mes."""
    fechas = [inicio + timedelta(days=n) for n in range((fin - inicio).days)]
    totales = {}
    for partes in dias.values():
        for nombre, importe in partes.items():
            totales[nombre] = totales.get(nombre, 0) + importe
    nombres = sorted(totales, key=totales.get, reverse=True)
    return {
        'dias': [f'{fecha.day}/{fecha.month}' for fecha in fechas],
        'series': [{'nombre': nombre, 'datos': [round(float(dias.get(f, {}).get(nombre, 0)), 4) for f in fechas]} for nombre in nombres],
    }, [{'fecha': f, 'total': sum(dias[f].values()), 'partes': [(n, dias[f][n]) for n in nombres if n in dias[f]]}
        for f in fechas if f in dias]


@solo_administrador
def panel(request):
    inicio, fin = uso_claude.limites_del_mes(request.GET.get('mes'))
    aviso = ''
    de_anthropic = bool(settings.ANTHROPIC_ADMIN_KEY)
    if de_anthropic:
        try:
            dias = uso_claude.informe_por_dia(inicio, fin)
        except uso_claude.SinInforme as error:
            aviso, de_anthropic = str(error), False
    if not de_anthropic:
        dias = uso_claude.apuntado_por_dia(inicio, fin)
    grafico, filas = grafico_de_gasto(dias, inicio, fin)
    hoy = date.today()
    es_actual = inicio == hoy.replace(day=1)
    return render(request, 'gestion/panel.html', {
        'mes': inicio,
        'mes_anterior': (inicio - timedelta(days=1)).replace(day=1),
        'mes_siguiente': None if es_actual else fin,
        'es_actual': es_actual,
        'total': sum((f['total'] for f in filas), Decimal(0)),
        'total_hoy': sum(dias.get(hoy, {}).values(), Decimal(0)),
        'grafico': grafico,
        'filas': filas,
        'de_anthropic': de_anthropic,
        'aviso': aviso,
        'primer_apunte': UsoClaude.objects.order_by('fecha').values_list('fecha', flat=True).first(),
        'funciones': funciones_de_claude(inicio, fin),
        'claude_activo': clasificador.activado(),
        'lectura_activa': lectura_activada(),
        'num_sin_leer': albaranes_sin_leer().count(),
        'sin_preparar': clasificador.lineas_sin_preparar().count(),
        'preparando': clasificador.en_marcha('PRE'),
        'buscando': clasificador.en_marcha('REP'),
        'nav_tipos': datos_menu(),
        'seccion': 'panel',
    })


@solo_administrador
@require_POST
def panel_leer_albaranes(request):
    albaranes = list(albaranes_sin_leer().select_related('proyecto', 'subido_por'))
    if not lectura_activada():
        messages.error(request, 'La lectura automática de albaranes no está activada.')
    elif albaranes:
        lanzar_lecturas(albaranes)
        messages.success(request, f'Claude está leyendo {len(albaranes)} albaranes. Recarga la página en un par de minutos.'
                         if len(albaranes) > 1 else 'Claude está leyendo el albarán. Recarga la página en un minuto.')
    else:
        messages.info(request, 'No hay albaranes sin leer.')
    return redirect('panel')
