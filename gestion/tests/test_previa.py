"""Previsualización de los buscadores: al escribir, el listado devuelve (con ?previa=1) los primeros resultados
en JSON, los mismos que saldrían al pulsar «Buscar». desplegables.js los enseña debajo del buscador."""
from datetime import date
from decimal import Decimal

from django.urls import reverse

from gestion.models import Albaran, Certificacion, Cita, Consumo, GastoSubcontrata, Material, Pago, Proyecto

from .base import PruebaBase, subcontrata


class Previa(PruebaBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.fancoils = Proyecto.objects.create(nombre='OB26031 · Fancoils y grupos de presión', tipo='OBR', cliente='Robert Hartung')

    def setUp(self):
        self.client.force_login(self.oficina)

    def previa(self, url, **datos):
        respuesta = self.client.get(url, {'previa': '1', **datos})
        self.assertEqual(respuesta.status_code, 200)
        return respuesta.json()

    def titulos(self, url, **datos):
        return [r['titulo'] for r in self.previa(url, **datos)['resultados']]

    def test_trabajos_sin_tildes_y_en_cualquier_orden(self):
        url = reverse('lista_proyectos', args=['obras'])
        datos = self.previa(url, q='PRESION fanco')
        self.assertEqual(datos['total'], 1)
        self.assertEqual(datos['resultados'], [{'titulo': self.fancoils.nombre, 'detalle': 'Robert Hartung · En proceso',
                                                'url': reverse('detalle_proyecto', args=[self.fancoils.pk])}])
        # Al pulsar «Buscar» sale lo mismo
        self.assertEqual(list(self.client.get(url, {'q': 'presion fanco'}).context['proyectos']), [self.fancoils])

    def test_respeta_el_estado_elegido(self):
        url = reverse('lista_proyectos', args=['obras'])
        self.assertEqual(self.titulos(url, q='terminada'), [])
        self.assertEqual(self.titulos(url, q='terminada', estado='TER'), [self.terminada.nombre])

    def test_un_operario_no_ve_los_presupuestados(self):
        Proyecto.objects.create(nombre='Secreto', tipo='OBR', estado='PRE')
        self.client.force_login(self.peon)
        self.assertEqual(self.titulos(reverse('lista_proyectos', args=['obras']), q='secreto', estado='todos'), [])
        self.assertEqual(self.titulos(reverse('lista_proyectos', args=['obras']), q='fancoils'), [self.fancoils.nombre])

    def test_salen_ocho_y_el_total(self):
        for n in range(12):
            Proyecto.objects.create(nombre=f'Nave {n}', tipo='OBR')
        datos = self.previa(reverse('lista_proyectos', args=['obras']), q='nave')
        self.assertEqual((len(datos['resultados']), datos['total']), (8, 12))

    def test_urgencias(self):
        urgencia = Proyecto.objects.create(nombre='Fuga en baño', tipo='URG')
        self.assertEqual(self.titulos(reverse('urgencias'), q='bano'), [urgencia.nombre])

    def test_citas(self):
        cita = Cita.objects.create(proyecto=self.fancoils, fecha=date(2030, 1, 10), motivo='Revisión')
        datos = self.previa(reverse('lista_citas'), q='revision')
        self.assertEqual(datos['resultados'][0], {'titulo': self.fancoils.nombre, 'detalle': '10/01/2030 · Revisión',
                                                  'url': reverse('cita_editar', args=[cita.pk])})

    def test_materiales_y_almacen(self):
        self.assertEqual(self.titulos(reverse('lista_materiales'), q='tuberia'), [self.tuberia.nombre])
        datos = self.previa(reverse('almacen'), q='tuberia 25')
        self.assertEqual(datos['resultados'][0]['titulo'], self.tuberia.nombre)
        self.assertIn('No hay', datos['resultados'][0]['detalle'])

    def test_el_almacen_de_un_operario_no_enseña_precios_ni_enlaza_a_editar(self):
        self.client.force_login(self.peon)
        resultado = self.previa(reverse('almacen'), q='tuberia')['resultados'][0]
        self.assertNotIn('€', resultado['detalle'])
        self.assertTrue(resultado['url'].startswith(reverse('almacen')))

    def test_apuntar_material_en_un_trabajo_y_al_editarlo(self):
        url = reverse('detalle_proyecto', args=[self.obra.pk])
        resultado = self.previa(url, buscar='tuberia')['resultados'][0]
        self.assertEqual(resultado['titulo'], self.tuberia.nombre)
        self.assertEqual(resultado['url'], '?buscar=Tuber%C3%ADa+PPR+25+mm#apuntar')
        self.assertEqual(self.titulos(url, buscar='hora'), [])   # las horas no se apuntan aquí
        consumo = Consumo.objects.create(proyecto=self.obra, material=self.tuberia, cantidad=1, trabajador=self.oficina,
                                         precio_unitario=1)
        self.assertEqual(self.titulos(reverse('consumo_editar', args=[consumo.pk]), buscar='tuberia'), [self.tuberia.nombre])

    def test_facturas(self):
        c = Certificacion.objects.create(proyecto=self.fancoils, importe=Decimal('100'), fecha=date(2026, 12, 1), factura='F26-9')
        resultado = self.previa(reverse('facturas'), q='f26-9')['resultados'][0]
        self.assertEqual(resultado['titulo'], 'F26-9 · ' + self.fancoils.nombre)
        self.assertEqual(resultado['url'], reverse('factura_editar', args=[c.tipo_cobro(), c.pk]))

    def test_tesoreria(self):
        Pago.objects.create(tipo='PRO', nombre='Saltoki', importe=Decimal('50'), fecha=date.today(), plazo='0')
        self.assertEqual(self.titulos(reverse('tesoreria_compras'), q='salto', anio=date.today().year)[:1], ['Saltoki'])
        Certificacion.objects.create(proyecto=self.fancoils, importe=Decimal('100'), fecha=date.today(), vence=date.today(), factura='F26-9')
        self.assertEqual(len(self.titulos(reverse('tesoreria_ventas'), q='f26-9')), 1)

    def test_contactos_subcontratas_empleados_estadisticas_y_albaranes(self):
        GastoSubcontrata.objects.create(proyecto=self.fancoils, empresa=subcontrata('Energy'), importe=Decimal('80'),
                                        fecha=date.today())
        Albaran.objects.create(archivo='albaranes/x.pdf', subido_por=self.oficina, proyecto=self.fancoils)
        self.assertEqual(self.titulos(reverse('contactos', args=['clientes']), q='hartung'), ['Robert Hartung'])
        self.assertEqual(self.titulos(reverse('contactos', args=['subcontratas']), q='ener'), ['Energy'])
        self.assertEqual(self.titulos(reverse('subcontratas'), q='ener'), ['Energy'])
        self.assertEqual(self.titulos(reverse('lista_empleados'), q='toni'), ['Toni'])
        self.assertEqual(self.titulos(reverse('estadisticas'), q='fancoils'), [self.fancoils.nombre])
        datos = self.previa(reverse('lista_albaranes'), q='fancoils')
        self.assertTrue(datos['resultados'][0]['url'].endswith('#albaranes'))

    def test_el_buscador_general_tampoco_mira_tildes(self):
        resultados = self.client.get(reverse('buscar'), {'q': 'presion fancoils'}).json()['resultados']
        self.assertEqual([r['titulo'] for r in resultados], [self.fancoils.nombre])

    def test_sin_permiso_no_hay_previa(self):
        self.client.force_login(self.peon)
        for nombre in ('facturas', 'lista_materiales', 'lista_citas'):
            self.assertNotEqual(self.client.get(reverse(nombre), {'previa': '1', 'q': 'a'}).status_code, 200)

    def test_la_pagina_no_es_igual_que_su_previa_en_la_cache(self):
        self.assertIn('no-store', self.client.get(reverse('facturas'), {'previa': '1', 'q': 'a'})['Cache-Control'])
