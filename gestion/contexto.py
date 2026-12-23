"""Variables que llegan a todas las plantillas (context processor)."""
from django.utils.functional import SimpleLazyObject

from . import clasificador, microsoft


def ajustes(request):
    # El botón «Entrar con Microsoft» solo sale si está configurado en el .env
    return {'microsoft_activo': microsoft.configurado(),
            # Contador del menú: solo se consulta si la plantilla lo usa (el menú de Oficina)
            'num_por_revisar': SimpleLazyObject(lambda: clasificador.propuestas_pendientes().count())}
