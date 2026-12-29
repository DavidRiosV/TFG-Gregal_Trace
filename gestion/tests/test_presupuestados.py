"""Estados «Presupuestado» (en estudio) y «Rechazado»: cómo se pasa de uno a otro y dónde salen."""
from datetime import date, timedelta
from decimal import Decimal

from django.urls import reverse

from gestion.forms import CitaGestionForm
from gestion.models import Consumo, Proyecto

from .base import PruebaBase


class PresupuestadosYRechazados(PruebaBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.estudio = Proyecto.objects.create(nombre='OBR26050 · Hotel Pino', tipo='OBR', estado='PRE',
                                              presupuesto=Decimal('45000'), fecha_inicio=date.today() - timedelta(20))
        cls.no = Proyecto.objects.create(nombre='OBR26051 · Bar Olas', tipo='OBR', estado='REC', presupuesto=Decimal('9000'))
        cls.lista = reverse('lista_proyectos', args=['obras'])

    def setUp(self):
        self.client.force_login(self.oficina)

    def cambiar(self, proyecto, estado):
        respuesta = self.client.post(reverse('cambiar_estado', args=[proyecto.pk]), {'estado': estado})
        proyecto.refresh_from_db()
        return respuesta

    def test_cada_uno_sale_en_su_filtro(self):
        en_proceso = self.client.get(self.lista)
        self.assertNotContains(en_proceso, 'Hotel Pino')
        self.assertNotContains(en_proceso, 'Bar Olas')
        presupuestados = self.client.get(self.lista, {'estado': 'PRE'})
        self.assertContains(presupuestados, 'Hotel Pino')
        self.assertNotContains(presupuestados, 'Bar Olas')
        self.assertContains(presupuestados, '45.000 €')
        self.assertContains(self.client.get(self.lista, {'estado': 'REC'}), 'Bar Olas')

    def test_aceptarlo_lo_pone_en_proceso_con_inicio_hoy(self):
        self.assertContains(self.client.get(reverse('detalle_proyecto', args=[self.estudio.pk])), 'Aceptado')
        self.cambiar(self.estudio, 'PRO')
        self.assertEqual((self.estudio.estado, self.estudio.fecha_inicio), ('PRO', date.today()))

    def test_rechazarlo_y_volver_a_estudiarlo(self):
        self.cambiar(self.estudio, 'REC')
        self.assertEqual(self.estudio.estado, 'REC')
        self.cambiar(self.estudio, 'PRE')
        self.assertEqual(self.estudio.estado, 'PRE')

    def test_no_se_puede_saltar_de_estado(self):
        self.cambiar(self.no, 'TER')
        self.assertEqual(self.no.estado, 'REC')
        self.cambiar(self.obra, 'REC')
        self.assertEqual(self.obra.estado, 'PRO')

    def test_se_puede_crear_presupuestado(self):
        url = reverse('proyecto_crear', args=['obras'])
        self.assertContains(self.client.get(url, {'estado': 'PRE'}), '<option value="PRE" selected>')
        datos = {'nombre': 'Casa Nueva', 'fecha_inicio': '2026-12-29', 'estado': 'PRE'}
        self.client.post(url, datos)
        self.assertEqual(Proyecto.objects.get(nombre='Casa Nueva').estado, 'PRE')
        self.client.post(url, {**datos, 'nombre': 'Otra', 'estado': 'TER'})
        self.assertFalse(Proyecto.objects.filter(nombre='Otra').exists())

    def test_no_admite_horas_ni_material_hasta_aceptarlo(self):
        ficha = reverse('detalle_proyecto', args=[self.estudio.pk])
        respuesta = self.client.get(ficha)
        self.assertNotContains(respuesta, 'href="#horas"')
        self.assertContains(respuesta, 'href="#presupuestar"')
        apunte = Consumo.objects.create(proyecto=self.estudio, material=self.tuberia, trabajador=self.oficina,
                                        cantidad=1, precio_unitario=1)
        self.client.post(reverse('consumo_repetir', args=[apunte.pk]))
        self.assertEqual(self.estudio.consumos.count(), 1)

    def test_el_operario_no_los_ve_en_el_listado_ni_en_el_buscador(self):
        self.client.force_login(self.oficial)
        for estado in ('PRE', 'REC', 'todos'):
            respuesta = self.client.get(self.lista, {'estado': estado})
            self.assertNotContains(respuesta, 'Hotel Pino')
            self.assertNotContains(respuesta, 'Bar Olas')
        self.assertNotContains(self.client.get(self.lista), 'Presupuestados')
        self.assertEqual(self.client.get(reverse('buscar'), {'q': 'Hotel Pino'}).json()['resultados'], [])

    def test_no_cuentan_en_el_balance_general(self):
        for vista in ('gastos', 'presupuestos'):
            respuesta = self.client.get(reverse('estadisticas'), {'vista': vista})
            self.assertNotContains(respuesta, 'Hotel Pino')
            self.assertNotContains(respuesta, 'Bar Olas')

    def test_un_rechazado_con_gastos_si_sale_en_los_gastos(self):
        Consumo.objects.create(proyecto=self.no, material=self.tuberia, trabajador=self.oficina, cantidad=1, precio_unitario=5)
        self.assertContains(self.client.get(reverse('estadisticas'), {'vista': 'gastos'}), 'Bar Olas')

    def test_en_las_citas_se_ofrecen_los_presupuestados_pero_no_los_rechazados(self):
        trabajos = CitaGestionForm().fields['proyecto'].queryset
        self.assertIn(self.estudio, trabajos)
        self.assertNotIn(self.no, trabajos)

    def test_editar_a_presupuestado_no_lleva_fecha_de_fin_y_una_urgencia_no_puede(self):
        url = reverse('proyecto_editar', args=[self.obra.pk])
        datos = {'nombre': self.obra.nombre, 'tipo': 'OBR', 'fecha_inicio': '2026-01-01', 'estado': 'PRE'}
        self.assertContains(self.client.post(url, {**datos, 'fecha_fin': '2026-02-01'}), 'no lleva fecha de fin')
        self.assertContains(self.client.post(url, {**datos, 'tipo': 'URG'}), 'Una urgencia no puede')
        self.client.post(url, datos)
        self.obra.refresh_from_db()
        self.assertEqual(self.obra.estado, 'PRE')
