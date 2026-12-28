"""Mantenimientos: cuánto sería cada mes si el importe se paga en 12 cuotas."""
from decimal import Decimal

from django.urls import reverse

from gestion.economia import en_cuotas
from gestion.models import Proyecto

from .base import PruebaBase


class DoceCuotas(PruebaBase):
    def ficha(self, **datos):
        Proyecto.objects.filter(pk=self.obra.pk).update(**datos)
        self.client.force_login(self.oficina)
        return self.client.get(reverse('detalle_proyecto', args=[self.obra.pk]))

    def test_las_cuotas_suman_el_importe(self):
        cuotas = en_cuotas(Decimal('1000'))
        self.assertEqual((cuotas['cuota'], cuotas['ultima']), (Decimal('83.33'), Decimal('83.37')))
        self.assertEqual(cuotas['cuota'] * 11 + cuotas['ultima'], Decimal('1000'))

    def test_sale_en_los_mantenimientos(self):
        self.assertContains(self.ficha(tipo='MAN', presupuesto=Decimal('14400')), '1.200,00 € al mes')
        self.assertNotContains(self.ficha(presupuesto=Decimal('14400')), 'la última')
        self.assertContains(self.ficha(presupuesto=Decimal('1000')), 'la última, 83,37 €')

    def test_no_sale_sin_importe_ni_en_otros_trabajos(self):
        self.assertNotContains(self.ficha(tipo='MAN', presupuesto=None), '€ al mes')
        for tipo in ('OBR', 'INT'):
            self.assertNotContains(self.ficha(tipo=tipo, presupuesto=Decimal('1200')), '€ al mes')
