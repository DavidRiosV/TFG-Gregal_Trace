"""Orden de los listados de trabajos: obras, intervenciones, mantenimientos, ingeniería y urgencias."""
from ..economia import completar, con_importes
from ..models import Proyecto, sin_tildes
from ..numeros import clave_numero, sin_numero
from .listas import datos_orden

# Por qué se ordena cada opción. None es «no lo tiene» y va siempre al final, en los dos sentidos
CLAVES = {
    'inicio': lambda p: p.fecha_inicio,
    'numero': lambda p: clave_numero(p.numero),
    'nombre': lambda p: sin_tildes(sin_numero(p.numero, p.nombre)).lower(),
    'cliente': lambda p: sin_tildes(p.cliente).lower() or None,
    'ingresos': lambda p: p.economia.ingreso_real,
    'gastos': lambda p: p.economia.gastado,
    'margen': lambda p: p.economia.margen,
}
# Con el sentido en el que empieza cada una: lo más reciente y los importes más altos, primero
OPCIONES = [('-inicio', 'Fecha de inicio'), ('nombre', 'Nombre'), ('cliente', 'Cliente')]
OPCIONES_IMPORTES = [('-ingresos', 'Ingresos'), ('-gastos', 'Gastos'), ('-margen', 'Margen')]
# Estos los trae ya hechos la consulta y no se pueden invertir
DE_LA_CONSULTA = {'cita': 'Próxima cita', 'fin': 'Último terminado'}
SENTIDOS = {
    'numero': 'por número, de menor a mayor', '-numero': 'por número, de mayor a menor',
    'cita': 'la cita más cercana, primero', 'fin': 'el último terminado, primero',
    'inicio': 'del más antiguo al más reciente', '-inicio': 'del más reciente al más antiguo',
    'nombre': 'por nombre, de la A a la Z', '-nombre': 'por nombre, de la Z a la A',
    'cliente': 'por cliente, de la A a la Z', '-cliente': 'por cliente, de la Z a la A',
    'ingresos': 'de menos a más ingresos', '-ingresos': 'de más a menos ingresos',
    'gastos': 'de menos a más gastos', '-gastos': 'de más a menos gastos',
    'margen': 'de menos a más margen', '-margen': 'de más a menos margen',
}


def poner_importes(proyectos):
    """Ingresos, gastos y margen de cada trabajo en proyecto.economia, en una sola consulta."""
    importes = {p.pk: completar(p) for p in con_importes(Proyecto.objects.filter(pk__in=[p.pk for p in proyectos]))}
    for proyecto in proyectos:
        proyecto.economia = importes[proyecto.pk]


def ordenar_trabajos(request, proyectos, de_entrada, tambien=''):
    """Ordena por ?orden=... «tambien» es el orden que ya trae la consulta, si se quiere ofrecer.
    Los importes solo los ve Oficina, así que solo Oficina ordena por ellos."""
    opciones = OPCIONES + (OPCIONES_IMPORTES if request.user.has_perm('gestion.change_material') else [])
    if tambien:
        opciones = [(tambien, DE_LA_CONSULTA[tambien])] + opciones
    if de_entrada == 'numero':
        opciones = [('numero', 'Número')] + opciones
    orden = request.GET.get('orden', '')
    if orden not in SENTIDOS or orden.lstrip('-') not in [codigo.lstrip('-') for codigo, _ in opciones]:
        orden = de_entrada

    campo = orden.lstrip('-')
    if campo in CLAVES:
        proyectos = list(proyectos)
        # El margen se calcula en Python, así que se ordena aquí y no en la base de datos
        if campo in ('ingresos', 'gastos', 'margen'):
            poner_importes(proyectos)
        clave = CLAVES[campo]
        con_dato = [p for p in proyectos if clave(p) is not None]
        sin_dato = [p for p in proyectos if clave(p) is None]
        proyectos = sorted(con_dato, key=clave, reverse=orden.startswith('-')) + sin_dato
    return proyectos, datos_orden(request, opciones, orden, SENTIDOS)
