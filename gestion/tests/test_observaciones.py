from django.urls import reverse

from .base import PruebaBase


class Observaciones(PruebaBase):
    """Las notas de un trabajo se llaman «Observaciones» en la ficha."""

    def test_ficha_y_mensajes(self):
        self.client.force_login(self.peon)
        url = reverse('detalle_proyecto', args=[self.obra.pk])
        ficha = self.client.get(url)
        self.assertContains(ficha, '<span>Observaciones</span>')
        self.assertContains(ficha, 'Todavía no hay observaciones.')
        self.assertNotContains(ficha, '<span>Notas</span>')
        respuesta = self.client.post(url, {'apunte': 'nota', 'texto': 'Falta el cuadro'}, follow=True)
        self.assertContains(respuesta, 'Observación añadida al proyecto.')
        self.assertContains(respuesta, 'Falta el cuadro')
