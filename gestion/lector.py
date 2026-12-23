"""Lectura automática de albaranes con Claude (API de Anthropic).

Al subir un albarán (a mano o por n8n) se manda el PDF o la foto a Claude junto con el catálogo de
materiales. Claude devuelve las líneas del albarán y, para cada una, el material del catálogo que
corresponde (o ninguno). Las líneas con material se apuntan solas en el trabajo, al precio del albarán;
las demás pasan a clasificador.py, que prepara su ficha para «Materiales por revisar».

Los PDF que llegan de OneDrive (carpeta de gastos) no traen la obra: Claude la busca dentro del documento
entre los trabajos abiertos. Si no la encuentra, el albarán espera en Albaranes > «Sin obra». Lo que no es
un albarán (facturas, abonos...) y los albaranes repetidos que llegan de OneDrive se descartan.

Sin ANTHROPIC_API_KEY en el .env no se lee nada (la web funciona igual).
"""
import base64
import json
import logging
import threading
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.db import close_old_connections, transaction

from . import clasificador
from .clasificador import apuntar, catalogo_texto
from .models import Albaran, LineaAlbaran, Proyecto
from .uso_claude import registrar

log = logging.getLogger(__name__)

# Lo que se le puede mandar a Claude: PDF e imágenes (las fotos HEIC del iPhone no)
TIPOS_LEGIBLES = {'.pdf': 'application/pdf', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg',
                  '.png': 'image/png', '.webp': 'image/webp'}

INSTRUCCIONES = """Eres el asistente de Oficina de Instalaciones Gregal (fontanería, electricidad, \
climatización y fotovoltaica). Te paso un documento de un proveedor y el catálogo de materiales de la empresa.

1. Di qué es el documento en tipo_documento: «albaran» si es un albarán o nota de entrega de material; \
«factura» si es una factura, abono o factura simplificada; «otro» para cualquier otra cosa (presupuesto, \
pedido, carta...).
2. Si te paso la lista de trabajos abiertos, di en «obra» el número del trabajo al que va este albarán. \
Búscalo en la referencia del cliente, «su pedido», «obra», la dirección de entrega o el nombre del cliente \
final. Pon el número tal cual aparece en la lista. Si no está claro, deja «obra» vacía: es mejor que Oficina \
lo asigne a mano que meterlo en otra obra.
3. Saca todas las líneas de material: el texto tal cual, la referencia si la tiene, la cantidad y el precio \
por unidad sin IVA y ya con el descuento de la línea aplicado (0 si no aparece). No incluyas portes, \
descuentos generales, totales, IVA ni líneas que no sean material.
4. Para cada línea, elige el material del catálogo que sea el mismo producto (mismo tipo, medida y \
características). Pon su id en material_id. Si ninguno es claramente el mismo, pon 0: es mejor dejarla \
para revisar que apuntar un material equivocado.
5. La cantidad va en la unidad del material del catálogo (si el albarán trae «1 rollo de 100 m» y el \
material se mide en metros, son 100; el precio, entonces, por metro).

Devuelve también el nombre del proveedor y el número de albarán (o de factura)."""

ESQUEMA = {
    'type': 'object',
    'properties': {
        'tipo_documento': {'type': 'string', 'enum': ['albaran', 'factura', 'otro']},
        'proveedor': {'type': 'string'},
        'numero_albaran': {'type': 'string'},
        'obra': {'type': 'string'},
        'lineas': {
            'type': 'array',
            'items': {
                'type': 'object',
                'properties': {
                    'texto': {'type': 'string'},
                    'referencia': {'type': 'string'},
                    'cantidad': {'type': 'number'},
                    'precio_unitario': {'type': 'number'},
                    'material_id': {'type': 'integer'},
                },
                'required': ['texto', 'referencia', 'cantidad', 'precio_unitario', 'material_id'],
                'additionalProperties': False,
            },
        },
    },
    'required': ['tipo_documento', 'proveedor', 'numero_albaran', 'obra', 'lineas'],
    'additionalProperties': False,
}


