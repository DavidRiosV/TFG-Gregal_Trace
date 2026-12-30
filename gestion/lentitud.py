"""Aviso de páginas lentas o muy pesadas, para enterarse antes de que se note. En el servidor:
    docker compose logs web | grep "Página lenta"
"""
import logging
import time

registro = logging.getLogger(__name__)

SEGUNDOS = 1
# Sin comprimir. Con más de esto, el navegador de un móvil ya va a tirones
MAXIMO_KB = 1000


class AvisoDePaginaLenta:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        inicio = time.monotonic()
        respuesta = self.get_response(request)
        tarda = time.monotonic() - inicio
        # Los archivos (albaranes, fotos) no son páginas: solo cuenta lo que pesa el HTML
        es_html = not respuesta.streaming and respuesta.get('Content-Type', '').startswith('text/html')
        kb = len(respuesta.content) // 1024 if es_html else 0
        if tarda >= SEGUNDOS or kb >= MAXIMO_KB:
            # La dirección, sin lo buscado: puede llevar el nombre de un cliente
            registro.warning('Página lenta: %.1f s, %d KB, %s %s', tarda, kb, request.method, request.path)
        return respuesta
