"""Pestaña «Presupuestar»: lo que se cree que se va a gastar en cada campo, comparado en Balance con lo gastado."""
from decimal import Decimal

from django.urls import reverse

from gestion.economia import estimado_y_real, resumen
from gestion.models import CampoHora, Categoria, Consumo, Estimacion, GastoSubcontrata, Material, Proyecto

from .base import PruebaBase, subcontrata


class Presupuestar(PruebaBase):
    def setUp(self):
        self.client.force_login(self.oficina)
        self.ficha = reverse('detalle_proyecto', args=[self.obra.pk])
        self.fontaneria = CampoHora.objects.get(nombre='Fontanería')
        self.familia, _ = Categoria.objects.get_or_create(codigo='ELE', defaults={'nombre': 'Electricidad'})
        self.cable = Material.objects.create(nombre='Cable de prueba', categoria=self.familia, precio=Decimal('2'))

    def guardar(self, **datos):
        return self.client.post(self.ficha, {'apunte': 'estimacion', **datos})

    def horas(self, cantidad, campo):
        Consumo.objects.create(proyecto=self.obra, material=self.hora_oficial, trabajador=self.oficial, campo=campo,
                               cantidad=Decimal(cantidad), precio_unitario=Decimal('30'))

    def fila(self, grupo, nombre):
        grupos = {g['nombre']: g for g in estimado_y_real(self.obra)['grupos']}
        return next(f for f in grupos[grupo]['filas'] if f['nombre'] == nombre)

    def test_la_pestana_tiene_una_casilla_por_campo_familia_y_subcontratas(self):
        respuesta = self.client.get(self.ficha)
        self.assertContains(respuesta, 'href="#presupuestar"')
        for nombre in (f'horas_{self.electricidad.pk}', f'horas_{self.fontaneria.pk}', 'material_ELE', 'subcontratas'):
            self.assertContains(respuesta, f'name="{nombre}"')
        self.assertNotContains(respuesta, 'name="material_MOB"')

    def test_guarda_cada_campo_y_sale_al_volver(self):
        respuesta = self.guardar(**{f'horas_{self.electricidad.pk}': '2000', 'material_ELE': '1500.50', 'subcontratas': '300'})
        self.assertRedirects(respuesta, self.ficha + '#economia', fetch_redirect_response=False)
        self.assertEqual(sum(e.importe for e in self.obra.estimaciones.all()), Decimal('3800.50'))
        self.assertContains(self.client.get(self.ficha), 'value="1500.50"')

    def test_vaciar_una_casilla_la_quita_y_no_se_duplican(self):
        self.guardar(material_ELE='100', subcontratas='300')
        self.guardar(material_ELE='150', subcontratas='')
        self.assertEqual([e.importe for e in self.obra.estimaciones.all()], [Decimal('150')])

    def test_no_se_guarda_un_importe_negativo(self):
        self.assertContains(self.guardar(material_ELE='-5', subcontratas='8'), 'No puede ser negativo.')
        self.assertFalse(Estimacion.objects.exists())

    def test_compara_cada_campo_con_lo_gastado(self):
        self.guardar(**{f'horas_{self.electricidad.pk}': '100', 'material_ELE': '50'})
        self.horas('4', self.electricidad)     # 120 €: 20 más de lo previsto
        self.horas('1', self.fontaneria)       # 30 € que no se habían previsto
        Consumo.objects.create(proyecto=self.obra, material=self.cable, trabajador=self.oficina, cantidad=Decimal('10'),
                               precio_unitario=Decimal('2'))
        luz = self.fila('Mano de obra', 'Electricidad')
        self.assertEqual((luz['estimado'], luz['real'], luz['diferencia'], luz['pasado']), (100, 120, 20, True))
        agua = self.fila('Mano de obra', 'Fontanería')
        self.assertEqual((agua['estimado'], agua['real'], agua['pasado']), (0, 30, True))
        cable = self.fila('Materiales', 'Electricidad')
        self.assertEqual((cable['real'], cable['diferencia'], cable['pasado']), (20, 30, False))

    def test_el_total_real_es_el_gasto_del_balance(self):
        self.guardar(subcontratas='1000')
        self.horas('2', self.electricidad)
        self.horas('1', None)
        GastoSubcontrata.objects.create(proyecto=self.obra, empresa=subcontrata('Pladur'), importe=Decimal('400'))
        total = estimado_y_real(self.obra)['total']
        self.assertEqual((total['estimado'], total['real']), (Decimal('1000'), resumen(self.obra).gastado))
        self.assertEqual(total['real'], Decimal('490'))

    def test_beneficio_si_se_cumple_lo_estimado(self):
        self.guardar(subcontratas='7000')
        self.assertIsNone(estimado_y_real(self.obra)['beneficio'])
        self.obra.presupuesto = Decimal('10000')
        datos = estimado_y_real(self.obra)
        self.assertEqual((datos['beneficio'], datos['margen']), (Decimal('3000'), Decimal('30.0')))

    def test_balance_sale_con_y_sin_estimacion(self):
        self.assertContains(self.client.get(self.ficha), 'Todavía no has presupuestado')
        self.guardar(subcontratas='1234')
        respuesta = self.client.get(self.ficha)
        self.assertContains(respuesta, 'Estimado y real')
        self.assertContains(respuesta, '1.234,00 €')

    def test_ingenieria_solo_presupuesta_ingeniero_y_subcontratas(self):
        Proyecto.objects.filter(pk=self.obra.pk).update(tipo='ING')
        self.assertNotContains(self.client.get(self.ficha), 'name="material_ELE"')
        self.guardar(horas_0='500', subcontratas='200')
        self.obra.refresh_from_db()
        self.assertEqual(self.fila('Mano de obra', 'Ingeniero')['estimado'], Decimal('500'))
        self.assertContains(self.client.get(self.ficha), 'Estimado y real')

    def test_si_lo_estimado_pasa_del_presupuesto_se_avisa(self):
        self.guardar(subcontratas='1200')
        Proyecto.objects.filter(pk=self.obra.pk).update(presupuesto=Decimal('1000'))
        self.assertContains(self.client.get(self.ficha), 'pasa del presupuesto acordado en <strong class="importe--negativo">200,00 €')

    def test_no_se_borra_un_campo_o_familia_presupuestados(self):
        nuevo = CampoHora.objects.create(nombre='Domótica')
        familia = Categoria.objects.create(codigo='ZZZ', nombre='Riego')
        self.guardar(**{f'horas_{nuevo.pk}': '10', 'material_ZZZ': '20'})
        self.client.post(reverse('campo_hora_eliminar', args=[nuevo.pk]))
        self.client.post(reverse('categoria_eliminar', args=[familia.pk]))
        self.assertEqual(self.obra.estimaciones.count(), 2)

    def test_el_operario_ni_la_ve_ni_la_cambia(self):
        self.guardar(subcontratas='1234')
        self.client.force_login(self.oficial)
        self.assertNotContains(self.client.get(self.ficha), 'presupuestar')
        self.guardar(subcontratas='1')
        self.assertEqual(self.obra.estimaciones.get().importe, Decimal('1234'))
