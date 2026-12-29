"""Entrada para n8n: crear trabajos (desde Notion) y subir albaranes (desde OneDrive).

No usa sesión: n8n manda la clave del .env (API_TOKEN) en la cabecera
«Authorization: Bearer <clave>». Las dos llamadas se pueden repetir sin duplicar nada:
el trabajo se busca por su número (INT26087) y el albarán por su id de OneDrive.
"""
import hmac
import json
from datetime import date

from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from ..forms import AlbaranForm
from ..lector import lanzar_lectura
from ..models import Albaran, Proyecto, Usuario

__all__ = ['api_trabajo', 'api_albaran']

# Lo que puede llegar como tipo desde Notion: el código o el nombre
TIPOS_API = {'OBR': 'OBR', 'OBRA': 'OBR', 'INT': 'INT', 'INTERVENCION': 'INT', 'INTERVENCIÓN': 'INT',
             'MAN': 'MAN', 'MANTENIMIENTO': 'MAN', 'URG': 'URG', 'URGENCIA': 'URG',
             'ING': 'ING', 'INGENIERIA': 'ING', 'INGENIERÍA': 'ING'}

# Usuario que figura como autor de lo que entra por n8n. No puede iniciar sesión
USUARIO_AUTOMATICO = 'automatico'


def usuario_automatico():
    usuario, creado = Usuario.objects.get_or_create(
        username=USUARIO_AUTOMATICO,
        defaults={'first_name': 'Automático', 'last_name': '(n8n)', 'rol': Usuario.OFICINA,
                  'is_active': False, 'password': make_password(None)})
    return usuario


def clave_correcta(request):
    clave = settings.API_TOKEN
    cabecera = request.headers.get('Authorization', '')
    if not clave or not cabecera.startswith('Bearer '):
        return False
    return hmac.compare_digest(cabecera.removeprefix('Bearer ').strip(), clave)


def api(vista):
    """Solo POST, sin CSRF (no hay sesión ni cookies) y con la clave de n8n."""
    @csrf_exempt
    @require_POST
    def envoltura(request, *args, **kwargs):
        if not clave_correcta(request):
            return JsonResponse({'error': 'Clave incorrecta'}, status=401)
        return vista(request, *args, **kwargs)
    return envoltura


def normalizar_numero(numero):
    # «int 26087 » -> «INT26087»
    return ''.join(str(numero or '').split()).upper()


