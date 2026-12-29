"""Listados de trabajos: tabla con ingresos, gastos y margen en columnas (solo Oficina), que se puede ordenar."""
from datetime import date, timedelta
from decimal import Decimal

from django.urls import reverse

from gestion.models import Certificacion, Cita, GastoSubcontrata, Proyecto

from .base import PruebaBase, subcontrata


def importes(proyecto, ingreso=None, gasto=None):
    if ingreso:
        Certificacion.objects.create(proyecto=proyecto, importe=Decimal(ingreso))
    if gasto:
        GastoSubcontrata.objects.create(proyecto=proyecto, empresa=subcontrata('Energy'), importe=Decimal(gasto))


class ResumenEnElListado(PruebaBase):
    def setUp(self):
        self.url = reverse('lista_proyectos', args=['obras'])
        self.client.force_login(self.oficina)

    def test_oficina_ve_ingresos_gastos_y_margen_en_columnas(self):
        importes(self.obra, '4950', '1600')
        respuesta = self.client.get(self.url)
        for etiqueta, valor in (('Ingresos', '4.950 €'), ('Gastos', '1.600 €'), ('Margen', '67,7 %')):
            self.assertContains(respuesta, f'<td class="num" data-etiqueta="{etiqueta}">{valor}</td>', html=True)

    def test_con_perdidas_el_margen_va_en_rojo(self):
        importes(self.obra, '1000', '1500')
        self.assertContains(self.client.get(self.url), '<span class="importe--negativo">-50,0 %</span>')

    def test_sin_ingresos(self):
        importes(self.obra, gasto='1600')
        respuesta = self.client.get(self.url)
        self.assertContains(respuesta, '1.600 €')
        self.assertContains(respuesta, '<span class="tabla__nada">—</span>', count=2)   # ingresos y margen

    def test_los_operarios_no_lo_ven(self):
        importes(self.obra, '4950')
        for usuario in (self.oficial, self.peon):
            self.client.force_login(usuario)
            respuesta = self.client.get(self.url, {'orden': '-ingresos'})
            self.assertContains(respuesta, self.obra.nombre)
            self.assertNotContains(respuesta, 'Ingresos')
            self.assertNotContains(respuesta, '4.950')
            self.assertEqual(respuesta.context['orden_actual'], 'numero')   # ni pueden ordenar por importes

    def test_no_hace_mas_consultas_con_mas_trabajos(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        url = self.url + '?orden=-margen'
        self.client.get(url)
        with CaptureQueriesContext(connection) as consultas:
            self.client.get(url)
        for n in range(5):
            Proyecto.objects.create(nombre=f'OBR2601{n} · Otra', tipo='OBR')
        with self.assertNumQueries(len(consultas)):
            self.client.get(url)


class OrdenarTrabajos(PruebaBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        Proyecto.objects.all().delete()
        hoy = date.today()
        cls.a = Proyecto.objects.create(nombre='Ático', tipo='OBR', cliente='Zoe', fecha_inicio=hoy - timedelta(5))
        cls.b = Proyecto.objects.create(nombre='Bar', tipo='OBR', cliente='álvaro', fecha_inicio=hoy - timedelta(9))
        cls.c = Proyecto.objects.create(nombre='casa', tipo='OBR', fecha_inicio=hoy)
        importes(cls.a, '1000', '900')   # margen 10 %
        importes(cls.b, '500', '100')    # margen 80 %
        importes(cls.c, None, '300')     # sin ingresos: ni ingresos ni margen
        Cita.objects.create(proyecto=cls.b, fecha=hoy)

    def setUp(self):
        self.client.force_login(self.oficina)
        self.url = reverse('lista_proyectos', args=['obras'])

    def orden(self, orden='', url=None, **datos):
        respuesta = self.client.get(url or self.url, {'orden': orden, **datos})
        return ''.join(p.nombre[0].lower().replace('á', 'a') for p in respuesta.context['proyectos'])

    def test_ordenar(self):
        # Lo que falta (sin cliente, sin ingresos) va siempre al final
        for orden, esperado in (('inicio', 'bac'), ('-inicio', 'cab'), ('nombre', 'abc'), ('-nombre', 'cba'),
                                ('cliente', 'bac'), ('-cliente', 'abc'), ('ingresos', 'bac'), ('-ingresos', 'abc'),
                                ('gastos', 'bca'), ('-gastos', 'acb'), ('margen', 'abc'), ('-margen', 'bac')):
            with self.subTest(orden=orden):
                self.assertEqual(self.orden(orden), esperado)

    def test_los_que_no_tienen_numero_por_la_cita_mas_cercana(self):
        self.assertEqual(self.orden('cita'), 'bca')
        self.assertEqual(self.orden(), 'bca')
        self.assertEqual(self.orden('nada'), 'bca')

    def test_terminados_sin_numero_por_el_ultimo_terminado(self):
        hoy = date.today()
        for proyecto, dias in ((self.a, 3), (self.b, 1), (self.c, 2)):
            Proyecto.objects.filter(pk=proyecto.pk).update(estado='TER', fecha_fin=hoy - timedelta(dias))
        self.assertEqual(self.orden(estado='TER'), 'bca')
        self.assertEqual(self.orden('-gastos', estado='TER'), 'acb')

    def test_el_orden_se_conserva_al_buscar_filtrar_y_pasar_de_pagina(self):
        for n in range(30):
            Proyecto.objects.create(nombre=f'Obra {n}', tipo='OBR')
        respuesta = self.client.get(self.url, {'orden': '-gastos', 'q': 'o'})
        self.assertIn('orden=-gastos', respuesta.context['base_paginas'])
        self.assertTrue(all('orden=-gastos' in b['url'] and 'q=o' in b['url'] for b in respuesta.context['botones_estado']))
        # Ordena todos los trabajos, no solo los de la página
        self.assertEqual(self.orden('-gastos')[:3], 'acb')
        self.assertContains(self.client.get(self.url, {'orden': '-gastos', 'pagina': 2}), 'Página 2 de 2')
        # Al cambiar de orden se vuelve a la primera página
        respuesta = self.client.get(self.url, {'orden': '-gastos', 'pagina': 2})
        self.assertNotIn('pagina', respuesta.context['cabeceras']['nombre']['url'])

    def test_urgencias_igual(self):
        Proyecto.objects.update(tipo='URG', tipo_destino='OBR')
        url = reverse('urgencias')
        self.assertEqual(self.orden(url=url), 'cab')          # de entrada, la última abierta
        self.assertEqual(self.orden('-margen', url=url), 'bac')
        self.assertEqual(self.orden(url=url, q='bar'), 'b')
        self.assertContains(self.client.get(url), '<td class="num" data-etiqueta="Gastos">900 €</td>', html=True)
        self.client.force_login(self.oficial)
        self.assertNotContains(self.client.get(url), '900 €')

    def test_los_demas_apartados_tambien(self):
        for tipo, slug in (('INT', 'intervenciones'), ('MAN', 'mantenimientos'), ('ING', 'ingenieria')):
            Proyecto.objects.update(tipo=tipo)
            url = reverse('lista_proyectos', args=[slug])
            self.assertEqual(self.orden('-gastos', url=url), 'acb')
            self.assertContains(self.client.get(url), 'data-etiqueta="Margen"')
