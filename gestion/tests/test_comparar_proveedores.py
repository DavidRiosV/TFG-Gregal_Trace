"""Material/Precios: qué proveedor es más barato de media (gráfica con filtros por familia, tipo y material)."""
from decimal import Decimal

from django.urls import reverse

from gestion.models import Categoria, Material, PrecioProveedor, Tipo

from .base import PruebaBase


class CompararProveedores(PruebaBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.fontaneria = cls.tuberia.categoria
        cls.electricidad = Categoria.objects.exclude(pk=cls.fontaneria.pk).exclude(pk='MOB').first()
        cls.laton = Tipo.objects.create(nombre='Latón', categoria=cls.fontaneria)

        def crear(nombre, familia, tipo=None, **precios):
            material = Material.objects.create(nombre=nombre, categoria=familia, tipo=tipo, precio=1)
            for proveedor, precio in precios.items():
                PrecioProveedor.objects.create(material=material, proveedor=proveedor, precio=Decimal(precio))
            return material
        cls.codo = crear('Codo', cls.fontaneria, cls.laton, Cabot='2.00', Juan='1.00')
        cls.te = crear('Te', cls.fontaneria, Cabot='1.50', Juan='1.00')
        cls.cable = crear('Cable', cls.electricidad, Cabot='1.00', Juan='1.20')
        cls.cinta = crear('Cinta', cls.electricidad, Cabot='9.00')       # solo lo vende uno: no se compara
        cls.tubo = crear('Tubo', cls.fontaneria, Solo='3.00')

    def setUp(self):
        self.client.force_login(self.oficina)
        self.url = reverse('comparar_proveedores')

    def ver(self, **datos):
        return self.client.get(self.url, datos)

    def filas(self, **datos):
        return {f['nombre']: f for f in self.ver(**datos).context['filas']}

    def test_media_de_cuanto_mas_caro_es_que_el_mas_barato(self):
        respuesta = self.ver()
        filas = respuesta.context['filas']
        self.assertEqual([f['nombre'] for f in filas], ['Juan', 'Cabot', 'Solo'])
        # Juan: 0 %, 0 % y 20 %. Cabot: 100 %, 50 % y 0 %
        self.assertAlmostEqual(float(filas[0]['media']), 20 / 3, places=3)
        self.assertAlmostEqual(float(filas[1]['media']), 50, places=3)
        self.assertEqual((filas[0]['gana'], filas[0]['comparados']), (2, 3))
        self.assertEqual((filas[1]['gana'], filas[1]['comparados'], filas[1]['total']), (1, 3, 4))
        self.assertEqual(respuesta.context['num_comparados'], 3)
        self.assertContains(respuesta, '50 %<span class="barra-proveedor__detalle">más caro</span>')

    def test_salen_todos_los_proveedores_aunque_no_se_puedan_comparar(self):
        solo = self.filas()['Solo']
        self.assertIsNone(solo['media'])
        self.assertEqual((solo['comparados'], solo['total']), (0, 1))
        self.assertContains(self.ver(), 'Sin comparar')

    def test_filtrar_por_familia_y_por_tipo(self):
        filas = self.filas(categoria=self.electricidad.pk)
        self.assertEqual((filas['Cabot']['media'], round(filas['Juan']['media'])), (0, 20))
        self.assertNotIn('Solo', filas)
        self.assertEqual(self.filas(tipo=self.laton.pk)['Cabot']['media'], 100)

    def test_un_material_compara_sus_precios_en_euros(self):
        respuesta = self.ver(material=self.codo.pk)
        self.assertEqual([(f['nombre'], f['precio']) for f in respuesta.context['filas']], [('Juan', Decimal('1')), ('Cabot', Decimal('2'))])
        self.assertEqual([f['ancho'] for f in respuesta.context['filas']], ['50.0', '100.0'])
        self.assertContains(respuesta, '2,00 €')
        # Un material que solo vende uno también se puede ver
        self.assertEqual([f['nombre'] for f in self.ver(material=self.cinta.pk).context['filas']], ['Cabot'])

    def test_un_material_de_otra_familia_o_que_no_existe_no_cuenta(self):
        for datos in ({'categoria': self.electricidad.pk, 'material': self.codo.pk}, {'material': '99999'}, {'material': 'x'}):
            self.assertIsNone(self.ver(**datos).context['material'])

    def test_con_pocos_materiales_en_comun_no_se_destaca_a_nadie(self):
        respuesta = self.ver()
        self.assertEqual(respuesta.context['mejores'], '')
        self.assertContains(respuesta, 'pocos datos')
        for n in range(5):
            material = Material.objects.create(nombre=f'Pieza {n}', categoria=self.fontaneria, precio=1)
            for proveedor, precio in (('Cabot', 2), ('Juan', 1)):
                PrecioProveedor.objects.create(material=material, proveedor=proveedor, precio=precio)
        self.assertEqual(self.ver().context['mejores'], 'Juan')
        self.assertContains(self.ver(), '<p class="comparar__texto">El más barato es <strong>Juan</strong>.</p>', html=True)

    def test_empate_cuenta_para_los_dos(self):
        PrecioProveedor.objects.filter(material=self.codo).update(precio=Decimal('1'))
        filas = self.filas(material='', tipo=self.laton.pk)
        self.assertEqual([(f['gana'], f['media']) for f in filas.values()], [(1, 0), (1, 0)])

    def test_sin_precios_que_comparar_lo_dice(self):
        PrecioProveedor.objects.all().delete()
        self.assertContains(self.ver(), 'No hay materiales con precio de dos proveedores')

    def test_solo_oficina_y_el_apartado_se_llama_material_precios(self):
        self.assertContains(self.client.get(reverse('lista_materiales')), '<h1 class="pagina__titulo">Material/Precios</h1>', html=True)
        self.assertContains(self.client.get(reverse('lista_materiales')), self.url)
        self.client.force_login(self.oficial)
        self.assertNotEqual(self.ver().status_code, 200)
