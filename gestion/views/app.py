"""App instalable (PWA): el service worker y la página «Sin conexión». Y la página de entrar."""
from django.contrib import messages
from django.contrib.auth.views import LoginView
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache


@never_cache
def service_worker(request):
    # Se sirve desde /sw.js (no desde /static/) para que su alcance sea toda la web.
    # never_cache: Cloudflare guarda los .js, y así los móviles reciben los cambios enseguida
    return render(request, 'gestion/sw.js', content_type='application/javascript')


def sin_conexion(request):
    # Página independiente que el service worker guarda en el móvil para enseñarla sin cobertura
    return render(request, 'gestion/sin_conexion.html')


class EntrarView(LoginView):
    """El login de Django, con un cambio: si alguien que ya ha iniciado sesión llega aquí es porque
    ha abierto una página sin permiso (por ejemplo, un operario en una URL de Oficina).
    En vez de enseñarle el login como si se le hubiera cerrado la sesión, se le lleva al inicio con un aviso."""

    def get(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            if request.GET.get('next'):
                messages.warning(request, 'Esa sección es solo para Oficina.')
            return redirect('index')
        return super().get(request, *args, **kwargs)
