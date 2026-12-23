"""Lista de ingresos de un trabajo: con su fecha, como las certificaciones y las subcontratas."""
from datetime import date
from decimal import Decimal
from importlib import import_module

from django.apps import apps
from django.urls import reverse

from gestion.economia import resumen
from gestion.models import Certificacion, Ingreso, Proyecto

from .base import PruebaBase


class ListaDeIngresos(PruebaBase):
    def setUp(self):
        self.ficha = reverse('detalle_proyecto', args=[self.obra.pk])

    def apuntar(self, importe, fecha='2026-05-31'):
        return self.client.post(self.ficha, {'apunte': 'ingreso', 'fecha': fecha, 'importe': importe, 'concepto': 'Factura 1'},
                                follow=True)

    def test_apuntar_editar_y_borrar(self):
        self.client.force_login(self.oficina)
        self.assertContains(self.apuntar('250'), 'Ingreso de 250,00 € apuntado.')
        self.apuntar('100', '2026-06-30')
        self.assertEqual(resumen(self.obra).ingreso_real, Decimal('350'))
        ingreso = Ingreso.objects.get(importe=250)
        self.assertEqual((ingreso.fecha, ingreso.creado_por), (date(2026, 5, 31), self.oficina))
        self.assertContains(self.client.get(self.ficha), '31/05/2026 · Factura 1')
        self.client.post(reverse('economia_editar', args=['ingreso', ingreso.pk]), {'fecha': '2026-05-30', 'importe': '300'})
        self.assertEqual(resumen(self.obra).ingreso_real, Decimal('400'))
        self.client.post(reverse('economia_eliminar', args=['ingreso', ingreso.pk]))
        self.assertEqual(resumen(self.obra).ingreso_real, Decimal('100'))

    def test_importe_no_valido(self):
        self.client.force_login(self.oficina)
        self.assertContains(self.apuntar('0'), 'El importe tiene que ser mayor que 0.')
        self.assertFalse(Ingreso.objects.exists())

    def test_con_certificaciones_no_se_suman(self):
        Certificacion.objects.create(proyecto=self.obra, importe=Decimal('400'))
        Ingreso.objects.create(proyecto=self.obra, importe=Decimal('250'))
        self.assertEqual(resumen(self.obra).ingreso_real, Decimal('400'))
        self.client.force_login(self.oficina)
        self.assertContains(self.client.get(self.ficha), 'estos ingresos no se suman')

    def test_el_operario_no_puede(self):
        ingreso = Ingreso.objects.create(proyecto=self.obra, importe=Decimal('250'))
        self.client.force_login(self.oficial)
        self.apuntar('10')
        self.client.post(reverse('economia_eliminar', args=['ingreso', ingreso.pk]))
        self.assertEqual(list(Ingreso.objects.values_list('importe', flat=True)), [Decimal('250')])

    def test_la_migracion_pasa_el_ingreso_antiguo(self):
        Proyecto.objects.filter(pk=self.obra.pk).update(ingreso=Decimal('500'), fecha_inicio=date(2026, 3, 1), fecha_fin=date(2026, 3, 20))
        Proyecto.objects.filter(pk=self.terminada.pk).update(ingreso=Decimal('80'), fecha_inicio=date(2026, 2, 1), fecha_fin=None)
        import_module('gestion.migrations.0020_pasar_ingresos').pasar_a_la_lista(apps, None)
        self.assertEqual(set(Ingreso.objects.values_list('proyecto', 'importe', 'fecha')),
                         {(self.obra.pk, Decimal('500'), date(2026, 3, 20)), (self.terminada.pk, Decimal('80'), date(2026, 2, 1))})
