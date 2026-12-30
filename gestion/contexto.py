"""Variables que llegan a todas las plantillas (context processor)."""
from django.utils.functional import SimpleLazyObject

from . import clasificador, microsoft


# Menú de Oficina: cada grupo con sus apartados, los mismos en el ordenador y en la barra del móvil.
# Apartado: ruta, texto, icono y permisos que hacen falta. «Material/Precios» se marca también en los precios de las horas
MENU = [
    ('Materiales', 'materiales', [
        ('lista_materiales', 'Material/Precios', 'euro', ['change_material'], ['materiales', 'precios_horas']),
        ('almacen', 'Almacén', 'almacen', ['change_material'], ['almacen']),
        ('materiales_por_revisar', 'Por revisar', 'hecho', ['change_albaran', 'add_material'], ['por_revisar']),
        ('lista_albaranes', 'Albaranes', 'albaran', ['change_albaran'], ['albaranes']),
    ]),
    ('Dinero', 'euro', [
        ('facturas', 'Facturas', 'factura', ['change_material'], ['facturas']),
        ('tesoreria', 'Tesorería', 'euro', ['change_material'], ['tesoreria']),
        ('estadisticas', 'Balance', 'grafica', ['change_proyecto', 'change_material'], ['estadisticas']),
        ('presupuestos', 'Presupuestos', 'presupuesto', ['change_proyecto'], ['presupuestos']),
    ]),
    ('Empresa', 'personas', [
        ('calendario', 'Calendario', 'cita', ['change_proyecto'], ['calendario']),
        ('lista_citas', 'Citas', 'agenda', ['change_cita'], ['citas']),
        ('contactos', 'Contactos', 'agenda', ['change_material'], ['contactos']),
        ('lista_empleados', 'Empleados', 'personas', ['view_usuario'], ['empleados']),
        ('lista_vehiculos', 'Vehículos', 'vehiculo', ['view_vehiculo'], ['vehiculos']),
        ('panel', 'Herramientas web', 'chispa', ['change_proyecto'], ['panel']),
    ]),
]


def menu_de(usuario):
    """Los grupos del menú con los apartados que puede abrir; un grupo sin ninguno no sale."""
    grupos = []
    for titulo, icono, apartados in MENU:
        suyos = [{'ruta': ruta, 'texto': texto, 'icono': dibujo, 'secciones': secciones}
                 for ruta, texto, dibujo, permisos, secciones in apartados
                 if usuario.has_perms([f'gestion.{permiso}' for permiso in permisos])]
        if suyos:
            grupos.append({'titulo': titulo, 'icono': icono, 'apartados': suyos,
                           'secciones': [s for apartado in suyos for s in apartado['secciones']]})
    return grupos


def ajustes(request):
    # El botón «Entrar con Microsoft» solo sale si está configurado en el .env
    return {'microsoft_activo': microsoft.configurado(),
            'grupos_menu': SimpleLazyObject(lambda: menu_de(request.user)),
            # Contador del menú: solo se consulta si la plantilla lo usa (el menú de Oficina)
            'num_por_revisar': SimpleLazyObject(lambda: clasificador.propuestas_pendientes().count())}
