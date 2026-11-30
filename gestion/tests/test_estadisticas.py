"""Economía de los trabajos (gastos, ingresos, beneficio y margen), sus gráficos y la página de Estadísticas."""
from datetime import date
from decimal import Decimal

from django.urls import reverse

from gestion.economia import material_por_clase, mes_a_mes, meses_de_proyecto, reparto_presupuesto, resumen
from gestion.models import Certificacion, Consumo, GastoSubcontrata, Proyecto

from .base import PruebaBase


class EconomiaPrecioCerrado(PruebaBase):
    """Trabajo sin certificaciones: el ingreso lo escribe Oficina y cuenta en el mes en que se terminó."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        # 10 m de tubería a 3,40 € = 34 € de material (marzo); 4 h de oficial a 30 € = 120 € de mano de obra (abril)
        Consumo.objects.create(proyecto=cls.obra, material=cls.tuberia, trabajador=cls.oficina,
                               cantidad=Decimal('10'), precio_unitario=Decimal('3.40'), fecha=date(2026, 3, 5))
        Consumo.objects.create(proyecto=cls.obra, material=cls.hora_oficial, trabajador=cls.oficial,
                               cantidad=Decimal('4'), precio_unitario=Decimal('30.00'), fecha=date(2026, 4, 2))

    def test_gastos_beneficio_y_margen(self):
        self.obra.ingreso = Decimal('500')
        self.obra.presupuesto = Decimal('450')
        self.obra.save()
        e = resumen(self.obra)
        self.assertEqual((e.material, e.mano_obra, e.horas), (Decimal('34.00'), Decimal('120.00'), Decimal('4')))
        self.assertEqual(e.gastado, Decimal('154.00'))
        self.assertEqual(e.beneficio, Decimal('346.00'))
        self.assertEqual(e.margen, Decimal('69.2'))                 # 346 / 500
        self.assertEqual(e.beneficio_previsto, Decimal('296.00'))   # 450 − 154

    def test_sin_ingreso_no_hay_beneficio(self):
        e = resumen(self.obra)
        self.assertIsNone(e.ingreso_real)
        self.assertIsNone(e.beneficio)
        self.assertIsNone(e.margen)

    def test_mes_a_mes_de_todos_los_trabajos(self):
        self.obra.ingreso = Decimal('500')
        self.obra.fecha_fin = date(2026, 6, 30)
        self.obra.save()
        meses = mes_a_mes(2026)
        self.assertEqual(meses[2]['material'], Decimal('34.00'))      # marzo
        self.assertEqual(meses[3]['mano_obra'], Decimal('120.00'))    # abril
        self.assertEqual(meses[5]['ingresos'], Decimal('500'))        # junio, cuando se terminó
        self.assertEqual(sum(m['gastos'] for m in meses), Decimal('154.00'))

    def test_meses_del_trabajo_para_la_pagina_anio(self):
        self.obra.ingreso = Decimal('500')
        self.obra.fecha_fin = date(2026, 5, 20)
        self.obra.save()
        datos = meses_de_proyecto(self.obra)
        anio = datos['anios']['2026']
        self.assertFalse(datos['con_certificaciones'])
        self.assertEqual(anio['material'][2], 34.0)     # marzo
        self.assertEqual(anio['personal'][3], 120.0)    # abril
        self.assertEqual(anio['horas'][3], 4.0)
        self.assertEqual(anio['ingresos'][4], 500.0)    # mayo, cuando se terminó
        self.assertEqual(sum(anio['ingresos']), 500.0)

    def test_sin_apuntes_no_hay_grafico(self):
        vacio = Proyecto.objects.create(nombre='Sin apuntes', tipo='URG')
        self.assertIsNone(meses_de_proyecto(vacio))

    def test_material_por_grupo(self):
        self.tuberia.clase = 'ACC'
        self.tuberia.save()
        grupos = {g['clave']: g for g in material_por_clase(self.obra)['grupos']}
        self.assertEqual(grupos['ACC']['importe'], Decimal('34.00'))       # las horas no cuentan
        self.assertEqual(grupos['ACC']['porcentaje'], Decimal('100.0'))
        self.assertEqual(grupos['PRI']['importe'], 0)


class EconomiaConCertificaciones(PruebaBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        # Gastos: 100 € de material (marzo) + 200 € de horas (abril) + 300 € de subcontrata (abril) = 600 €
        Consumo.objects.create(proyecto=cls.obra, material=cls.tuberia, trabajador=cls.oficina,
                               cantidad=Decimal('10'), precio_unitario=Decimal('10'), fecha=date(2026, 3, 5))
        Consumo.objects.create(proyecto=cls.obra, material=cls.hora_oficial, trabajador=cls.oficial,
                               cantidad=Decimal('5'), precio_unitario=Decimal('40'), fecha=date(2026, 4, 2))
        GastoSubcontrata.objects.create(proyecto=cls.obra, empresa='Pladur SL', importe=Decimal('300'), fecha=date(2026, 4, 10))
        # Ingresos: dos certificaciones de 400 € sobre un presupuesto de 2.000 €
        Certificacion.objects.create(proyecto=cls.obra, importe=Decimal('400'), fecha=date(2026, 3, 31))
        Certificacion.objects.create(proyecto=cls.obra, importe=Decimal('400'), fecha=date(2026, 4, 30))
        cls.obra.presupuesto = Decimal('2000')
        cls.obra.ingreso = Decimal('9999')      # no cuenta: mandan las certificaciones
        cls.obra.save()

    def test_resumen(self):
        e = resumen(self.obra)
        self.assertEqual(e.en_subcontratas, Decimal('300'))
        self.assertEqual(e.gastado, Decimal('600'))
        self.assertEqual(e.ingreso_real, Decimal('800'))
        self.assertEqual(e.beneficio, Decimal('200'))
        self.assertEqual(e.margen, Decimal('25.0'))

    def test_meses_del_trabajo(self):
        datos = meses_de_proyecto(self.obra)
        anio = datos['anios']['2026']
        self.assertTrue(datos['con_certificaciones'])
        self.assertEqual(anio['ingresos'][2:4], [400.0, 400.0])
        self.assertEqual(anio['subcontratas'][3], 300.0)

    def test_mes_a_mes_general(self):
        meses = mes_a_mes(2026)
        self.assertEqual(meses[3]['subcontratas'], Decimal('300'))
        self.assertEqual(meses[3]['ingresos'], Decimal('400'))
        self.assertEqual(meses[3]['beneficio'], Decimal('-100'))      # 400 − (200 + 300)

    def test_reparto_del_presupuesto(self):
        reparto = reparto_presupuesto(resumen(self.obra))
        self.assertEqual(reparto['nombres'], ['Materiales', 'Trabajadores', 'Subcontratas', 'Beneficio (lo que queda)'])
        self.assertEqual(reparto['porcentajes'], [5.0, 10.0, 15.0, 70.0])
        self.assertIsNone(reparto['perdida'])

    def test_estructura_y_avance_en_la_ficha(self):
        self.client.force_login(self.oficina)
        respuesta = self.client.get(reverse('detalle_proyecto', args=[self.obra.pk]))
        estructura = respuesta.context['estructura_gastos']
        self.assertEqual([f['porcentaje'] for f in estructura['filas']], [Decimal('16.7'), Decimal('33.3'), Decimal('50.0')])
        avance = {f['nombre']: f['porcentaje'] for f in respuesta.context['avance']}
        self.assertEqual(avance['Presupuesto ejecutado (gastado)'], 30)
        self.assertEqual(avance['Certificado'], 40)
        self.assertEqual(avance['Beneficio hasta ahora'], 10)
        for texto in ('datos-grafico-trabajo', 'datos-grafico-presupuesto', 'Evolución económica mensual', 'Resumen mensual'):
            self.assertContains(respuesta, texto)

    def test_oficina_apunta_y_borra(self):
        self.client.force_login(self.oficina)
        url = reverse('detalle_proyecto', args=[self.obra.pk])
        self.client.post(url, {'apunte': 'certificacion', 'fecha': '2026-05-31', 'importe': '250', 'concepto': 'Nº 3'})
        self.client.post(url, {'apunte': 'subcontrata', 'fecha': '2026-05-10', 'empresa': 'Grúas', 'importe': '90'})
        self.assertEqual(self.obra.certificaciones.count(), 3)
        self.assertEqual(self.obra.subcontratas.count(), 2)
        nueva = Certificacion.objects.get(concepto='Nº 3')
        self.client.post(reverse('economia_eliminar', args=['certificacion', nueva.pk]))
        self.assertEqual(self.obra.certificaciones.count(), 2)

    def test_el_operario_no_puede_apuntar_ni_borrar(self):
        self.client.force_login(self.oficial)
        self.client.post(reverse('detalle_proyecto', args=[self.obra.pk]),
                         {'apunte': 'certificacion', 'fecha': '2026-05-31', 'importe': '250'})
        self.client.post(reverse('economia_eliminar', args=['certificacion', Certificacion.objects.first().pk]))
        self.assertEqual(self.obra.certificaciones.count(), 2)


class PaginaEstadisticas(PruebaBase):
    def test_oficina_la_ve_y_los_operarios_no(self):
        self.client.force_login(self.oficina)
        respuesta = self.client.get(reverse('estadisticas') + '?anio=2026')
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(len(respuesta.context['grafico']['meses']), 12)
        self.assertContains(respuesta, 'Margen de beneficio')
        self.assertEqual(self.client.get(reverse('estadisticas') + '?vista=presupuestos').status_code, 200)
        self.client.force_login(self.oficial)
        self.assertEqual(self.client.get(reverse('estadisticas')).status_code, 302)

    def test_guardar_presupuesto_e_ingreso_en_la_ficha(self):
        self.client.force_login(self.oficina)
        self.client.post(reverse('detalle_proyecto', args=[self.obra.pk]),
                         {'apunte': 'economia', 'presupuesto': '1200', 'ingreso': '1500'})
        self.obra.refresh_from_db()
        self.assertEqual((self.obra.presupuesto, self.obra.ingreso), (Decimal('1200'), Decimal('1500')))

    def test_no_se_guardan_importes_negativos(self):
        self.client.force_login(self.oficina)
        respuesta = self.client.post(reverse('detalle_proyecto', args=[self.obra.pk]), {'apunte': 'economia', 'presupuesto': '-5'})
        self.assertContains(respuesta, 'No puede ser negativo')
        self.assertIsNone(Proyecto.objects.get(pk=self.obra.pk).presupuesto)

    def test_el_operario_no_ve_la_economia(self):
        self.client.force_login(self.oficial)
        respuesta = self.client.get(reverse('detalle_proyecto', args=[self.obra.pk]))
        self.assertNotContains(respuesta, 'data-pestana="economia"')
        self.client.post(reverse('detalle_proyecto', args=[self.obra.pk]), {'apunte': 'economia', 'presupuesto': '1'})
        self.assertIsNone(Proyecto.objects.get(pk=self.obra.pk).presupuesto)
