"""Aviso legal, privacidad y cookies. Es pública (se enlaza desde el login): la LSSI y el RGPD
piden que esta información se pueda consultar antes de entrar."""
from django.shortcuts import render

__all__ = ['legal']


def legal(request):
    return render(request, 'gestion/legal.html')
