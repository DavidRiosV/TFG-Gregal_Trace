"""Apuntar en un trabajo ya terminado lo que se olvidó."""
from decimal import Decimal

from django.urls import reverse

from gestion.models import Consumo, Proyecto

from .base import PruebaBase


class ApuntarEnTerminados(PruebaBase):
    def setUp(self):
        self.ficha = reverse('detalle_proyecto', args=[self.terminada.pk])

    def horas(self, usuario, **datos):
        self.client.force_login(usuario)
        return self.client.post(self.ficha, {'apunte': 'horas', 'material': self.hora_oficial.pk, 'campo': self.electricidad.pk,
                                             'cantidad': '2.00', 'fecha': '2026-12-30', **datos}, follow=True)

    def apunte(self, trabajador):
        return Consumo.objects.create(proyecto=self.terminada, material=self.hora_oficial, trabajador=trabajador,
                                      campo=self.electricidad, cantidad=1, precio_unitario=10)

    def test_el_operario_apunta_y_repite(self):
        self.assertContains(self.horas(self.oficial), 'Apuntado: 2 h')
        apunte = Consumo.objects.get()
        self.assertEqual((apunte.proyecto, apunte.trabajador, apunte.cantidad), (self.terminada, self.oficial, Decimal('2.00')))
        self.client.post(reverse('consumo_repetir', args=[apunte.pk]))
        self.assertEqual(Consumo.objects.count(), 2)

    def test_el_trabajo_sigue_terminado(self):
        self.horas(self.oficial)
        self.terminada.refresh_from_db()
        self.assertEqual(self.terminada.estado, 'TER')

    def test_se_avisa_de_que_esta_terminado(self):
        self.client.force_login(self.oficial)
        self.assertContains(self.client.get(self.ficha), 'Apunta aquí solo las horas que faltaban')

    def test_oficina_apunta_material(self):
        self.client.force_login(self.oficina)
        self.client.post(self.ficha, {'apunte': 'material', 'categoria': self.tuberia.categoria_id, 'material': self.tuberia.pk,
                                      'cantidad': '2', 'fecha': '2026-12-30'})
        self.assertEqual(Consumo.objects.get().material, self.tuberia)

    def test_el_operario_no_apunta_material_ni_cambia_lo_que_ya_estaba(self):
        apunte = self.apunte(self.oficial)
        self.client.force_login(self.oficial)
        self.client.post(self.ficha, {'apunte': 'material', 'categoria': self.tuberia.categoria_id, 'material': self.tuberia.pk,
                                      'cantidad': '2', 'fecha': '2026-12-30'})
        self.client.post(reverse('consumo_eliminar', args=[apunte.pk]))
        self.assertEqual(list(Consumo.objects.all()), [apunte])
        self.assertNotContains(self.client.get(self.ficha), reverse('consumo_editar', args=[apunte.pk]))

    def test_oficina_corrige_un_apunte(self):
        apunte = self.apunte(self.oficial)
        self.client.force_login(self.oficina)
        self.client.post(reverse('consumo_eliminar', args=[apunte.pk]))
        self.assertFalse(Consumo.objects.exists())

    def test_en_los_rechazados_no(self):
        Proyecto.objects.filter(pk=self.terminada.pk).update(estado='REC')
        self.horas(self.oficina)
        self.assertFalse(Consumo.objects.exists())
