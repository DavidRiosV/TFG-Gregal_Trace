"""Almacén: lo que vale cada material (precio x unidades), la suma de cada tipo y el total (solo Oficina)."""
from decimal import Decimal

from django.urls import reverse

from gestion.models import Material, PrecioProveedor, Tipo

from .base import PruebaBase


class ValorDelAlmacen(PruebaBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        familia = cls.tuberia.categoria
        Material.objects.update(stock=0)
        cls.laton = Tipo.objects.create(nombre='Latón', categoria=familia)
        cls.fusion = Tipo.objects.create(nombre='Fusión', categoria=familia)

        def crear(nombre, tipo, precio, stock):
            return Material.objects.create(nombre=nombre, categoria=familia, tipo=tipo, precio=Decimal(precio), stock=Decimal(stock))
        cls.codo = crear('Codo latón', cls.laton, '2.50', '400')
        cls.te = crear('Te latón', cls.laton, '10', '3')
        cls.manguito = crear('Manguito fusión', cls.fusion, '0.35', '10')
        cls.sin_precio = crear('Válvula rara', cls.fusion, '0', '7')
        cls.suelto = crear('Cinta suelta', None, '1', '1.5')
        cls.agotado = crear('Machón agotado', cls.laton, '99', '0')

    def setUp(self):
        self.client.force_login(self.oficina)

    def lista(self, **datos):
        return self.client.get(reverse('almacen'), datos)

    def test_cada_material_dice_su_precio_por_sus_unidades(self):
        respuesta = self.lista()
        valores = {m.nombre: m.valor for m in respuesta.context['materiales']}
        self.assertEqual(valores['Codo latón'], Decimal('1000'))
        self.assertEqual(valores['Manguito fusión'], Decimal('3.5'))
        self.assertEqual(valores['Machón agotado'], 0)
        self.assertContains(respuesta, 'Precio total')
        self.assertContains(respuesta, '1.000,00 €')

    def test_suma_de_cada_tipo_de_mas_a_menos_y_total(self):
        valor = self.lista().context['valor']
        self.assertEqual([(t['nombre'], t['total'], t['n']) for t in valor['tipos']],
                         [('Latón', Decimal('1030'), 2), ('Fusión', Decimal('3.5'), 2), ('Sin tipo', Decimal('1.5'), 1)])
        self.assertEqual(valor['total'], Decimal('1035'))
        self.assertEqual(valor['sin_precio'], 1)

    def test_la_suma_sigue_los_filtros(self):
        self.assertEqual(self.lista(q='latón').context['valor']['total'], Decimal('1030'))
        self.assertEqual(self.lista(tipo=self.fusion.pk).context['valor']['total'], Decimal('3.5'))
        self.assertEqual(self.lista(hay='no').context['valor']['total'], 0)

    def test_pulsar_un_tipo_filtra_por_el(self):
        url = self.lista().context['valor']['tipos'][0]['url']
        nombres = [m.nombre for m in self.client.get(reverse('almacen') + url).context['materiales']]
        self.assertEqual(sorted(nombres), ['Codo latón', 'Machón agotado', 'Te latón'])

    def test_se_ordena_por_precio_total(self):
        nombres = [m.nombre for m in self.lista(orden='-total').context['materiales']]
        self.assertEqual(nombres[:4], ['Codo latón', 'Te latón', 'Manguito fusión', 'Cinta suelta'])
        nombres = [m.nombre for m in self.lista(orden='total').context['materiales']]
        self.assertEqual(nombres[-1], 'Codo latón')

    def test_con_un_proveedor_elegido_cuenta_su_precio(self):
        for material, precio in ((self.codo, '1'), (self.te, '200')):
            PrecioProveedor.objects.create(material=material, proveedor='Würth', precio=Decimal(precio))
        respuesta = self.lista(proveedor='Würth', orden='-total')
        self.assertEqual([(m.nombre, m.valor) for m in respuesta.context['materiales']],
                         [('Te latón', Decimal('600')), ('Codo latón', Decimal('400'))])
        self.assertEqual(respuesta.context['valor']['total'], Decimal('1000'))

    def test_los_trabajadores_no_ven_ni_ordenan_por_importes(self):
        self.client.force_login(self.oficial)
        respuesta = self.lista(orden='-total')
        self.assertNotIn('valor', respuesta.context)
        self.assertNotContains(respuesta, 'Precio total')
        self.assertNotContains(respuesta, '€')
        self.assertEqual(respuesta.context['orden_actual'], 'familia')

    def test_en_precios_no_sale_ese_orden(self):
        respuesta = self.client.get(reverse('lista_materiales'), {'orden': '-total'})
        self.assertEqual(respuesta.context['orden_actual'], 'familia')
