"""Estadísticas de los pedidos de material."""
from datetime import date
from decimal import Decimal

from django.urls import reverse

from gestion.models import Consumo
from gestion.pedidos import pedidos_material

from .base import PruebaBase


class PedidosDeMaterial(PruebaBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.tuberia.clase = 'PRI'
        cls.tuberia.save()
        # Dos pedidos de tubería (marzo y abril) y unas horas, que no cuentan como pedido
        Consumo.objects.create(proyecto=cls.obra, material=cls.tuberia, trabajador=cls.oficina,
                               cantidad=Decimal('10'), precio_unitario=Decimal('3'), fecha=date(2026, 3, 5))
        Consumo.objects.create(proyecto=cls.obra, material=cls.tuberia, trabajador=cls.oficina,
                               cantidad=Decimal('20'), precio_unitario=Decimal('3.5'), fecha=date(2026, 4, 9))
        Consumo.objects.create(proyecto=cls.obra, material=cls.hora_oficial, trabajador=cls.oficial,
                               cantidad=Decimal('4'), precio_unitario=Decimal('30'), fecha=date(2026, 4, 9))

    def test_resumen_del_anio(self):
        datos = pedidos_material(2026)
        self.assertEqual(datos['total'], Decimal('100.00'))         # 30 + 70; las horas no cuentan
        self.assertEqual(datos['pedidos'], 2)
        self.assertEqual(datos['media'], Decimal('50'))
        self.assertEqual(datos['trabajos_con_material'], 1)
        principal = next(c for c in datos['grafico']['clases'] if c['clave'] == 'PRI')
        self.assertEqual(principal['datos'][2:4], [30.0, 70.0])     # marzo y abril
        self.assertEqual(datos['materiales'][0]['cantidad'], Decimal('30'))
        self.assertEqual(datos['trabajos'][0]['porcentaje'], Decimal('100.0'))

    def test_otro_anio_vacio(self):
        self.assertEqual(pedidos_material(2025)['pedidos'], 0)

    def test_pagina_solo_para_oficina(self):
        url = reverse('estadisticas_pedidos') + '?anio=2026'
        self.client.force_login(self.oficina)
        respuesta = self.client.get(url)
        self.assertContains(respuesta, 'Pedidos de material')
        self.assertContains(respuesta, 'datos-pedidos')
        self.client.force_login(self.oficial)
        self.assertNotEqual(self.client.get(url).status_code, 200)
