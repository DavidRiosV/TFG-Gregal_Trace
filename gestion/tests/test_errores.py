"""Páginas propias de los errores (500, 404 y 403), con el aspecto de Gregal en vez de las de Django."""
from unittest.mock import patch

from django.core.exceptions import PermissionDenied
from django.db import OperationalError
from django.template.loader import render_to_string
from django.test import Client
from django.urls import reverse

from .base import PruebaBase


class PaginasDeError(PruebaBase):
    def setUp(self):
        # Sin esto, el cliente de pruebas lanza el error en vez de enseñar la página
        self.client = Client(raise_request_exception=False)
        self.client.force_login(self.oficina)

    def con_error(self, error):
        with patch('gestion.views.contactos.filas_de_contactos', side_effect=error):
            return self.client.get(reverse('contactos'))

    def test_500(self):
        with self.assertLogs('django.request', 'ERROR'):
            respuesta = self.con_error(ValueError('detalle interno'))
        self.assertContains(respuesta, 'Algo ha fallado', status_code=500)
        self.assertContains(respuesta, 'Volver a intentarlo', status_code=500)
        self.assertNotContains(respuesta, 'detalle interno', status_code=500)

    def test_500_sin_base_de_datos(self):
        # Mientras el servidor se reinicia: ni siquiera se puede saber quién ha entrado
        with self.assertLogs('django.request', 'ERROR'), \
                patch('django.contrib.sessions.backends.db.SessionStore.load', side_effect=OperationalError):
            respuesta = self.client.get(reverse('index'))
        self.assertContains(respuesta, 'Algo ha fallado', status_code=500)

    def test_500_no_consulta_nada(self):
        with self.assertNumQueries(0):
            self.assertIn('Algo ha fallado', render_to_string('500.html'))

    def test_404(self):
        for url in ('/no-existe/', reverse('detalle_proyecto', args=[99999])):
            self.assertContains(self.client.get(url), 'Esta página no existe', status_code=404)
        self.client.logout()
        self.assertContains(self.client.get('/no-existe/'), 'Esta página no existe', status_code=404)

    def test_403(self):
        self.assertContains(self.con_error(PermissionDenied), 'No tienes permiso', status_code=403)

    def test_403_formulario_caducado(self):
        estricto = Client(enforce_csrf_checks=True)
        self.assertContains(estricto.post(reverse('login'), {}), 'ha caducado', status_code=403)
