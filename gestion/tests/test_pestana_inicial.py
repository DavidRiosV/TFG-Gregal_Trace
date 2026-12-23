"""Con qué pestaña se abre la ficha de un trabajo."""
from django.urls import reverse

from .base import PruebaBase


class PestanaInicial(PruebaBase):
    def pestana(self, usuario, proyecto):
        self.client.force_login(usuario)
        return self.client.get(reverse('detalle_proyecto', args=[proyecto.pk])).context['pestana']

    def test_oficina_abre_por_balance(self):
        self.assertEqual(self.pestana(self.oficina, self.obra), 'economia')
        self.assertEqual(self.pestana(self.oficina, self.terminada), 'economia')

    def test_los_operarios_siguen_igual(self):
        self.assertEqual(self.pestana(self.peon, self.obra), 'horas')
        self.assertEqual(self.pestana(self.peon, self.terminada), 'apuntes')

    def test_horas_con_errores_vuelve_a_horas(self):
        self.client.force_login(self.oficina)
        respuesta = self.client.post(reverse('detalle_proyecto', args=[self.obra.pk]), {'apunte': 'horas'})
        self.assertEqual(respuesta.context['pestana'], 'horas')
