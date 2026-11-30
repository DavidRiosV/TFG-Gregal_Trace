"""Variables que llegan a todas las plantillas (context processor)."""
from . import microsoft


def ajustes(request):
    # El botón «Entrar con Microsoft» solo sale si está configurado en el .env
    return {'microsoft_activo': microsoft.configurado()}
