"""Almacén: qué materiales tiene cada proveedor y a qué precio (solo Oficina)."""
from datetime import date
from decimal import Decimal

from django.urls import reverse

from gestion.models import Contacto, Material, PrecioProveedor

from .base import PruebaBase


class ProveedoresEnAlmacen(PruebaBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        familia = cls.tuberia.categoria
        cls.codo = Material.objects.create(nombre='Codo 25', categoria=familia, precio=Decimal('0.50'))
        cls.te = Material.objects.create(nombre='Te 25', categoria=familia, precio=Decimal('0.40'), proveedor='Würth')
        cls.suelto = Material.objects.create(nombre='Cinta', categoria=familia, precio=0)
        for material, proveedor, precio in ((cls.codo, 'Mariano Juan', '0.34'), (cls.codo, 'Antonio Cabot', '0.68'),
                                            (cls.te, 'Mariano Juan', '0.81'), (cls.tuberia, 'Mariano Juan', '0.10')):
            PrecioProveedor.objects.create(material=material, proveedor=proveedor, precio=Decimal(precio))

    def setUp(self):
        self.client.force_login(self.oficina)
        self.url = reverse('almacen')

    def lista(self, **datos):
        respuesta = self.client.get(self.url, datos)
        return respuesta, [m.nombre for m in respuesta.context['materiales']]

    def guardar(self, material, *filas, **datos):
        return self.client.post(reverse('material_proveedores', args=[material.pk]),
                                {'proveedor': [f[0] for f in filas], 'precio': [f[1] for f in filas], **datos})

    def precios(self, material):
        return {p.proveedor: p.precio for p in material.precios_proveedor.all()}

    def test_el_desplegable_dice_cuantos_materiales_tiene_cada_uno(self):
        respuesta, _ = self.lista()
        self.assertEqual([(o['nombre'], o['n']) for o in respuesta.context['opciones_proveedor']],
                         [('Antonio Cabot', 1), ('Mariano Juan', 3), ('Würth', 1)])

    def test_filtrar_ensena_sus_materiales_con_su_precio(self):
        respuesta, nombres = self.lista(proveedor='mariano juan')
        self.assertEqual(sorted(nombres), ['Codo 25', 'Te 25', 'Tubería PPR 25 mm'])
        self.assertContains(respuesta, 'Precio de Mariano Juan')
        self.assertContains(respuesta, '<td class="num">0,34 €/ud</td>', html=True)
        # El proveedor habitual cuenta con el precio del material
        self.assertEqual(self.lista(proveedor='Würth')[1], ['Te 25'])
        self.assertEqual(self.lista(proveedor='Nadie')[0].context['proveedor_actual'], '')

    def test_se_ordena_por_el_precio_de_ese_proveedor(self):
        self.assertEqual(self.lista(proveedor='Mariano Juan', orden='precio')[1], ['Tubería PPR 25 mm', 'Codo 25', 'Te 25'])
        self.assertEqual(self.lista(proveedor='Mariano Juan', orden='-precio')[1], ['Te 25', 'Codo 25', 'Tubería PPR 25 mm'])

    def test_sin_filtro_cada_material_dice_todos_sus_proveedores(self):
        respuesta, _ = self.lista(q='codo')
        self.assertContains(respuesta, 'Mariano Juan')
        self.assertContains(respuesta, '0,68 €')

    def test_un_trabajador_no_lo_ve(self):
        self.client.force_login(self.peon)
        respuesta, nombres = self.lista(proveedor='Mariano Juan')
        self.assertEqual(len(nombres), 4)
        self.assertNotContains(respuesta, 'Mariano Juan')
        self.assertNotEqual(self.guardar(self.codo, ('Otro', '1')).status_code, 200)
        self.assertEqual(len(self.precios(self.codo)), 2)

    def test_anadir_cambiar_y_quitar_desde_la_lista(self):
        volver = self.url + '?q=codo'
        respuesta = self.guardar(self.codo, ('Mariano Juan', '0,36'), ('Antonio Cabot', ''), ('  grupo   Siete ', '1.2'),
                                 volver=volver)
        self.assertRedirects(respuesta, volver, fetch_redirect_response=False)
        self.assertEqual(self.precios(self.codo), {'Mariano Juan': Decimal('0.36'), 'grupo Siete': Decimal('1.20')})
        # De dos formas de escribirlo, vale la que ya existe
        self.guardar(self.te, ('MARIANO JUAN', '0.90'))
        self.assertEqual(self.precios(self.te), {'Mariano Juan': Decimal('0.90')})
        self.assertEqual(PrecioProveedor.objects.get(material=self.te).fecha, date.today())

    def elegido(self, material):
        material.refresh_from_db()
        return material.proveedor, material.precio

    def test_al_guardar_el_material_se_queda_con_el_mas_barato(self):
        respuesta = self.guardar(self.codo, ('Grupo Siete', '0.30'), volver=self.url)
        self.assertEqual(self.elegido(self.codo), ('Grupo Siete', Decimal('0.30')))
        self.assertContains(self.client.get(respuesta.url), 'Su precio pasa a 0,30 €, el de Grupo Siete')
        # Si sube o se quita el más barato, pasa al siguiente
        self.guardar(self.codo, ('Grupo Siete', '0.90'))
        self.assertEqual(self.elegido(self.codo), ('Mariano Juan', Decimal('0.34')))
        self.guardar(self.codo, ('Mariano Juan', ''))
        self.assertEqual(self.elegido(self.codo), ('Antonio Cabot', Decimal('0.68')))

    def test_si_empata_con_antonio_cabot_se_coge_el_otro(self):
        self.guardar(self.codo, ('Mariano Juan', '0.68'))
        self.assertEqual(self.elegido(self.codo), ('Mariano Juan', Decimal('0.68')))
        # Entre los demás, el que ya tenía
        self.guardar(self.codo, ('Grupo Siete', '0.68'))
        self.assertEqual(self.elegido(self.codo), ('Mariano Juan', Decimal('0.68')))

    def test_el_proveedor_habitual_sin_precio_apuntado_cuenta_con_el_del_material(self):
        self.guardar(self.te, ('Mariano Juan', '0.90'))
        self.assertEqual(self.elegido(self.te), ('Würth', Decimal('0.40')))
        # Al cambiar a otro más barato, el suyo no se pierde
        self.guardar(self.te, ('Mariano Juan', '0.35'))
        self.assertEqual(self.elegido(self.te), ('Mariano Juan', Decimal('0.35')))
        self.assertEqual(self.precios(self.te)['Würth'], Decimal('0.40'))

    def test_sin_ningun_proveedor_el_precio_se_queda_como_esta(self):
        self.guardar(self.codo, ('Mariano Juan', ''), ('Antonio Cabot', ''))
        self.assertEqual(self.elegido(self.codo), ('', Decimal('0.50')))

    def test_si_algo_esta_mal_no_guarda_nada(self):
        for filas in ([('Mariano Juan', '9'), ('Nuevo', 'caro')], [('Mariano Juan', '-1')], [('', '3')], [('Nuevo', '0')],
                      [('x' * 101, '3')], [('Nuevo', '0.001')]):
            self.guardar(self.codo, *filas)
            self.assertEqual(self.precios(self.codo), {'Mariano Juan': Decimal('0.34'), 'Antonio Cabot': Decimal('0.68')})

    def test_contactos_cuenta_enlaza_y_cambia_el_nombre(self):
        contacto = Contacto.objects.create(tipo=Contacto.PROVEEDOR, nombre='Mariano Juan')
        respuesta = self.client.get(reverse('contactos', args=['proveedores']))
        self.assertContains(respuesta, '3 materiales')
        self.assertContains(respuesta, reverse('almacen') + '?proveedor=Mariano+Juan')
        self.client.post(reverse('contacto_editar', args=[contacto.pk]), {'nombre': 'Comercial Mariano Juan'})
        self.assertIn('Comercial Mariano Juan', self.precios(self.codo))
        self.client.post(reverse('contacto_eliminar', args=[contacto.pk]))
        self.assertTrue(Contacto.objects.filter(pk=contacto.pk).exists())
