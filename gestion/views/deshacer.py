"""Botón «Deshacer» del aviso que sale al borrar algo."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .. import deshacer as borrados

__all__ = ['deshacer']


@require_POST
@login_required
def deshacer(request):
    error = borrados.recuperar(request, request.POST.get('clave', ''))
    if error:
        messages.error(request, error)
    else:
        messages.success(request, 'Deshecho: vuelve a estar como antes.')
    volver = request.POST.get('volver', '')
    if not url_has_allowed_host_and_scheme(volver, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        volver = 'index'
    return redirect(volver)
