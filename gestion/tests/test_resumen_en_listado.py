"""Listado de trabajos: resumen pequeño con ingresos, gastos y margen, solo para Oficina."""
from decimal import Decimal

from django.urls import reverse

from gestion.models import Certificacion, GastoSubcontrata, Proyecto

from .base import PruebaBase, subcontrata


class ResumenEnElListado(PruebaBase):
    def setUp(self):
        self.url = reverse('lista_proyectos', args=['obras'])

    def test_oficina_ve_ingresos_gastos_y_margen(self):
        Certificacion.objects.create(proyecto=self.obra, importe=Decimal('4950'))
        GastoSubcontrata.objects.create(proyecto=self.obra, empresa=subcontrata('Energy'), importe=Decimal('1600'))
        self.client.force_login(self.oficina)
        self.assertContains(self.client.get(self.url), 'Ingresos 4.950 € · Gastos 1.600 € · Margen <span>67,7 %</span>')

    def test_con_perdidas_el_margen_va_en_rojo(self):
        Certificacion.objects.create(proyecto=self.obra, importe=Decimal('1000'))
        GastoSubcontrata.objects.create(proyecto=self.obra, empresa=subcontrata('Energy'), importe=Decimal('1500'))
        self.client.force_login(self.oficina)
        self.assertContains(self.client.get(self.url), '<span class="importe--negativo">-50,0 %</span>')

    def test_sin_ingresos_o_sin_movimiento(self):
        self.client.force_login(self.oficina)
        self.assertNotContains(self.client.get(self.url), 'Gastos')
        GastoSubcontrata.objects.create(proyecto=self.obra, empresa=subcontrata('Energy'), importe=Decimal('1600'))
        self.assertContains(self.client.get(self.url), 'Ingresos — · Gastos 1.600 € · Margen —')

    def test_los_operarios_no_lo_ven(self):
        Certificacion.objects.create(proyecto=self.obra, importe=Decimal('4950'))
        for usuario in (self.oficial, self.peon):
            self.client.force_login(usuario)
            respuesta = self.client.get(self.url)
            self.assertContains(respuesta, self.obra.nombre)
            self.assertNotContains(respuesta, 'Ingresos')
            self.assertNotContains(respuesta, '4.950')

    def test_no_hace_mas_consultas_con_mas_trabajos(self):
        self.client.force_login(self.oficina)
        self.client.get(self.url)
        with self.assertNumQueries(self.consultas()):
            self.client.get(self.url)

    def consultas(self):
        """Consultas de la página con un trabajo; después se añaden otros cinco."""
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        with CaptureQueriesContext(connection) as consultas:
            self.client.get(self.url)
        for n in range(5):
            Proyecto.objects.create(nombre=f'OBR2601{n} · Otra', tipo='OBR')
        return len(consultas)
