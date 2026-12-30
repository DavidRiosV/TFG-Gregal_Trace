"""Apartado Ingeniería: como los demás trabajos, pero solo con gastos (horas de ingeniero y subcontratas)."""
from decimal import Decimal

from django.urls import reverse

from gestion.economia import resumen
from gestion.models import Consumo, GastoSubcontrata, Material, Proyecto, puesto_ingeniero, puestos_de_horas

from .base import PruebaBase, subcontrata


class IngenieriaTests(PruebaBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.trabajo = Proyecto.objects.create(nombre='Proyecto FV Hotel', tipo='ING')
        cls.ficha = reverse('detalle_proyecto', args=[cls.trabajo.pk])
        cls.lista = reverse('lista_proyectos', args=['ingenieria'])
        cls.puesto = puesto_ingeniero()
        Material.objects.filter(pk=cls.puesto.pk).update(precio=Decimal('45'))

    def setUp(self):
        self.client.force_login(self.oficina)

    def apuntar(self, **cambios):
        return self.client.post(self.ficha, {'apunte': 'horas', 'cantidad': '2', 'fecha': '2026-05-10', **cambios}, follow=True)

    def test_crear_desde_su_listado(self):
        self.client.post(reverse('proyecto_crear', args=['ingenieria']), {'nombre': 'Legalización', 'fecha_inicio': '2026-05-01'})
        self.assertEqual(Proyecto.objects.get(nombre__icontains='Legalización').tipo, 'ING')
        self.assertContains(self.client.get(self.lista), 'Legalización')

    def test_solo_sale_en_el_menu_de_quien_gestiona(self):
        self.assertContains(self.client.get(reverse('index')), self.lista)
        self.client.force_login(self.oficial)
        self.assertNotContains(self.client.get(reverse('index')), self.lista)

    def test_la_ficha_no_tiene_material_albaranes_ni_cobros(self):
        respuesta = self.client.get(self.ficha)
        for texto in ('data-pestana="apuntar"', 'data-pestana="albaranes"', 'Certificaciones', 'value="ingreso"',
                      'value="economia"', 'data-graficos-trabajo'):
            self.assertNotContains(respuesta, texto)
        for texto in ('Horas de ingeniero', 'value="subcontrata"'):
            self.assertContains(respuesta, texto)
        obra = self.client.get(reverse('detalle_proyecto', args=[self.obra.pk]))
        for texto in ('data-pestana="apuntar"', 'data-pestana="albaranes"', 'value="ingreso"', 'data-graficos-trabajo'):
            self.assertContains(obra, texto)

    def test_apuntar_horas_de_ingeniero_y_subcontrata(self):
        # Aunque se mande otro puesto, se apunta el de ingeniero y no pide campo
        self.apuntar(material=self.hora_oficial.pk)
        consumo = Consumo.objects.get()
        self.assertEqual((consumo.material, consumo.campo, consumo.precio_unitario), (self.puesto, None, Decimal('45')))
        GastoSubcontrata.objects.create(proyecto=self.trabajo, empresa=subcontrata('Topógrafo'), importe=Decimal('300'))
        self.assertEqual(resumen(self.trabajo).gastado, Decimal('390'))
        self.assertContains(self.client.get(self.lista), '<td class="num" data-etiqueta="Gastos">390 €</td>', html=True)

    def test_corregir_las_horas(self):
        self.apuntar()
        consumo = Consumo.objects.get()
        self.client.post(reverse('consumo_editar', args=[consumo.pk]), {'cantidad': '3', 'fecha': '2026-05-10'})
        consumo.refresh_from_db()
        self.assertEqual((consumo.cantidad, consumo.material), (Decimal('3'), self.puesto))

    def test_no_se_puede_apuntar_lo_demas(self):
        for apunte in ('material', 'albaran', 'certificacion', 'ingreso', 'economia'):
            self.client.post(self.ficha, {'apunte': apunte, 'fecha': '2026-05-10', 'importe': '10', 'presupuesto': '10',
                                          'material': self.tuberia.pk, 'cantidad': '1'})
        self.trabajo.refresh_from_db()
        self.assertIsNone(self.trabajo.presupuesto)
        self.assertFalse(Consumo.objects.exists() or self.trabajo.certificaciones.exists() or self.trabajo.ingresos.exists())

    def test_un_operario_no_apunta(self):
        self.client.force_login(self.oficial)
        self.apuntar()
        self.assertFalse(Consumo.objects.exists())

    def test_avisa_si_la_hora_no_tiene_precio(self):
        self.assertNotContains(self.client.get(self.ficha), 'está a 0 €')
        Material.objects.filter(pk=self.puesto.pk).update(precio=0)
        self.assertContains(self.client.get(self.ficha), 'está a 0 €')
        self.assertContains(self.client.get(reverse('precios_horas')), 'Un solo precio, en los trabajos de Ingeniería')
        self.assertContains(self.client.get(reverse('material_editar', args=[self.puesto.pk])), 'Hora Ingeniero')

    def test_el_puesto_no_sale_en_las_obras(self):
        self.assertNotIn(self.puesto, puestos_de_horas())

    def test_no_sale_para_apuntar_sin_conexion(self):
        nombres = [t['nombre'] for t in self.client.get(reverse('horas_datos')).json()['trabajos']]
        self.assertIn(self.obra.nombre, nombres)
        self.assertNotIn(self.trabajo.nombre, nombres)
