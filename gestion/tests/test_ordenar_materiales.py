"""Precios y Almacén: ordenar la lista y filtrar por familia y tipo con desplegables."""
from decimal import Decimal

from django.urls import reverse

from gestion.models import Categoria, Material, Tipo

from .base import PruebaBase


class OrdenarMaterialesTests(PruebaBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        Material.objects.exclude(unidad='H').delete()
        cls.fon, _ = Categoria.objects.update_or_create(codigo='FON', defaults={'nombre': 'Fontanería', 'orden': 10})
        cls.ele, _ = Categoria.objects.update_or_create(codigo='ELE', defaults={'nombre': 'Electricidad', 'orden': 20})
        cls.valvulas = Tipo.objects.create(nombre='Válvulas de prueba', categoria=cls.fon)
        cls.cables = Tipo.objects.create(nombre='Cables de prueba', categoria=cls.ele)
        cls.crear('Bola', cls.fon, cls.valvulas, precio='9.00', stock='3')
        cls.crear('Cable', cls.ele, cls.cables, precio='1.50', stock='20')
        cls.crear('Arandela', cls.fon, None, precio='0', stock='0')
        cls.crear('Diferencial', cls.ele, None, precio='40', stock='7')

    @classmethod
    def crear(cls, nombre, categoria, tipo, precio, stock):
        return Material.objects.create(nombre=nombre, categoria=categoria, tipo=tipo, precio=Decimal(precio),
                                       stock=Decimal(stock))

    def nombres(self, pagina, **parametros):
        respuesta = self.client.get(reverse(pagina), parametros)
        self.assertEqual(respuesta.status_code, 200)
        return [m.nombre for m in respuesta.context['materiales'] if m.unidad != 'H']

    def comprobar_en_las_dos(self, orden, esperado):
        self.client.force_login(self.oficina)
        for pagina in ('lista_materiales', 'almacen'):
            with self.subTest(pagina=pagina, orden=orden):
                self.assertEqual(self.nombres(pagina, orden=orden), esperado)

    def test_por_nombre_en_los_dos_sentidos(self):
        self.comprobar_en_las_dos('nombre', ['Arandela', 'Bola', 'Cable', 'Diferencial'])
        self.comprobar_en_las_dos('-nombre', ['Diferencial', 'Cable', 'Bola', 'Arandela'])

    def test_por_precio_los_que_no_tienen_van_siempre_al_final(self):
        self.comprobar_en_las_dos('precio', ['Cable', 'Bola', 'Diferencial', 'Arandela'])
        self.comprobar_en_las_dos('-precio', ['Diferencial', 'Bola', 'Cable', 'Arandela'])

    def test_por_cantidad_en_los_dos_sentidos(self):
        self.comprobar_en_las_dos('-cantidad', ['Cable', 'Diferencial', 'Bola', 'Arandela'])
        self.comprobar_en_las_dos('cantidad', ['Arandela', 'Bola', 'Diferencial', 'Cable'])

    def test_por_familia_en_los_dos_sentidos(self):
        self.comprobar_en_las_dos('familia', ['Bola', 'Arandela', 'Cable', 'Diferencial'])
        self.comprobar_en_las_dos('-familia', ['Cable', 'Diferencial', 'Bola', 'Arandela'])

    def test_por_tipo_los_que_no_tienen_van_siempre_al_final(self):
        self.comprobar_en_las_dos('tipo', ['Cable', 'Bola', 'Arandela', 'Diferencial'])
        self.comprobar_en_las_dos('-tipo', ['Bola', 'Cable', 'Arandela', 'Diferencial'])

    def test_un_orden_que_no_existe_deja_el_de_siempre(self):
        self.comprobar_en_las_dos('proveedor__secreto', ['Bola', 'Arandela', 'Cable', 'Diferencial'])

    def test_un_trabajador_no_ve_precios_ni_puede_ordenar_por_ellos(self):
        self.client.force_login(self.peon)
        self.assertEqual(self.nombres('almacen', orden='precio'), ['Bola', 'Arandela', 'Cable', 'Diferencial'])
        respuesta = self.client.get(reverse('almacen'))
        self.assertNotContains(respuesta, '€')
        self.assertNotContains(respuesta, 'value="precio"')
        self.assertContains(respuesta, 'value="-cantidad"')

    def test_oficina_ve_el_precio_en_almacen_y_la_cantidad_en_precios(self):
        self.client.force_login(self.oficina)
        self.assertContains(self.client.get(reverse('almacen')), '40,00 €/ud')
        self.assertContains(self.client.get(reverse('lista_materiales')), '20 ud')

    def test_el_orden_se_mantiene_al_pulsar_los_botones_de_la_lista(self):
        self.client.force_login(self.oficina)
        for pagina, boton in (('almacen', 'hay=si'), ('lista_materiales', 'clase=PRI')):
            respuesta = self.client.get(reverse(pagina), {'orden': '-precio'})
            self.assertContains(respuesta, f'?orden=-precio&amp;{boton}')

    def test_filtrar_por_familia_y_tipo(self):
        self.client.force_login(self.oficina)
        for pagina in ('lista_materiales', 'almacen'):
            self.assertEqual(self.nombres(pagina, categoria='FON'), ['Bola', 'Arandela'])
            self.assertEqual(self.nombres(pagina, categoria='FON', tipo=self.valvulas.pk), ['Bola'])

    def test_elegir_un_tipo_sin_familia_elige_tambien_su_familia(self):
        self.client.force_login(self.oficina)
        for pagina in ('lista_materiales', 'almacen'):
            respuesta = self.client.get(reverse(pagina), {'categoria': '', 'tipo': self.cables.pk})
            self.assertEqual([m.nombre for m in respuesta.context['materiales']], ['Cable'])
            self.assertEqual(respuesta.context['categoria_actual'], 'ELE')

    def test_al_cambiar_de_familia_no_vale_el_tipo_de_la_otra(self):
        self.client.force_login(self.oficina)
        self.assertEqual(self.nombres('almacen', categoria='FON', tipo=self.cables.pk), ['Bola', 'Arandela'])

    def test_los_desplegables_dicen_cuantos_hay_con_la_busqueda(self):
        self.client.force_login(self.oficina)
        respuesta = self.client.get(reverse('almacen'), {'q': 'bola'})
        self.assertContains(respuesta, 'Fontanería (1)')
        self.assertContains(respuesta, 'Electricidad (0)')
        self.assertContains(respuesta, 'Válvulas de prueba (1)')

    def test_quitar_filtros_solo_sale_si_hay_alguno(self):
        self.client.force_login(self.oficina)
        for pagina in ('lista_materiales', 'almacen'):
            self.assertNotContains(self.client.get(reverse(pagina), {'orden': 'nombre'}), 'Quitar filtros')
            self.assertContains(self.client.get(reverse(pagina), {'orden': 'nombre', 'categoria': 'FON'}),
                                'href="?orden=nombre">Quitar filtros')

    def test_tipos_se_filtra_por_familia_con_el_desplegable(self):
        self.client.force_login(self.oficina)
        respuesta = self.client.get(reverse('lista_tipos'), {'categoria': 'ELE'})
        self.assertContains(respuesta, '<option value="ELE" selected>')
        self.assertContains(respuesta, 'Cables de prueba')
        self.assertNotContains(respuesta, 'Válvulas de prueba')


class PrecioDesdeLaLista(PruebaBase):
    """En Precios, Oficina pone el precio en la misma fila, como las unidades en Almacén."""

    def setUp(self):
        self.client.force_login(self.oficina)
        self.url = reverse('material_precio', args=[self.tuberia.pk])

    def precio(self):
        self.tuberia.refresh_from_db()
        return self.tuberia.precio

    def test_cada_fila_tiene_su_casilla(self):
        respuesta = self.client.get(reverse('lista_materiales'))
        self.assertContains(respuesta, f'action="{self.url}"')
        self.assertContains(respuesta, 'value="3.40"')

    def test_guarda_y_vuelve_a_la_misma_lista(self):
        volver = reverse('lista_materiales') + '?orden=precio&q=ppr'
        for escrito, guardado in (('4.25', '4.25'), ('1,5', '1.50'), ('0', '0')):
            respuesta = self.client.post(self.url, {'precio': escrito, 'volver': volver})
            self.assertRedirects(respuesta, volver, fetch_redirect_response=False)
            self.assertEqual(self.precio(), Decimal(guardado))

    def test_no_acepta_valores_que_no_son_un_precio(self):
        for valor in ('-1', 'caro', '', 'NaN', '1e9', '0.004'):
            respuesta = self.client.post(self.url, {'precio': valor, 'volver': 'https://otra-web.com/'})
            self.assertEqual(respuesta.url, reverse('lista_materiales'))
            self.assertEqual(self.precio(), Decimal('3.40'), valor)

    def test_un_trabajador_no_puede(self):
        self.client.force_login(self.oficial)
        self.assertNotEqual(self.client.post(self.url, {'precio': '1'}).status_code, 200)
        self.assertEqual(self.precio(), Decimal('3.40'))
        self.client.force_login(self.oficina)
        self.assertEqual(self.client.get(self.url).status_code, 405)