class NoSePuedeLeer(Exception):
    """El albarán no se puede leer (formato, archivo perdido, respuesta rara...). El texto es para Oficina."""


def lectura_activada():
    return bool(settings.ANTHROPIC_API_KEY)


def bloque_archivo(albaran):
    tipo = TIPOS_LEGIBLES.get(albaran.extension())
    if not tipo:
        raise NoSePuedeLeer('Las fotos HEIC no se pueden leer automáticamente. Súbela en JPG o PDF.')
    try:
        with albaran.archivo.open('rb') as archivo:
            datos = base64.standard_b64encode(archivo.read()).decode()
    except FileNotFoundError:
        raise NoSePuedeLeer('El archivo ya no está en el servidor.')
    clase = 'document' if tipo == 'application/pdf' else 'image'
    return {'type': clase, 'source': {'type': 'base64', 'media_type': tipo, 'data': datos}}


def trabajos_texto(trabajos):
    # Una línea por trabajo abierto: «número | nombre | cliente | descripción»
    return '\n'.join(f'{t.numero} | {t.nombre} | {t.cliente} | {t.descripcion[:150]}' for t in trabajos)


def preguntar_a_claude(albaran, materiales, trabajos=(), cliente=None):
    """Manda el albarán y el catálogo a Claude y devuelve el JSON con las líneas.
    Con trabajos (albaranes que llegan sin obra), Claude dice también de cuál es."""
    import anthropic

    cliente = cliente or anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY)
    if trabajos:
        pregunta = ('Lee este documento. Trabajos abiertos (número | nombre | cliente | descripción):\n'
                    + trabajos_texto(trabajos))
    else:
        pregunta = 'Lee este documento. Ya sé de qué obra es: deja «obra» vacía.'
    respuesta = cliente.beta.messages.create(
        model=settings.ALBARANES_MODELO,
        max_tokens=16000,
        # Si el modelo rechazara la petición, la API la repite sola con otro modelo
        betas=['server-side-fallback-2026-07-01'],
        fallbacks='default',
        # El catálogo cambia poco: va en el system con caché para que los siguientes albaranes salgan más baratos
        system=[{'type': 'text', 'text': INSTRUCCIONES},
                {'type': 'text', 'text': 'Catálogo (id | nombre | unidad | proveedor | otros nombres):\n' + catalogo_texto(materiales),
                 'cache_control': {'type': 'ephemeral'}}],
        messages=[{'role': 'user', 'content': [bloque_archivo(albaran), {'type': 'text', 'text': pregunta}]}],
        output_config={'effort': 'medium', 'format': {'type': 'json_schema', 'schema': ESQUEMA}},
    )
    registrar('LEE', respuesta)
    if respuesta.stop_reason == 'refusal':
        raise NoSePuedeLeer('Claude no ha querido leer este archivo.')
    if respuesta.stop_reason == 'max_tokens':
        raise NoSePuedeLeer('El albarán es demasiado largo para leerlo de una vez.')
    texto = next((b.text for b in respuesta.content if b.type == 'text'), '')
    try:
        return json.loads(texto)
    except ValueError:
        raise NoSePuedeLeer('La respuesta de Claude no se ha podido entender.')


def decimal_positivo(valor):
    try:
        numero = Decimal(str(valor)).quantize(Decimal('0.01'))
    except (InvalidOperation, ValueError, TypeError):
        return None
    return numero if numero > 0 else None


