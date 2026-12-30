"""Las subcontratas ya no se apuntan por horas, solo por importe. Las horas antiguas se conservan."""
from datetime import date
from decimal import Decimal

from django.urls import reverse

from gestion.economia import resumen
from gestion.forms import PuestoForm
from gestion.models import Consumo, Material, TarifaHora

from .base import PruebaBase


class SubcontrataPorImporte(PruebaBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.puesto, _ = Material.objects.get_or_create(
            nombre='Hora Subcontrata', defaults={'categoria': cls.hora_peon.categoria, 'unidad': 'H', 'precio': Decimal('50')})
        cls.antigua = Consumo.objects.create(proyecto=cls.obra, material=cls.puesto, campo=cls.electricidad,
                                             trabajador=cls.oficina, cantidad=Decimal('8'), precio_unitario=Decimal('50'),
                                             fecha=date(2026, 12, 1))
        cls.ficha = reverse('detalle_proyecto', args=[cls.obra.pk])

    def setUp(self):
        self.client.force_login(self.oficina)

    def test_no_se_ofrece_ni_se_admite_por_horas(self):
        puestos = self.client.get(self.ficha).context['formulario_horas'].fields['material'].queryset
        self.assertIn(self.hora_oficial, puestos)
        self.assertNotIn(self.puesto, puestos)
        respuesta = self.client.post(self.ficha, {'apunte': 'horas', 'material': self.puesto.pk, 'campo': self.electricidad.pk,
                                                  'cantidad': '2', 'fecha': '2026-12-02'})
        self.assertContains(respuesta, 'Las subcontratas se añaden en la ficha del trabajo')
        self.assertEqual(self.obra.consumos.count(), 1)

    def test_tampoco_sin_conexion_ni_en_precios(self):
        nombres = [p['nombre'] for p in self.client.get(reverse('horas_datos')).json()['puestos']]
        self.assertIn('Oficial', nombres)
        self.assertNotIn('Subcontrata', nombres)
        TarifaHora.objects.create(puesto=self.puesto, campo=self.electricidad, precio=Decimal('50'))
        precios = self.client.get(reverse('precios_horas')).context
        self.assertNotIn(self.puesto, precios['puestos'])
        self.assertNotIn(self.puesto, [fila['puesto'] for fila in precios['filas']])
        self.assertFalse(PuestoForm({'nombre': 'Subcontrata', 'precio': '50'}).is_valid())

    def test_las_horas_antiguas_siguen_contando_y_se_corrigen(self):
        self.assertEqual(resumen(self.obra).en_subcontratas, Decimal('400'))
        self.client.post(reverse('consumo_editar', args=[self.antigua.pk]), {
            'material': self.puesto.pk, 'campo': self.electricidad.pk, 'cantidad': '6', 'fecha': '2026-12-01'})
        self.assertEqual(resumen(self.obra).en_subcontratas, Decimal('300'))

    def test_no_se_pueden_repetir(self):
        repetir = reverse('consumo_repetir', args=[self.antigua.pk])
        self.assertNotContains(self.client.get(self.ficha), repetir)
        self.client.post(repetir)
        self.assertEqual(self.obra.consumos.count(), 1)
