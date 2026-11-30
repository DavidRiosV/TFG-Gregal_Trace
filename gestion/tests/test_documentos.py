"""Parte de trabajo en PDF con la plantilla de Gregal."""
from datetime import date
from decimal import Decimal

from django.urls import reverse

from gestion.models import Consumo, Nota

from .base import PruebaBase


class ParteDeTrabajo(PruebaBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        Consumo.objects.create(proyecto=cls.obra, material=cls.tuberia, trabajador=cls.oficina,
                               cantidad=Decimal('12.5'), precio_unitario=Decimal('3.40'), fecha=date(2026, 3, 5))
        Consumo.objects.create(proyecto=cls.obra, material=cls.hora_oficial, trabajador=cls.oficial,
                               cantidad=Decimal('2.5'), precio_unitario=Decimal('30'), fecha=date(2026, 3, 5))
        Nota.objects.create(proyecto=cls.obra, autor=cls.oficial, texto='Se deja la llave de paso cerrada.')

    def descargar(self, usuario, extra=''):
        self.client.force_login(usuario)
        return self.client.get(reverse('parte_pdf', args=[self.obra.pk]) + extra)

    def test_el_operario_descarga_el_parte_sin_precios(self):
        respuesta = self.descargar(self.oficial, '?importes=1')     # pide importes, pero no tiene permiso
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta['Content-Type'], 'application/pdf')
        self.assertTrue(respuesta.content.startswith(b'%PDF'))
        self.assertNotIn('interno', respuesta['Content-Disposition'])

    def test_oficina_descarga_el_interno_con_importes(self):
        respuesta = self.descargar(self.oficina, '?importes=1')
        self.assertTrue(respuesta.content.startswith(b'%PDF'))
        self.assertIn('-interno.pdf', respuesta['Content-Disposition'])
        # El interno lleva más contenido (precios y resumen) que el del cliente
        self.assertGreater(len(respuesta.content), len(self.descargar(self.oficina).content))

    def test_sin_sesion_no_se_descarga(self):
        respuesta = self.client.get(reverse('parte_pdf', args=[self.obra.pk]))
        self.assertEqual(respuesta.status_code, 302)

    def test_la_ficha_tiene_el_boton(self):
        self.client.force_login(self.oficial)
        self.assertContains(self.client.get(reverse('detalle_proyecto', args=[self.obra.pk])), 'Parte (PDF)')