def guardar_lineas(albaran, datos, materiales):
    """Guarda las líneas leídas y apunta las que tienen material (si ya se sabe la obra).
    Devuelve (apuntadas, por_revisar)."""
    por_id = {m.pk: m for m in materiales}
    # Lo que Oficina guardó en el catálogo desde un albarán lleva el mismo nombre que la línea: se reconoce aunque Claude no lo elija
    por_nombre = {' '.join(m.nombre.split()).lower(): m for m in materiales}
    apuntadas = por_revisar = 0
    with transaction.atomic():
        # Si se vuelve a leer, se quitan las líneas anteriores que aún no se habían apuntado.
        # Las ya apuntadas se quedan y no se vuelven a apuntar
        albaran.lineas.exclude(estado='APU').delete()
        ya_apuntadas = [(linea.texto, linea.cantidad) for linea in albaran.lineas.all()]
        for fila in datos.get('lineas', []):
            cantidad = decimal_positivo(fila.get('cantidad'))
            texto = str(fila.get('texto') or '').strip()[:200]
            if not cantidad or not texto:
                continue
            if (texto, cantidad) in ya_apuntadas:
                ya_apuntadas.remove((texto, cantidad))
                continue
            linea = LineaAlbaran(albaran=albaran, texto=texto, referencia=str(fila.get('referencia') or '').strip()[:60],
                                 cantidad=cantidad, precio=decimal_positivo(fila.get('precio_unitario')),
                                 material=por_id.get(fila.get('material_id')) or por_nombre.get(' '.join(texto.split()).lower()))
            confirmar = False
            if not linea.material:
                # Oficina ya dijo qué material es esta línea. Si no va por unidades, la cantidad del albarán puede ir
                # en rollos o cajas: queda elegido y lo apunta Oficina
                linea.material = clasificador.material_recordado(texto, linea.referencia)
                confirmar = bool(linea.material and linea.material.unidad != 'UD')
            # Sin obra todavía, la línea espera con su material ya elegido hasta que Oficina asigne el trabajo
            if linea.material and albaran.proyecto_id and not confirmar:
                linea.consumo = apuntar(linea)
                linea.estado = 'APU'
                apuntadas += 1
            else:
                por_revisar += 1
            linea.save()
        if not albaran.descripcion:
            albaran.descripcion = albaran.referencia
        albaran.lectura = 'OK'
        albaran.lectura_nota = ''
        albaran.save()
    return apuntadas, por_revisar


def asignar_obra(albaran, proyecto):
    """Oficina dice de qué obra es un albarán que llegó sin obra: se apuntan las líneas que ya tenían material."""
    with transaction.atomic():
        albaran.proyecto = proyecto
        albaran.save(update_fields=['proyecto'])
        apuntadas = 0
        for linea in albaran.lineas.filter(estado='REV', material__isnull=False).select_related('material'):
            linea.albaran = albaran
            linea.consumo = apuntar(linea)
            linea.estado = 'APU'
            linea.save()
            apuntadas += 1
    return apuntadas


# Prefijo del origen de los albaranes antiguos que se suben de una vez desde OneDrive o el correo
ORIGEN_HISTORICO = 'historico:'


def referencia_de(datos):
    # «Saltoki» + «4512» -> «Saltoki 4512»
    return ' '.join(filter(None, [str(datos.get('proveedor') or '').strip(),
                                  str(datos.get('numero_albaran') or '').strip()]))[:120]


def borrar(albaran):
    albaran.archivo.delete(save=False)
    albaran.delete()


def procesar(albaran, datos, materiales):
    """Decide qué hacer con lo que ha leído Claude. Devuelve (apuntadas, por_revisar) o None si se ha descartado."""
    automatico = bool(albaran.origen)
    albaran.referencia = referencia_de(datos)

    # Lo que llega solo desde OneDrive y no es un albarán (facturas, abonos...) no se guarda en la web
    # Excepción: las facturas antiguas de GASTOS que ya vienen con su obra (llevan el Nº del trabajo dentro)
    factura_con_obra = (albaran.origen.startswith(ORIGEN_HISTORICO) and albaran.proyecto_id
                        and datos.get('tipo_documento') == 'factura')
    if automatico and datos.get('tipo_documento') != 'albaran' and not factura_con_obra:
        log.info('Descartado %s: es %s', albaran.origen, datos.get('tipo_documento'))
        borrar(albaran)
        return None

    # El mismo albarán ya estaba (lo subió un operario y también ha llegado desde OneDrive): no se apunta dos veces
    repetido = None
    if datos.get('numero_albaran') and albaran.referencia:
        repetido = (Albaran.objects.filter(referencia__iexact=albaran.referencia, lectura='OK')
                    .exclude(pk=albaran.pk).select_related('proyecto').first())
    if repetido:
        if automatico:
            log.info('Descartado %s: repetido de %s', albaran.origen, repetido.pk)
            borrar(albaran)
            return None
        albaran.lectura = 'ERR'
        donde = f' en {repetido.proyecto.nombre}' if repetido.proyecto_id else ''
        albaran.lectura_nota = f'Este albarán ya estaba subido{donde}: no se ha vuelto a apuntar su material.'[:300]
        albaran.save()
        return 0, 0

    # Sin obra: la que diga Claude, si es un trabajo que existe
    if not albaran.proyecto_id:
        numero = ''.join(str(datos.get('obra') or '').split()).upper()
        albaran.proyecto = Proyecto.objects.filter(numero=numero).first() if numero else None
    # Albaranes antiguos que se suben de golpe (origen «historico:...»): si no son de un trabajo abierto
    # no se guardan, para no llenar «Sin obra» con albaranes de obras ya acabadas
    if not albaran.proyecto_id and albaran.origen.startswith(ORIGEN_HISTORICO):
        log.info('Descartado %s: no es de ningún trabajo abierto', albaran.origen)
        borrar(albaran)
        return None
    return guardar_lineas(albaran, datos, materiales)


