"""Correo cuando un trabajo se acerca a su presupuesto o lo pasa (lo manda n8n)."""
import json
from decimal import Decimal

from django.test import override_settings
from django.urls import reverse

from gestion.models import Consumo, Proyecto

from .base import PruebaBase


@override_settings(API_TOKEN='clave')
class AvisosMargen(PruebaBase):
    def setUp(self):
        self.presupuesto(1000)

    def presupuesto(self, importe):
        Proyecto.objects.filter(pk=self.obra.pk).update(presupuesto=Decimal(importe))

    def gastar(self, importe, proyecto=None):
        Consumo.objects.create(proyecto=proyecto or self.obra, material=self.tuberia, trabajador=self.oficina, cantidad=1, precio_unitario=importe)

    def pedir(self, cuerpo=None, clave='clave'):
        return self.client.post(reverse('api_avisos_margen'), json.dumps(cuerpo) if cuerpo else '', content_type='application/json',
                                headers={'authorization': f'Bearer {clave}'})

    def avisar(self):
        """Lo que hace n8n: pide, manda el correo y lo apunta."""
        datos = self.pedir().json()
        if datos['total']:
            self.pedir({'avisados': datos['avisados']})
        return datos['avisados']

    def test_un_aviso_al_acercarse_y_otro_al_pasarse(self):
        pk = str(self.obra.pk)
        self.gastar(790)
        self.assertEqual(self.avisar(), {})
        self.gastar(20)
        self.assertEqual(self.avisar(), {pk: 80})
        self.gastar(100)
        self.assertEqual(self.avisar(), {})
        self.gastar(90)   # justo el presupuesto: aún no se ha pasado
        self.assertEqual(self.avisar(), {})
        self.gastar(10)
        self.assertEqual(self.avisar(), {pk: 100})
        self.assertEqual(self.avisar(), {})

    def test_si_no_se_manda_el_correo_vuelve_a_salir(self):
        self.gastar(900)
        self.assertEqual(self.pedir().json()['total'], 1)
        datos = self.pedir().json()
        self.assertEqual(datos['total'], 1)
        trabajo = datos['trabajos'][0]
        self.assertEqual((trabajo['usado'], trabajo['gastado'], trabajo['presupuesto'], trabajo['pasado']), (90, 900, 1000, 0))

    def test_si_se_amplia_el_presupuesto_se_puede_volver_a_avisar(self):
        self.gastar(1100)
        self.assertEqual(self.avisar(), {str(self.obra.pk): 100})
        self.presupuesto(2000)
        self.assertEqual(self.avisar(), {})
        self.gastar(600)
        self.assertEqual(self.avisar(), {str(self.obra.pk): 80})

    def test_solo_los_trabajos_en_proceso_con_presupuesto(self):
        Proyecto.objects.filter(pk=self.terminada.pk).update(presupuesto=10)
        self.gastar(100, self.terminada)
        Proyecto.objects.filter(pk=self.obra.pk).update(presupuesto=None)
        self.gastar(100)
        self.assertEqual(self.avisar(), {})

    def test_clave_y_datos_incorrectos(self):
        self.assertEqual(self.pedir(clave='otra').status_code, 401)
        for avisados in ('x', [1], {'1': 5}, {'a': 80}):
            self.assertEqual(self.pedir({'avisados': avisados}).status_code, 400, avisados)
