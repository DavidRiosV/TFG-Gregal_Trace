"""Editar certificaciones (anticipos, cuotas) y gastos de subcontrata desde la ficha."""
from datetime import date
from decimal import Decimal

from django.urls import reverse

from gestion.economia import resumen
from gestion.models import Certificacion, GastoSubcontrata, Proyecto

from .base import PruebaBase, subcontrata


class EditarEconomia(PruebaBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.cobro = Certificacion.objects.create(proyecto=cls.obra, importe=Decimal('400'), fecha=date(2026, 3, 31))
        cls.gasto = GastoSubcontrata.objects.create(proyecto=cls.obra, empresa=subcontrata('Pladur'), importe=Decimal('300'),
                                                    fecha=date(2026, 4, 10))
        cls.ficha = reverse('detalle_proyecto', args=[cls.obra.pk])
        cls.url_cobro = reverse('economia_editar', args=['certificacion', cls.cobro.pk])
        cls.url_gasto = reverse('gasto_subcontrata_editar', args=[cls.gasto.pk])

    def test_la_ficha_enlaza_a_editar(self):
        self.client.force_login(self.oficina)
        respuesta = self.client.get(self.ficha)
        self.assertContains(respuesta, self.url_cobro)
        # Las subcontratas se cambian en su apartado
        self.assertContains(respuesta, reverse('subcontratas') + f'?proyecto={self.obra.pk}')
        self.assertNotContains(respuesta, 'value="subcontrata"')

    def test_editar_la_certificacion_cambia_los_ingresos(self):
        self.client.force_login(self.oficina)
        self.assertContains(self.client.get(self.url_cobro), 'value="2026-03-31"')   # sale con lo que ya tenía
        respuesta = self.client.post(self.url_cobro, {'fecha': '2026-04-01', 'importe': '550.50', 'concepto': 'Nº 1'})
        self.assertRedirects(respuesta, self.ficha + '#economia', fetch_redirect_response=False)
        self.cobro.refresh_from_db()
        self.assertEqual((self.cobro.fecha, self.cobro.concepto), (date(2026, 4, 1), 'Nº 1'))
        self.assertEqual(resumen(self.obra).ingreso_real, Decimal('550.50'))
        self.assertEqual(self.obra.certificaciones.count(), 1)

    def test_editar_la_subcontrata_cambia_el_coste(self):
        self.client.force_login(self.oficina)
        self.client.post(self.url_gasto, {'trabajo': self.obra.nombre, 'forma': 'FAC', 'fecha': '2026-04-10',
                                          'empresa': 'Pladur SL', 'importe': '1600', 'concepto': ''})
        self.gasto.refresh_from_db()
        self.assertEqual(self.gasto.empresa.nombre, 'Pladur SL')
        self.assertEqual(resumen(self.obra).gastado, Decimal('1600'))
        self.assertEqual(self.obra.subcontratas.count(), 1)

    def test_un_importe_no_valido_no_se_guarda(self):
        self.client.force_login(self.oficina)
        respuesta = self.client.post(self.url_gasto, {'trabajo': self.obra.nombre, 'forma': 'FAC', 'fecha': '2026-04-10',
                                                      'empresa': 'Pladur', 'importe': '0'})
        self.assertContains(respuesta, 'El importe tiene que ser mayor que 0.')
        self.gasto.refresh_from_db()
        self.assertEqual(self.gasto.importe, Decimal('300'))

    def test_usa_el_nombre_de_cada_tipo(self):
        self.client.force_login(self.oficina)
        for tipo, titulo in (('OBR', 'Editar certificación'), ('INT', 'Editar anticipo'), ('MAN', 'Editar cuota')):
            Proyecto.objects.filter(pk=self.obra.pk).update(tipo=tipo)
            self.assertContains(self.client.get(self.url_cobro), titulo)

    def test_el_operario_no_puede_editar(self):
        self.client.force_login(self.oficial)
        self.client.post(self.url_cobro, {'fecha': '2026-04-01', 'importe': '1'})
        self.client.post(self.url_gasto, {'trabajo': self.obra.nombre, 'forma': 'FAC', 'fecha': '2026-04-01', 'empresa': 'X', 'importe': '1'})
        self.cobro.refresh_from_db()
        self.gasto.refresh_from_db()
        self.assertEqual((self.cobro.importe, self.gasto.importe), (Decimal('400'), Decimal('300')))
