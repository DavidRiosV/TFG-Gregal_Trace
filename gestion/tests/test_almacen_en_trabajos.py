"""Material que sale del almacén al apuntarlo en un trabajo: se descuenta y, si se quita, vuelve."""
from datetime import date
from decimal import Decimal

from django.urls import reverse

from gestion import existencias
from gestion.models import Consumo, Material, Proyecto

from .base import PruebaBase


class AlmacenEnTrabajosTests(PruebaBase):
    def setUp(self):
        Material.objects.filter(pk=self.tuberia.pk).update(stock=Decimal('10'))
        self.otro = Material.objects.create(nombre='Tubería PPR 32 mm', categoria=self.tuberia.categoria, unidad='M',
                                            precio=5, stock=4)
        self.client.force_login(self.oficina)
        self.ficha = reverse('detalle_proyecto', args=[self.obra.pk])

    def quedan(self, material=None):
        return Material.objects.get(pk=(material or self.tuberia).pk).stock

    def datos(self, cantidad='3', material=None, almacen=True, **mas):
        datos = {'apunte': 'material', 'material': (material or self.tuberia).pk, 'cantidad': cantidad,
                 'fecha': date.today().isoformat(), 'buscar': 'PPR', **mas}
        if almacen:
            datos['del_almacen'] = 'on'
        return datos

    def apuntar(self, *args, **kwargs):
        return self.client.post(self.ficha, self.datos(*args, **kwargs), follow=True)

    def apunte(self, cantidad=3, almacen=True, proyecto=None):
        consumo = Consumo(proyecto=proyecto or self.obra, material=self.tuberia, trabajador=self.oficina,
                          cantidad=Decimal(cantidad), precio_unitario=1, fecha=date.today(), del_almacen=almacen)
        existencias.guardar(consumo)
        return consumo

    def editar(self, consumo, *args, **kwargs):
        return self.client.post(reverse('consumo_editar', args=[consumo.pk]), self.datos(*args, **kwargs), follow=True)

    # --- Apuntar ---
    def test_lo_que_sale_del_almacen_se_descuenta(self):
        respuesta = self.apuntar('3')
        self.assertTrue(Consumo.objects.get().del_almacen)
        self.assertEqual(self.quedan(), 7)
        self.assertContains(respuesta, 'Quedan 7 m en el almacén')
        self.assertContains(respuesta, 'Del almacén')

    def test_sin_marcarlo_el_almacen_no_cambia(self):
        self.apuntar('3', almacen=False)
        self.assertFalse(Consumo.objects.get().del_almacen)
        self.assertEqual(self.quedan(), 10)

    def test_no_se_puede_sacar_mas_de_lo_que_hay(self):
        respuesta = self.apuntar('10.5')
        self.assertContains(respuesta, 'En el almacén solo quedan 10 m')
        self.assertFalse(Consumo.objects.exists())
        self.assertEqual(self.quedan(), 10)

    def test_se_puede_sacar_todo(self):
        respuesta = self.apuntar('10')
        self.assertEqual(self.quedan(), 0)
        self.assertContains(respuesta, 'Ya no queda en el almacén')

    def test_si_otra_persona_lo_saca_antes_no_queda_en_negativo(self):
        consumo = Consumo(proyecto=self.obra, material=self.tuberia, trabajador=self.oficina, cantidad=Decimal('8'),
                          precio_unitario=1, del_almacen=True)
        self.apunte(5)
        with self.assertRaises(existencias.NoHaySuficiente):
            existencias.guardar(consumo)
        self.assertEqual(self.quedan(), 5)
        self.assertEqual(Consumo.objects.count(), 1)

    def test_la_lista_dice_cuanto_hay(self):
        respuesta = self.client.get(self.ficha, {'buscar': 'PPR'})
        self.assertContains(respuesta, 'data-stock="10 m"')
        self.assertContains(respuesta, '10 m en almacén')
        self.assertContains(respuesta, 'name="del_almacen"')

    # --- Cambiar ---
    def test_cambiar_la_cantidad_ajusta_la_diferencia(self):
        consumo = self.apunte(3)
        self.editar(consumo, '5')
        self.assertEqual(self.quedan(), 5)
        self.editar(consumo, '1')
        self.assertEqual(self.quedan(), 9)

    def test_al_editar_cuenta_lo_que_ya_habia_sacado(self):
        consumo = self.apunte(8)
        self.assertContains(self.client.get(reverse('consumo_editar', args=[consumo.pk]), {'buscar': 'PPR'}), 'data-stock="10 m"')
        self.editar(consumo, '10')
        self.assertEqual(self.quedan(), 0)
        self.assertContains(self.editar(consumo, '11'), 'En el almacén solo quedan 10 m')
        self.assertEqual(self.quedan(), 0)

    def test_cambiar_de_material_devuelve_uno_y_saca_el_otro(self):
        consumo = self.apunte(3)
        self.editar(consumo, '2', material=self.otro)
        self.assertEqual((self.quedan(), self.quedan(self.otro)), (10, 2))

    def test_quitar_y_poner_la_marca(self):
        consumo = self.apunte(3)
        self.editar(consumo, '3', almacen=False)
        self.assertEqual(self.quedan(), 10)
        self.editar(consumo, '3')
        self.assertEqual(self.quedan(), 7)

    # --- Borrar y repetir ---
    def test_borrar_el_apunte_lo_devuelve(self):
        respuesta = self.client.post(reverse('consumo_eliminar', args=[self.apunte(3).pk]), follow=True)
        self.assertEqual(self.quedan(), 10)
        self.assertContains(respuesta, 'Vuelve al almacén: ')

    def test_borrar_uno_que_no_salio_del_almacen_no_suma(self):
        respuesta = self.client.post(reverse('consumo_eliminar', args=[self.apunte(3, almacen=False).pk]), follow=True)
        self.assertEqual(self.quedan(), 10)
        self.assertNotContains(respuesta, 'Vuelve al almacén: ')

    def test_borrar_un_trabajo_en_proceso_lo_devuelve(self):
        self.apunte(3)
        self.client.post(reverse('proyecto_eliminar', args=[self.obra.pk]))
        self.assertEqual(self.quedan(), 10)

    def test_borrar_un_trabajo_terminado_no_lo_devuelve(self):
        # Ese material ya está puesto en la obra
        self.apunte(3)
        Proyecto.objects.filter(pk=self.obra.pk).update(estado='TER', fecha_fin=date.today())
        self.client.post(reverse('proyecto_eliminar', args=[self.obra.pk]))
        self.assertEqual(self.quedan(), 7)

    def test_repetir_vuelve_a_sacar(self):
        consumo = self.apunte(4)
        self.client.post(reverse('consumo_repetir', args=[consumo.pk]))
        self.assertEqual(self.quedan(), 2)
        respuesta = self.client.post(reverse('consumo_repetir', args=[consumo.pk]), follow=True)
        self.assertContains(respuesta, 'En el almacén solo quedan 2 m')
        self.assertEqual((self.quedan(), Consumo.objects.count()), (2, 2))

    # --- Quién ---
    def test_un_trabajador_no_saca_material(self):
        self.client.force_login(self.oficial)
        self.apuntar('3')
        self.assertEqual(self.quedan(), 10)

    def test_el_material_de_un_albaran_no_sale_del_almacen(self):
        from gestion.models import Albaran, LineaAlbaran
        consumo = self.apunte(3, almacen=False)
        albaran = Albaran.objects.create(proyecto=self.obra, subido_por=self.oficina, archivo='a.pdf')
        LineaAlbaran.objects.create(albaran=albaran, texto='Tubería', material=self.tuberia, cantidad=3, consumo=consumo)
        self.assertNotContains(self.client.get(reverse('consumo_editar', args=[consumo.pk])), 'name="del_almacen"')
        self.editar(consumo, '3')
        self.assertEqual(self.quedan(), 10)
