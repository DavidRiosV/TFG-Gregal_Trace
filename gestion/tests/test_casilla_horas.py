"""Casilla «Horas» de la ficha: en euros para Oficina (trabajadores y subcontratas) y en horas para los operarios."""
from decimal import Decimal

from django.urls import reverse

from gestion.models import Consumo, GastoSubcontrata

from .base import PruebaBase, subcontrata


class CasillaHoras(PruebaBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        Consumo.objects.create(proyecto=cls.obra, material=cls.hora_oficial, trabajador=cls.oficial,
                               cantidad=Decimal('4.5'), precio_unitario=Decimal('30'))
        Consumo.objects.create(proyecto=cls.obra, material=cls.tuberia, trabajador=cls.oficina,
                               cantidad=Decimal('10'), precio_unitario=Decimal('7'))   # el material no cuenta aquí
        GastoSubcontrata.objects.create(proyecto=cls.obra, empresa=subcontrata('Energy'), importe=Decimal('1600'))
        cls.url = reverse('detalle_proyecto', args=[cls.obra.pk])

    def test_oficina_la_ve_en_euros(self):
        self.client.force_login(self.oficina)
        respuesta = self.client.get(self.url)
        self.assertContains(respuesta, '<span class="indicador__valor">1.735,00 €</span>')
        self.assertContains(respuesta, '4 h 30 min · trab. 135 € · subc. 1.600 €')

    def test_los_operarios_siguen_viendo_horas(self):
        self.client.force_login(self.oficial)
        respuesta = self.client.get(self.url)
        self.assertContains(respuesta, '<span class="indicador__valor">4 h 30 min</span>')
        self.assertNotContains(respuesta, '1.735')
        self.assertNotContains(respuesta, 'trab. ')