def leer_albaran(albaran, cliente=None):
    """Lee un albarán y apunta su material. Si algo falla, queda marcado con el motivo y no se apunta nada."""
    materiales = list(clasificador.catalogo())
    # Si no se sabe la obra, Claude la busca entre los trabajos en proceso que tienen número
    trabajos = [] if albaran.proyecto_id else list(Proyecto.objects.filter(estado='PRO').exclude(numero='').order_by('numero'))
    try:
        datos = preguntar_a_claude(albaran, materiales, trabajos, cliente)
        resultado = procesar(albaran, datos, materiales)
    except NoSePuedeLeer as error:
        nota = str(error)
    except Exception:  # noqa: BLE001 - un fallo de la API no puede romper la subida del albarán
        log.exception('No se ha podido leer el albarán %s', albaran.pk)
        nota = 'Ha fallado la conexión con Claude. Prueba a leerlo otra vez más tarde.'
    else:
        if resultado and clasificador.activado():
            preparar_materiales(albaran)
        return resultado
    Albaran.objects.filter(pk=albaran.pk).update(lectura='ERR', lectura_nota=nota[:300])
    return None


def preparar_materiales(albaran):
    """Los materiales del albarán que no están en el catálogo pasan a «Materiales por revisar» con su ficha.
    Si falla, el albarán ya está leído: sus líneas se preparan después desde ese apartado."""
    try:
        clasificador.preparar(clasificador.lineas_sin_preparar().filter(albaran=albaran), apuntar_seguras=True)
    except Exception:  # noqa: BLE001
        log.exception('No se han podido preparar los materiales del albarán %s', albaran.pk)


def _leer_en_segundo_plano(pks):
    close_old_connections()
    try:
        for pk in pks:
            albaran = Albaran.objects.select_related('proyecto', 'subido_por').filter(pk=pk).first()
            if albaran:
                leer_albaran(albaran)
    finally:
        close_old_connections()


def lanzar_lecturas(albaranes):
    """Después de subir uno o varios albaranes: los marca «leyendo» y los lee aparte, para que quien los sube no
    espere. Uno detrás de otro: así, si dos son el mismo, el segundo se detecta como repetido.
    Las fotos de la obra no se leen."""
    albaranes = [a for a in albaranes if a.tipo == 'ALB']
    if not albaranes or not lectura_activada():
        return
    pks = [a.pk for a in albaranes]
    Albaran.objects.filter(pk__in=pks).update(lectura='PEN', lectura_nota='')
    for albaran in albaranes:
        albaran.lectura = 'PEN'
    if settings.ALBARANES_EN_SEGUNDO_PLANO:
        transaction.on_commit(lambda: threading.Thread(target=_leer_en_segundo_plano, args=(pks,), daemon=True).start())
    else:
        for albaran in albaranes:
            leer_albaran(albaran)


def lanzar_lectura(albaran):
    lanzar_lecturas([albaran])
