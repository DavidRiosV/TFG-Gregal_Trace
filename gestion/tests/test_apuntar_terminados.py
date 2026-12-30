"""Apuntar en un trabajo ya terminado lo que se olvidó."""
import json
from decimal import Decimal

from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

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

    def pedir(self, cuerpo=None, clave='clave'):
        return self.client.post(reverse('api_apuntes_terminados'), json.dumps(cuerpo) if cuerpo else '', content_type='application/json',
                                headers={'authorization': f'Bearer {clave}'})

    def test_oficina_lo_ve_en_el_inicio_hasta_pulsar_visto(self):
        self.horas(self.oficial)
        apunte = Consumo.objects.get()
        visto = reverse('terminados_visto', args=[self.terminada.pk])
        self.assertNotContains(self.client.get(reverse('index')), 'Apuntado en trabajos terminados')   # el operario no
        self.assertEqual(self.client.post(visto, {'hasta': apunte.pk}).status_code, 302)
        self.assertTrue(Consumo.objects.get().por_ver)
        self.client.force_login(self.oficina)
        self.assertContains(self.client.get(reverse('index')), 'Pablo: 2 h de')
        self.client.post(visto, {'hasta': apunte.pk - 1})   # entró después de cargar la página: sigue por ver
        self.assertTrue(Consumo.objects.get().por_ver)
        self.client.post(visto, {'hasta': apunte.pk})
        self.assertNotContains(self.client.get(reverse('index')), 'Apuntado en trabajos terminados')

    def test_no_se_avisa_de_lo_de_oficina_ni_de_los_trabajos_en_proceso(self):
        self.horas(self.oficina)
        self.ficha = reverse('detalle_proyecto', args=[self.obra.pk])
        self.horas(self.oficial)
        self.assertEqual(Consumo.objects.count(), 2)
        self.assertFalse(Consumo.objects.filter(por_ver=True).exists())

    def test_el_operario_corrige_lo_suyo_hasta_que_oficina_lo_ve(self):
        self.horas(self.oficial)
        apunte = Consumo.objects.get()
        editar = reverse('consumo_editar', args=[apunte.pk])
        self.assertContains(self.client.get(self.ficha), editar)
        Consumo.objects.update(avisado=timezone.now())
        self.client.post(editar, {'material': self.hora_oficial.pk, 'campo': self.electricidad.pk, 'cantidad': '3.00', 'fecha': '2026-12-30'})
        apunte.refresh_from_db()
        self.assertEqual((apunte.cantidad, apunte.por_ver, apunte.avisado), (Decimal('3.00'), True, None))
        Consumo.objects.update(por_ver=False)
        self.client.post(reverse('consumo_eliminar', args=[apunte.pk]))
        self.assertTrue(Consumo.objects.exists())

    @override_settings(API_TOKEN='clave')
    def test_el_correo_sale_una_vez(self):
        self.horas(self.oficial)
        self.client.logout()
        self.assertEqual(self.pedir(clave='otra').status_code, 401)
        datos = self.pedir().json()
        self.assertEqual((datos['total'], datos['trabajos'][0]['nombre'], datos['trabajos'][0]['apuntes'][0]['quien']),
                         (1, self.terminada.nombre, Consumo.objects.get().trabajador.get_full_name()))
        self.assertEqual(self.pedir({'avisados': datos['ids']}).json(), {'avisados': 1})
        self.assertEqual(self.pedir().json()['total'], 0)
        self.assertTrue(Consumo.objects.get().por_ver)   # en el Inicio sigue hasta que lo vean
        self.assertEqual(self.pedir({'avisados': 'no'}).status_code, 400)
