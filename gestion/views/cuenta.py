"""Mi contraseña: cualquier usuario con sesión iniciada puede cambiar la suya.
Pide la contraseña actual y pasa los mismos validadores que al crear empleados (mínimo 10 caracteres...)."""
from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.shortcuts import redirect, render

from .comun import datos_menu

__all__ = ['cambiar_contrasena']


@login_required
def cambiar_contrasena(request):
    formulario = PasswordChangeForm(request.user, request.POST or None)
    formulario.fields['old_password'].label = 'Contraseña actual'
    if request.method == 'POST' and formulario.is_valid():
        usuario = formulario.save()
        # Sin esto, cambiar la contraseña cerraría la sesión en este dispositivo
        update_session_auth_hash(request, usuario)
        messages.success(request, 'Contraseña cambiada. La próxima vez entra con la nueva.')
        return redirect('index')
    return render(request, 'gestion/cambiar_contrasena.html', {
        'formulario': formulario,
        'nav_tipos': datos_menu(),
    })
