"""Las páginas tienen que ir igual de rápidas con muchos datos que con pocos.

Se miden dos cosas que hacen lenta una página cuando crecen los datos:
  - las consultas a la base de datos: tienen que ser las mismas con 5 cosas que con 150 (si hay una consulta por
    fila, la página se frena sola con el tiempo);
  - lo que pesa: las listas van por páginas, así que con 150 cosas no puede pesar el triple que con 50."""
from datetime import date, timedelta
from unittest.mock import patch

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from gestion.models import (Albaran, Certificacion, Cita, Consumo, Contacto, GastoSubcontrata, Kilometraje, Material, Nota,
                            NotaVehiculo, Pago, PrecioProveedor, Proyecto, Vehiculo)
from gestion.views.apuntes import APUNTES_POR_PAGINA

from .base import PruebaBase, subcontrata

MAXIMO_KB = 500


class PaginasConMuchosDatos(PruebaBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.furgoneta = Vehiculo.objects.create(matricula='1234ABC', modelo='Kangoo')
        cls.empresa = subcontrata('Pladur Llevant')

    def setUp(self):
        self.puestos = 0

    def poner(self, hasta):
        """Rellena todo hasta tener «hasta» cosas de cada."""
        hoy = date.today()
        nuevos = range(self.puestos, hasta)
        familia = self.tuberia.categoria
        materiales = Material.objects.bulk_create([
            Material(nombre=f'Pieza {n:04}', categoria=familia, precio=n + 1, stock=2, proveedor='Saltoki') for n in nuevos])
        PrecioProveedor.objects.bulk_create([PrecioProveedor(material=m, proveedor='Llevant', precio=9) for m in materiales])
        proyectos = Proyecto.objects.bulk_create([Proyecto(nombre=f'Trabajo {n:04}', tipo='OBR', cliente=f'Cliente {n}') for n in nuevos])
        Contacto.objects.bulk_create([Contacto(tipo='CLI', nombre=f'Contacto {n}') for n in nuevos])
        # Cada cosa en trabajos distintos (los listados) y también todo en la misma obra (su ficha)
        for obras in (proyectos, [self.obra] * len(proyectos)):
            Consumo.objects.bulk_create([Consumo(proyecto=p, material=m, trabajador=self.oficial, cantidad=1, precio_unitario=2)
                                         for p, m in zip(obras, materiales)])
            Albaran.objects.bulk_create([Albaran(proyecto=p, archivo=f'albaranes/{n}.pdf', subido_por=self.oficial)
                                         for n, p in enumerate(obras)])
            Nota.objects.bulk_create([Nota(proyecto=p, autor=self.oficial, texto='Aviso') for p in obras])
        Certificacion.objects.bulk_create([Certificacion(proyecto=p, importe=100, factura=f'F{n}') for n, p in enumerate(proyectos)])
        GastoSubcontrata.objects.bulk_create([GastoSubcontrata(proyecto=p, empresa=self.empresa, importe=50, plazo=plazo)
                                              for p in proyectos for plazo in ('', '0')])
        Cita.objects.bulk_create([Cita(proyecto=p, fecha=hoy + timedelta(days=30)) for p in proyectos])
        Pago.objects.bulk_create([Pago(nombre=f'Pago {n}', importe=10, plazo='0') for n in nuevos])
        Kilometraje.objects.bulk_create([Kilometraje(vehiculo=self.furgoneta, km=1000 + n, registrado_por=self.oficial) for n in nuevos])
        NotaVehiculo.objects.bulk_create([NotaVehiculo(vehiculo=self.furgoneta, autor=self.oficial, texto='Ruido') for n in nuevos])
        self.puestos = hasta

    def paginas(self):
        obras = reverse('lista_proyectos', args=['obras'])
        return [reverse('index'), obras, obras + '?orden=-gastos', reverse('detalle_proyecto', args=[self.obra.pk]),
                reverse('lista_albaranes'), reverse('lista_citas'), reverse('almacen'), reverse('almacen') + '?proveedor=Llevant',
                reverse('lista_materiales'), reverse('comparar_proveedores'), reverse('estadisticas'), reverse('estadisticas_pedidos'),
                reverse('facturas'), reverse('tesoreria'), reverse('tesoreria_compras'), reverse('tesoreria_compras') + '?estado=sin',
                reverse('tesoreria_ventas'), reverse('subcontratas'), reverse('contactos'), reverse('contactos', args=['proveedores']),
                reverse('detalle_vehiculo', args=[self.furgoneta.pk]), reverse('lista_empleados')]

    def medir(self, url):
        with CaptureQueriesContext(connection) as consultas:
            respuesta = self.client.get(url)
        self.assertEqual(respuesta.status_code, 200, url)
        return len(consultas), len(respuesta.content) / 1024

    def comparar(self, usuario, urls):
        self.client.force_login(usuario)
        self.poner(5)
        for url in urls:   # la primera visita guarda cosas en la sesión
            self.client.get(url)
        pocos = {url: self.medir(url)[0] for url in urls}
        self.poner(60)
        medio = {url: self.medir(url)[1] for url in urls}
        self.poner(400)
        for url in urls:
            with self.subTest(url):
                consultas, kb = self.medir(url)
                # Alguna de más: con varias páginas hay que contarlas, o hay algo que con pocos datos no salía
                self.assertLessEqual(consultas, pocos[url] + 3, 'Hace más consultas cuantos más datos hay')
                self.assertLess(kb, MAXIMO_KB, 'La página pesa demasiado')
                self.assertLess(kb, medio[url] * 2 + 60, 'La página crece con los datos: falta ir por páginas')

    def test_oficina(self):
        self.comparar(self.oficina, self.paginas())

    def test_operario(self):
        self.comparar(self.oficial, [reverse('index'), reverse('lista_proyectos', args=['obras']), reverse('almacen'),
                                     reverse('detalle_proyecto', args=[self.obra.pk])])


class PestanasPorPaginas(PruebaBase):
    """Los apuntes de una obra larga van por páginas, con la suma y el contador de todos."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.total = APUNTES_POR_PAGINA + 5
        Consumo.objects.bulk_create([Consumo(proyecto=cls.obra, material=cls.tuberia, trabajador=cls.oficina, cantidad=1,
                                             precio_unitario=2) for _ in range(cls.total)])
        cls.url = reverse('detalle_proyecto', args=[cls.obra.pk])

    def setUp(self):
        self.client.force_login(self.oficina)

    def test_segunda_pagina_y_totales_de_todos(self):
        primera, segunda = self.client.get(self.url), self.client.get(self.url, {'apuntes': 2})
        self.assertEqual((len(primera.context['consumos']), len(segunda.context['consumos'])), (APUNTES_POR_PAGINA, 5))
        self.assertContains(primera, '?apuntes=2#apuntes')
        self.assertContains(primera, f'<span class="indicador__valor">{self.total}</span>')
        self.assertEqual(primera.context['economia'].gastado, self.total * 2)

    def test_al_borrar_se_sigue_en_la_misma_pagina(self):
        apunte = self.client.get(self.url, {'apuntes': 2}).context['consumos'][0]
        respuesta = self.client.post(reverse('consumo_eliminar', args=[apunte.pk]), {'apuntes': '2'})
        self.assertRedirects(respuesta, self.url + '?apuntes=2#apuntes', fetch_redirect_response=False)


class ListaParaApuntar(PruebaBase):
    """Al apuntar material, una familia enorme no se enseña entera, pero se puede apuntar cualquiera."""

    def test_como_mucho_200_y_el_elegido_siempre_sale(self):
        familia = self.tuberia.categoria
        Material.objects.bulk_create([Material(nombre=f'Pieza {n:03}', categoria=familia, precio=1) for n in range(230)])
        self.client.force_login(self.oficina)
        url = reverse('detalle_proyecto', args=[self.obra.pk]) + f'?categoria={familia.pk}'
        formulario = self.client.get(url).context['formulario']
        self.assertEqual(sum(map(len, formulario.agrupados.values())), 200)
        self.assertGreater(formulario.sin_ensenar, 0)
        self.assertContains(self.client.get(url), 'Elige un tipo o usa el buscador')
        ultima = Material.objects.get(nombre='Pieza 229')
        # Con un error en la cantidad, el elegido sigue en la lista aunque no sea de los primeros
        respuesta = self.client.post(url, {'apunte': 'material', 'material': ultima.pk, 'cantidad': '', 'fecha': date.today()})
        self.assertContains(respuesta, f'value="{ultima.pk}"')
        self.client.post(url, {'apunte': 'material', 'material': ultima.pk, 'cantidad': '3', 'fecha': date.today()})
        self.assertTrue(self.obra.consumos.filter(material=ultima).exists())


class AvisoEnElRegistro(PruebaBase):
    def test_avisa_de_una_pagina_lenta_sin_decir_lo_buscado(self):
        self.client.force_login(self.oficina)
        with patch('gestion.lentitud.SEGUNDOS', 0), self.assertLogs('gestion.lentitud', 'WARNING') as registro:
            self.client.get(reverse('contactos'), {'q': 'marta pons'})
        self.assertIn('GET /contactos/', registro.output[0])
        self.assertNotIn('marta', registro.output[0])

    def test_no_avisa_de_una_normal(self):
        self.client.force_login(self.oficina)
        with patch('gestion.lentitud.SEGUNDOS', 60), self.assertNoLogs('gestion.lentitud', 'WARNING'):
            self.client.get(reverse('contactos'))
