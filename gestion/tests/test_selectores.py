"""Selectores de fecha y hora (selectores.js): están en todas las páginas, también sin cobertura, y el campo sigue siendo el del navegador."""
import re

from django.urls import reverse

from .base import PruebaBase


class Selectores(PruebaBase):
    def version(self, texto):
        return re.search(r'js/selectores[^"\']*\.js["\' %}]*\?v=\d+', texto).group()

    def test_misma_version_en_la_app_y_sin_conexion(self):
        self.client.force_login(self.oficial)
        paginas = [self.client.get(reverse(nombre)).content.decode() for nombre in ('index', 'sin_conexion', 'service_worker')]
        self.assertEqual(len({self.version(pagina) for pagina in paginas}), 1)

    def test_sin_javascript_queda_el_campo_del_navegador(self):
        self.client.force_login(self.oficial)
        self.assertContains(self.client.get(reverse('detalle_proyecto', args=[self.obra.pk])), '<input type="date"')

    def test_la_hora_de_una_cita_tambien(self):
        self.client.force_login(self.oficina)
        self.assertContains(self.client.get(reverse('lista_citas')), '<input type="time"')
