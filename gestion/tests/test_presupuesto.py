"""Presupuesto en Balance: casilla con el total e importe fijo que se cambia con el lápiz."""
from decimal import Decimal

from django.urls import reverse

from gestion.models import Proyecto

from .base import PruebaBase


class Presupuesto(PruebaBase):
    def setUp(self):
        self.ficha = reverse('detalle_proyecto', args=[self.obra.pk])
        self.editar = reverse('economia_editar', args=['presupuesto', self.obra.pk])

    def poner(self, importe):
        Proyecto.objects.filter(pk=self.obra.pk).update(presupuesto=importe)

    def test_sin_presupuesto_se_anade(self):
        self.client.force_login(self.oficina)
        respuesta = self.client.get(self.ficha)
        self.assertContains(respuesta, 'Añadir presupuesto')
        self.assertNotContains(respuesta, self.editar)
        self.client.post(self.ficha, {'apunte': 'economia', 'presupuesto': '9900'})
        self.obra.refresh_from_db()
        self.assertEqual(self.obra.presupuesto, Decimal('9900'))

    def test_con_presupuesto_sale_fijo_y_se_cambia_con_el_lapiz(self):
        self.poner(Decimal('9900'))
        self.client.force_login(self.oficina)
        respuesta = self.client.get(self.ficha)
        self.assertContains(respuesta, 'Total acordado')
        self.assertContains(respuesta, '9.900,00 €')
        self.assertNotContains(respuesta, 'name="presupuesto"')
        self.assertContains(respuesta, self.editar)
        self.assertContains(self.client.get(self.editar), 'value="9900.00"')
        self.assertRedirects(self.client.post(self.editar, {'presupuesto': '10500'}), self.ficha + '#economia',
                             fetch_redirect_response=False)
        self.obra.refresh_from_db()
        self.assertEqual(self.obra.presupuesto, Decimal('10500'))

    def test_no_admite_negativos_ni_a_los_operarios(self):
        self.poner(Decimal('9900'))
        self.client.force_login(self.oficina)
        self.assertContains(self.client.post(self.editar, {'presupuesto': '-1'}), 'No puede ser negativo.')
        self.client.force_login(self.oficial)
        self.client.post(self.editar, {'presupuesto': '1'})
        self.obra.refresh_from_db()
        self.assertEqual(self.obra.presupuesto, Decimal('9900'))

    def test_los_apuntes_van_antes_de_los_graficos(self):
        self.client.force_login(self.oficina)
        html = self.client.get(self.ficha).content.decode()
        self.assertLess(html.index('class="economia-apuntes"'), html.index('data-graficos-trabajo'))