@api
def api_trabajo(request):
    """Crea el trabajo de una intervención de Notion. JSON:
    {"numero": "INT26087", "nombre": "FV Baterías Sa Sinia", "cliente": "Stephan Herman",
     "tipo": "Obra", "fecha_inicio": "2026-12-21", "descripcion": "...", "estado": "TER", "fecha_fin": "2026-12-28"}
    «estado» (PRE, PRO, TER o REC; si falta, en proceso) y «fecha_fin» solo cuentan al crearlo.
    Si no hay ningún trabajo con ese número lo crea (201). Si ya existe y lo creó n8n, le pone el nombre y el
    cliente que tenga ahora en Notion (n8n lo llama cada vez que se edita la página, también a medio escribir);
    si lo creó Oficina a mano, no lo toca (200)."""
    try:
        datos = json.loads(request.body or b'{}')
    except ValueError:
        return JsonResponse({'error': 'El cuerpo no es JSON'}, status=400)
    numero = normalizar_numero(datos.get('numero'))
    nombre = str(datos.get('nombre') or '').strip()
    if not numero or not nombre:
        return JsonResponse({'error': 'Faltan «numero» y «nombre»'}, status=400)

    cliente = str(datos.get('cliente') or '').strip()[:150]
    nombre_completo = f'{numero} · {nombre}'[:150]
    existente = Proyecto.objects.filter(numero=numero).select_related('creado_por').first()
    if not existente:
        # Trabajo creado a mano antes de que hubiera campo Número («INT26087 · ...»): se le pone el número
        # en vez de crear otro igual. «INT26034.02 ...» no vale para INT26034
        for candidato in Proyecto.objects.filter(numero='', nombre__istartswith=numero):
            siguiente = candidato.nombre[len(numero):len(numero) + 1]
            if not siguiente or (not siguiente.isalnum() and siguiente != '.'):
                candidato.numero = numero
                candidato.save(update_fields=['numero'])
                return JsonResponse({'id': candidato.pk, 'creado': False, 'actualizado': True})
    if existente:
        actualizado = False
        if (existente.creado_por and existente.creado_por.username == USUARIO_AUTOMATICO
                and (existente.nombre, existente.cliente) != (nombre_completo, cliente)):
            existente.nombre, existente.cliente = nombre_completo, cliente
            existente.save(update_fields=['nombre', 'cliente'])
            actualizado = True
        return JsonResponse({'id': existente.pk, 'creado': False, 'actualizado': actualizado})

    tipo = TIPOS_API.get(str(datos.get('tipo') or '').strip().upper(), 'INT')
    try:
        fecha = date.fromisoformat(str(datos.get('fecha_inicio'))[:10]) if datos.get('fecha_inicio') else date.today()
        fecha_fin = date.fromisoformat(str(datos.get('fecha_fin'))[:10]) if datos.get('fecha_fin') else None
    except ValueError:
        return JsonResponse({'error': '«fecha_inicio» y «fecha_fin» tienen que ser AAAA-MM-DD'}, status=400)
    estado = str(datos.get('estado') or 'PRO').strip().upper()
    if estado not in dict(Proyecto.ESTADOS):
        return JsonResponse({'error': '«estado» tiene que ser PRE, PRO, TER o REC'}, status=400)
    if estado != 'TER':
        fecha_fin = None
    elif fecha_fin and fecha_fin < fecha:
        return JsonResponse({'error': '«fecha_fin» no puede ser anterior a «fecha_inicio»'}, status=400)
    # El nombre lleva delante el número, como los trabajos creados a mano: «INT26087 · FV Baterías Sa Sinia»
    proyecto = Proyecto.objects.create(
        numero=numero, nombre=nombre_completo, cliente=cliente,
        tipo=tipo, fecha_inicio=fecha, estado=estado, fecha_fin=fecha_fin, descripcion=str(datos.get('descripcion') or '').strip(),
        creado_por=usuario_automatico())
    return JsonResponse({'id': proyecto.pk, 'creado': True}, status=201)


@api
def api_albaran(request):
    """Sube un albarán. Formulario multipart: archivo=<PDF o foto>, origen=<id del archivo en OneDrive>,
    numero=INT26087 (opcional), descripcion (opcional), tipo (ALB/FOT).
    Sin número, Claude busca la obra dentro del PDF al leerlo (y descarta lo que no sea un albarán).
    200 si ese origen ya estaba subido, 201 si se ha subido, 404 si se da un número que no existe."""
    numero = normalizar_numero(request.POST.get('numero'))
    proyecto = Proyecto.objects.filter(numero=numero).first() if numero else None
    if numero and not proyecto:
        return JsonResponse({'error': f'No hay ningún trabajo con el número «{numero}»'}, status=404)

    origen = request.POST.get('origen', '').strip()[:200]
    if origen:
        ya_subido = Albaran.objects.filter(origen=origen).first()
        if ya_subido:
            return JsonResponse({'id': ya_subido.pk, 'creado': False})

    datos = {'tipo': request.POST.get('tipo') or 'ALB', 'descripcion': request.POST.get('descripcion', '')[:120]}
    formulario = AlbaranForm(datos, request.FILES)
    if not formulario.is_valid():
        return JsonResponse({'error': formulario.errors.get_json_data()}, status=400)
    albaran = formulario.save(commit=False)
    albaran.proyecto = proyecto
    albaran.subido_por = usuario_automatico()
    albaran.origen = origen
    albaran.save()
    lanzar_lectura(albaran)
    return JsonResponse({'id': albaran.pk, 'creado': True, 'proyecto': proyecto.pk if proyecto else None}, status=201)
