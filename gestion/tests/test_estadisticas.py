"""Economía de los trabajos (material, mano de obra, ingreso, beneficio) y página de Estadísticas."""
from datetime import date
from decimal import Decimal

from django.urls import reverse

from gestion.economia import mes_a_mes, resumen
from gestion.models import Consumo, Ingreso, Proyecto

from .base import PruebaBase, subcontrata


class Economia(PruebaBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        # 10 m de tubería a 3,40 € = 34 € de material; 4 h de oficial a 30 € = 120 € de mano de obra
        Consumo.objects.create(proyecto=cls.obra, material=cls.tuberia, trabajador=cls.oficina,
                               cantidad=Decimal('10'), precio_unitario=Decimal('3.40'), fecha=date(2026, 3, 5))
        Consumo.objects.create(proyecto=cls.obra, material=cls.hora_oficial, trabajador=cls.oficial,
                               cantidad=Decimal('4'), precio_unitario=Decimal('30.00'), fecha=date(2026, 4, 2))

    def test_material_mano_de_obra_y_beneficio(self):
        Ingreso.objects.create(proyecto=self.obra, importe=Decimal('500'))
        self.obra.presupuesto = Decimal('450')
        self.obra.save()
        e = resumen(self.obra)
        self.assertEqual(e.material, Decimal('34.00'))
        self.assertEqual(e.mano_obra, Decimal('120.00'))
        self.assertEqual(e.horas, Decimal('4'))
        self.assertEqual(e.gastado, Decimal('154.00'))
        self.assertEqual(e.beneficio, Decimal('346.00'))
        self.assertEqual(e.beneficio_previsto, Decimal('296.00'))

    def test_subcontratada_cobra_las_horas(self):
        self.obra.subcontratada = True
        self.obra.precio_hora_subcontrata = Decimal('45')
        Ingreso.objects.create(proyecto=self.obra, importe=Decimal('9999'))    # no cuenta: manda el precio por hora
        self.obra.save()
        e = resumen(self.obra)
        self.assertEqual(e.ingreso_real, Decimal('180'))      # 4 h × 45 €/h
        self.assertEqual(e.beneficio, Decimal('26.00'))

    def test_sin_ingreso_no_hay_beneficio_real(self):
        self.obra.presupuesto = Decimal('200')
        self.obra.save()
        e = resumen(self.obra)
        self.assertIsNone(e.ingreso_real)
        self.assertIsNone(e.beneficio)
        self.assertEqual(e.beneficio_previsto, Decimal('46.00'))

    def test_mes_a_mes(self):
        Ingreso.objects.create(proyecto=self.obra, importe=Decimal('200'), fecha=date(2026, 3, 20))
        Ingreso.objects.create(proyecto=self.obra, importe=Decimal('300'), fecha=date(2026, 6, 30))
        self.obra.fecha_fin = date(2026, 6, 30)
        self.obra.save()
        meses = mes_a_mes(2026)
        self.assertEqual(meses[2]['material'], Decimal('34.00'))      # marzo
        self.assertEqual(meses[3]['mano_obra'], Decimal('120.00'))    # abril
        # Cada ingreso, en el mes de su fecha
        self.assertEqual([m['ingresos'] for m in meses[2:6]], [Decimal('200'), 0, 0, Decimal('300')])
        self.assertEqual(sum(m['gastos'] for m in meses), Decimal('154.00'))


class PaginaEstadisticas(PruebaBase):
    def test_se_llama_balance(self):
        self.client.force_login(self.oficina)
        for nombre in ('estadisticas', 'estadisticas_pedidos'):
            pagina = self.client.get(reverse(nombre))
            self.assertContains(pagina, '<h1 class="pagina__titulo">Balance</h1>')
            # Menú del PC y del móvil
            self.assertContains(pagina, '<span>Balance</span>', count=2)
            self.assertNotContains(pagina, 'Estadísticas')

    def test_oficina_la_ve_y_los_operarios_no(self):
        self.client.force_login(self.oficina)
        respuesta = self.client.get(reverse('estadisticas') + '?anio=2026')
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(len(respuesta.context['grafico']['meses']), 12)
        self.assertContains(respuesta, 'datos-grafico')
        self.assertEqual(self.client.get(reverse('estadisticas') + '?vista=presupuestos').status_code, 200)
        self.client.force_login(self.oficial)
        self.assertEqual(self.client.get(reverse('estadisticas')).status_code, 302)

    def test_guardar_la_economia_en_la_ficha(self):
        self.client.force_login(self.oficina)
        url = reverse('detalle_proyecto', args=[self.obra.pk])
        self.client.post(url, {'apunte': 'economia', 'presupuesto': '1200'})
        self.obra.refresh_from_db()
        self.assertEqual(self.obra.presupuesto, Decimal('1200'))

    def test_cobrar_por_horas_ya_no_se_ofrece_pero_se_conserva(self):
        self.client.force_login(self.oficina)
        url = reverse('detalle_proyecto', args=[self.obra.pk])
        ficha = self.client.get(url)
        self.assertNotContains(ficha, 'name="subcontratada"')
        self.assertNotContains(ficha, 'name="precio_hora_subcontrata"')
        # Un trabajo que ya lo tuviera no pierde el dato al guardar el presupuesto
        Proyecto.objects.filter(pk=self.obra.pk).update(subcontratada=True, precio_hora_subcontrata=Decimal('45'))
        self.client.post(url, {'apunte': 'economia', 'presupuesto': '1200'})
        self.obra.refresh_from_db()
        self.assertEqual(self.obra.presupuesto, Decimal('1200'))
        self.assertTrue(self.obra.subcontratada)
        self.assertEqual(self.obra.precio_hora_subcontrata, Decimal('45'))

    def test_el_operario_no_ve_la_economia(self):
        self.client.force_login(self.oficial)
        respuesta = self.client.get(reverse('detalle_proyecto', args=[self.obra.pk]))
        self.assertNotContains(respuesta, 'data-pestana="economia"')
        self.client.post(reverse('detalle_proyecto', args=[self.obra.pk]), {'apunte': 'economia', 'presupuesto': '1'})
        self.assertIsNone(Proyecto.objects.get(pk=self.obra.pk).presupuesto)


class GraficosDeUnTrabajo(Economia):
    """Los dos gráficos de la pestaña Balance: mes a mes y material por grupo."""

    def preparar(self):
        self.obra.fecha_inicio = date(2026, 3, 1)
        self.obra.fecha_fin = date(2026, 5, 20)
        Ingreso.objects.create(proyecto=self.obra, importe=Decimal('110'), fecha=date(2026, 3, 31))
        Ingreso.objects.create(proyecto=self.obra, importe=Decimal('390'), fecha=date(2026, 4, 30))
        self.obra.presupuesto = Decimal('300')
        self.obra.save()

    def test_mes_a_mes_del_trabajo(self):
        from gestion.economia import meses_de_proyecto
        self.preparar()
        datos = meses_de_proyecto(self.obra)
        self.assertEqual(datos['meses'], ['Mar 26', 'Abr 26'])   # mayo no tiene movimiento
        self.assertEqual(datos['material'], [34.0, 0.0])
        self.assertEqual(datos['personal'], [0.0, 120.0])
        self.assertEqual(datos['ingresos'], [110.0, 390.0])   # cada uno en su fecha
        self.assertEqual(datos['beneficio'], [76.0, 270.0])
        self.assertEqual(datos['acumulado'], [34.0, 154.0])
        self.assertEqual(datos['presupuesto'], 300.0)

    def test_material_por_grupo(self):
        from gestion.economia import material_por_clase
        self.tuberia.clase = 'ACC'
        self.tuberia.save()
        Consumo.objects.create(proyecto=self.obra, material=self.tuberia, trabajador=self.oficina,
                               cantidad=Decimal('1'), precio_unitario=Decimal('6.00'), fecha=date(2026, 3, 6))
        grupos = {g['clave']: g for g in material_por_clase(self.obra)['grupos']}
        self.assertEqual(grupos['ACC']['importe'], Decimal('40.00'))     # las horas no cuentan
        self.assertEqual(grupos['ACC']['porcentaje'], Decimal('100.0'))
        self.assertEqual(grupos['PRI']['importe'], 0)

    def test_la_ficha_muestra_los_graficos(self):
        self.preparar()
        self.client.force_login(self.oficina)
        respuesta = self.client.get(reverse('detalle_proyecto', args=[self.obra.pk]))
        self.assertContains(respuesta, 'id="datos-grafico-trabajo"')
        self.assertContains(respuesta, 'id="datos-grafico-material"')
        self.assertContains(respuesta, '51 %')        # 154 € de 300 € de presupuesto
        self.assertContains(respuesta, 'quedan 146 €')

    def test_el_operario_no_ve_la_economia(self):
        self.client.force_login(self.oficial)
        self.assertNotContains(self.client.get(reverse('detalle_proyecto', args=[self.obra.pk])), 'datos-grafico-trabajo')


class CertificacionesYSubcontratas(PruebaBase):
    """Ingresos por certificaciones, gastos de subcontrata, reparto del presupuesto y márgenes."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        from gestion.models import Certificacion, GastoSubcontrata
        # Gastos: 100 € de material (marzo) + 200 € de horas (abril) + 300 € de subcontrata (abril) = 600 €
        Consumo.objects.create(proyecto=cls.obra, material=cls.tuberia, trabajador=cls.oficina,
                               cantidad=Decimal('10'), precio_unitario=Decimal('10'), fecha=date(2026, 3, 5))
        Consumo.objects.create(proyecto=cls.obra, material=cls.hora_oficial, trabajador=cls.oficial,
                               cantidad=Decimal('5'), precio_unitario=Decimal('40'), fecha=date(2026, 4, 2))
        GastoSubcontrata.objects.create(proyecto=cls.obra, empresa=subcontrata('Pladur SL'), importe=Decimal('300'), fecha=date(2026, 4, 10))
        # Ingresos: dos certificaciones de 400 € (marzo y abril) sobre un presupuesto de 2.000 € -> 40 % hecho
        Certificacion.objects.create(proyecto=cls.obra, importe=Decimal('400'), fecha=date(2026, 3, 31))
        Certificacion.objects.create(proyecto=cls.obra, importe=Decimal('400'), fecha=date(2026, 4, 30))
        cls.obra.presupuesto = Decimal('2000')
        cls.obra.fecha_inicio = date(2026, 3, 1)
        cls.obra.save()

    def test_resumen_con_certificaciones_y_subcontratas(self):
        e = resumen(self.obra)
        self.assertEqual(e.en_subcontratas, Decimal('300'))
        self.assertEqual(e.gastado, Decimal('600'))
        self.assertEqual(e.ingreso_real, Decimal('800'))       # lo certificado
        self.assertEqual(e.beneficio, Decimal('200'))
        self.assertEqual(e.margen, Decimal('25.0'))           # 200 / 800
        # 40 % certificado -> coste final ≈ 600 / 0,4 = 1.500 € -> margen estimado (2.000 − 1.500) / 2.000
        self.assertEqual(e.avance_pct, 40)
        self.assertEqual(e.coste_estimado, Decimal('1500'))
        self.assertEqual(e.margen_estimado, Decimal('25.0'))

    def test_evaluacion_mensual(self):
        from gestion.economia import meses_de_proyecto
        datos = meses_de_proyecto(self.obra)
        self.assertEqual(datos['meses'], ['Mar 26', 'Abr 26'])
        self.assertEqual(datos['ingresos'], [400.0, 400.0])
        self.assertEqual(datos['subcontratas'], [0.0, 300.0])
        self.assertEqual(datos['beneficio'], [300.0, -100.0])
        self.assertTrue(datos['con_certificaciones'])

    def test_reparto_del_presupuesto(self):
        from gestion.economia import reparto_presupuesto
        reparto = reparto_presupuesto(resumen(self.obra))
        self.assertEqual(reparto['nombres'], ['Materiales', 'Trabajadores', 'Subcontratas', 'Beneficio (lo que queda)'])
        self.assertEqual(reparto['porcentajes'], [5.0, 10.0, 15.0, 70.0])
        self.assertIsNone(reparto['perdida'])

    def test_mes_a_mes_general_cuenta_subcontratas_y_certificaciones(self):
        meses = mes_a_mes(2026)
        self.assertEqual(meses[3]['subcontratas'], Decimal('300'))
        self.assertEqual(meses[3]['ingresos'], Decimal('400'))
        self.assertEqual(meses[3]['beneficio'], Decimal('-100'))

    def test_oficina_apunta_y_borra(self):
        from gestion.models import Certificacion
        self.client.force_login(self.oficina)
        url = reverse('detalle_proyecto', args=[self.obra.pk])
        self.client.post(url, {'apunte': 'certificacion', 'fecha': '2026-05-31', 'importe': '250', 'concepto': 'Nº 3'})
        self.client.post(reverse('subcontratas'), {'trabajo': self.obra.nombre, 'forma': 'FAC', 'fecha': '2026-05-10',
                                                    'empresa': 'Grúas', 'importe': '90'})
        self.assertEqual(self.obra.certificaciones.count(), 3)
        self.assertEqual(self.obra.subcontratas.count(), 2)
        nueva = Certificacion.objects.get(concepto='Nº 3')
        self.client.post(reverse('economia_eliminar', args=['certificacion', nueva.pk]))
        self.assertEqual(self.obra.certificaciones.count(), 2)
        respuesta = self.client.get(url)
        self.assertContains(respuesta, 'datos-grafico-presupuesto')
        self.assertContains(respuesta, 'Margen estimado')

    def test_el_operario_no_puede_apuntar_ni_borrar(self):
        from gestion.models import Certificacion
        self.client.force_login(self.oficial)
        self.client.post(reverse('detalle_proyecto', args=[self.obra.pk]),
                         {'apunte': 'certificacion', 'fecha': '2026-05-31', 'importe': '250'})
        self.assertEqual(self.obra.certificaciones.count(), 2)
        self.client.post(reverse('economia_eliminar', args=['certificacion', Certificacion.objects.first().pk]))
        self.assertEqual(self.obra.certificaciones.count(), 2)

    def test_estadisticas_muestra_el_margen(self):
        self.client.force_login(self.oficina)
        respuesta = self.client.get(reverse('estadisticas') + '?anio=2026')
        self.assertContains(respuesta, 'Margen de beneficio')
        self.assertContains(respuesta, '25,0 %')


class IngresoPrevisto(PruebaBase):
    def test_en_curso_sin_cobrar_ensena_lo_previsto(self):
        from gestion.economia import meses_de_proyecto
        Consumo.objects.create(proyecto=self.obra, material=self.tuberia, trabajador=self.oficina,
                               cantidad=Decimal('10'), precio_unitario=Decimal('10'), fecha=date(2026, 3, 5))
        self.obra.presupuesto = Decimal('150')
        self.obra.fecha_inicio = date(2026, 3, 1)
        self.obra.save()
        datos = meses_de_proyecto(self.obra)
        self.assertTrue(datos['previsto'])
        self.assertEqual(datos['ingresos'], [150.0])
        self.assertEqual(datos['beneficio'], [50.0])


class HorasDeSubcontrata(PruebaBase):
    """Las horas del puesto «Subcontrata» son gasto de subcontrata, no de trabajadores (FV Moncada 17)."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        from gestion.models import Consumo, GastoSubcontrata, Material
        hora_sub, _ = Material.objects.get_or_create(
            nombre='Hora Subcontrata', defaults={'categoria': cls.hora_peon.categoria, 'unidad': 'H', 'precio': Decimal('50')})
        # 32 h de subcontrata (1.600 €) + 2 h de peón (50 €) + 1.000 € de otra empresa
        for material, cantidad, precio in ((hora_sub, '32', '50'), (cls.hora_peon, '2', '25')):
            Consumo.objects.create(proyecto=cls.obra, material=material, trabajador=cls.oficina, fecha=date(2026, 4, 10),
                                   cantidad=Decimal(cantidad), precio_unitario=Decimal(precio))
        GastoSubcontrata.objects.create(proyecto=cls.obra, empresa=subcontrata('Energy'), importe=Decimal('1000'), fecha=date(2026, 4, 11))

    def test_resumen(self):
        from gestion.economia import resumen
        e = resumen(self.obra)
        self.assertEqual((e.mano_obra, e.en_subcontratas, e.gastado), (Decimal('50'), Decimal('2600'), Decimal('2650')))
        self.assertEqual((e.horas, e.horas_trabajadores), (Decimal('34'), Decimal('2')))

    def test_mes_a_mes_y_graficos(self):
        from gestion.economia import anios_de_proyecto, mes_a_mes, meses_de_proyecto
        abril = mes_a_mes(2026)[3]
        self.assertEqual((abril['mano_obra'], abril['subcontratas'], abril['gastos']),
                         (Decimal('50'), Decimal('2600'), Decimal('2650')))
        meses = meses_de_proyecto(self.obra)
        self.assertEqual((meses['personal'], meses['subcontratas']), ([50.0], [2600.0]))
        anio = anios_de_proyecto(self.obra)['anios']['2026']
        self.assertEqual((anio['personal'][3], anio['subcontratas'][3], anio['horas'][3]), (50.0, 2600.0, 34.0))

    def test_pantallas(self):
        self.client.force_login(self.oficina)
        self.assertContains(self.client.get(reverse('detalle_proyecto', args=[self.obra.pk])), 'Horas de subcontrata · 1.600,00')
        self.assertContains(self.client.get(reverse('estadisticas') + '?anio=2026'), '2.600,00 €')


class GraficoDiaADia(CertificacionesYSubcontratas):
    """El gráfico de la ficha: un mes cada vez, con los importes de cada día."""

    def test_dias_de_cada_mes(self):
        from gestion.economia import dias_de_proyecto
        datos = dias_de_proyecto(self.obra)
        self.assertEqual(datos['tipo_ingreso'], 'certificaciones')
        marzo, abril = datos['meses']
        self.assertEqual((marzo['nombre'], len(marzo['dias']), abril['nombre'], len(abril['dias'])),
                         ('Marzo 2026', 31, 'Abril 2026', 30))
        self.assertEqual(marzo['material'][4], 100.0)        # día 5
        self.assertEqual(marzo['ingresos'][30], 400.0)       # día 31: la certificación
        self.assertEqual(abril['personal'][1], 200.0)        # día 2
        self.assertEqual(abril['subcontratas'][9], 300.0)    # día 10
        self.assertEqual(sum(abril['ingresos']), 400.0)


class GraficoPorAnios(CertificacionesYSubcontratas):
    """Página «Año» de la ficha: los 12 meses de cada año, con las mismas reglas de ingresos."""

    def test_meses_del_anio(self):
        from gestion.economia import anios_de_proyecto
        datos = anios_de_proyecto(self.obra)
        self.assertTrue(datos['con_certificaciones'])
        anio = datos['anios']['2026']
        self.assertEqual(len(anio['material']), 12)
        self.assertEqual(anio['material'][2], 100.0)       # marzo
        self.assertEqual(anio['ingresos'][2], 400.0)       # la certificación de marzo
        self.assertEqual(anio['personal'][3], 200.0)       # abril
        self.assertEqual(anio['subcontratas'][3], 300.0)
        self.assertEqual(anio['horas'][3], 5.0)

    def test_la_ficha_lleva_los_datos(self):
        self.client.force_login(self.oficina)
        respuesta = self.client.get(reverse('detalle_proyecto', args=[self.obra.pk]))
        self.assertContains(respuesta, 'id="datos-grafico-trabajo"')
        self.assertNotContains(respuesta, 'data-pagina-grafico="meses"')


class MasGraficasDelTrabajo(CertificacionesYSubcontratas):
    """Horas por día (resumen mensual), estructura de gastos y avance de la obra."""

    def test_horas_de_cada_dia(self):
        from gestion.economia import dias_de_proyecto
        abril = dias_de_proyecto(self.obra)['meses'][1]
        self.assertEqual(abril['horas'][1], 5.0)      # 5 h el día 2
        self.assertEqual(sum(abril['horas']), 5.0)

    def test_estructura_y_avance_en_la_ficha(self):
        self.client.force_login(self.oficina)
        respuesta = self.client.get(reverse('detalle_proyecto', args=[self.obra.pk]))
        estructura = respuesta.context['estructura_gastos']
        self.assertEqual([f['nombre'] for f in estructura['filas']], ['Materiales', 'Trabajadores', 'Subcontratas'])
        self.assertEqual([f['porcentaje'] for f in estructura['filas']], [Decimal('16.7'), Decimal('33.3'), Decimal('50.0')])
        avance = {f['nombre']: f['porcentaje'] for f in respuesta.context['avance']}
        self.assertEqual(avance['Presupuesto ejecutado (gastado)'], 30)     # 600 de 2.000 €
        self.assertEqual(avance['Certificado'], 40)                         # 800 de 2.000 €
        self.assertEqual(avance['Pendiente de certificar'], 60)
        self.assertEqual(avance['Beneficio hasta ahora'], 10)               # 200 de 2.000 €
        self.assertContains(respuesta, 'Evolución económica mensual')
        self.assertContains(respuesta, 'Resumen mensual')


class NombresDeLosCobros(PruebaBase):
    """Certificaciones en obras, anticipos en intervenciones y cuotas en mantenimientos: lo mismo con otro nombre."""
    NOMBRES = {'OBR': ('Certificaciones', 'Certificación'), 'INT': ('Anticipos', 'Anticipo'), 'MAN': ('Cuotas', 'Cuota')}

    def ficha(self, **datos):
        self.client.force_login(self.oficina)
        proyecto = Proyecto.objects.create(nombre='Prueba de nombres', presupuesto=Decimal('1000'), **datos)
        return proyecto, reverse('detalle_proyecto', args=[proyecto.pk])

    def comprobar(self, tipo, url):
        texto = self.client.get(url).content.decode()
        for otro, (plural, singular) in self.NOMBRES.items():
            with self.subTest(tipo=tipo, nombre=plural):
                titulo = f'<h3 class="economia__titulo">{plural}</h3>'
                (self.assertIn if otro == tipo else self.assertNotIn)(titulo, texto)
                boton = f'<summary>Añadir {singular.lower()}</summary>'
                (self.assertIn if otro == tipo else self.assertNotIn)(boton, texto)

    def test_cada_tipo_con_su_nombre_y_el_mismo_calculo(self):
        for tipo, (_, singular) in self.NOMBRES.items():
            proyecto, url = self.ficha(tipo=tipo)
            self.comprobar(tipo, url)
            respuesta = self.client.post(url, {'apunte': 'certificacion', 'fecha': '2026-05-31', 'importe': '300'}, follow=True)
            self.assertContains(respuesta, f'{singular} de 300,00 €')
            self.comprobar(tipo, url)
            e = resumen(proyecto)
            self.assertEqual((e.ingreso_real, e.avance_pct), (Decimal('300'), 30))

    def test_solo_las_obras_hablan_de_certificar(self):
        for tipo in ('INT', 'MAN'):
            proyecto, url = self.ficha(tipo=tipo)
            self.client.post(url, {'apunte': 'certificacion', 'fecha': '2026-05-31', 'importe': '300'})
            for pagina in (url, reverse('estadisticas') + '?anio=2026&vista=presupuestos'):
                visible = self.client.get(pagina).content.decode().replace('value="certificacion"', '')
                visible = visible.replace('economia/certificacion/', '').replace('facturas/certificacion/', '').replace('con_certificaciones', '').replace('"certificaciones"', '')
                self.assertNotIn('ertifica', visible)

    def test_la_urgencia_usa_los_nombres_de_su_destino(self):
        _, url = self.ficha(tipo='URG', tipo_destino='MAN')
        self.comprobar('MAN', url)


class CosteTotalDeLaFicha(PruebaBase):
    """El «Coste total» de arriba es lo mismo que «Gastos» en Balance: también las subcontratas."""
    def coste(self, trabajo):
        self.client.force_login(self.oficina)
        texto = self.client.get(reverse('detalle_proyecto', args=[trabajo.pk])).content.decode()
        return texto.split('Coste total</span>')[1].split('</span>')[0].split('>')[1].strip()

    def test_cuenta_las_subcontratas_que_no_van_por_horas(self):
        from gestion.models import GastoSubcontrata
        self.assertEqual(self.coste(self.obra), '0,00 €')
        GastoSubcontrata.objects.create(proyecto=self.obra, empresa=subcontrata('Pladur'), importe=Decimal('1600'))
        self.assertEqual(self.coste(self.obra), '1.600,00 €')
        # Y se suma al material y las horas apuntadas
        Consumo.objects.create(proyecto=self.obra, material=self.tuberia, trabajador=self.oficina,
                               cantidad=Decimal('10'), precio_unitario=Decimal('3.40'))
        self.assertEqual(self.coste(self.obra), '1.634,00 €')

    def test_el_operario_no_ve_el_coste(self):
        self.client.force_login(self.oficial)
        self.assertNotContains(self.client.get(reverse('detalle_proyecto', args=[self.obra.pk])), 'Coste total')


class SeLlamaBalance(PruebaBase):
    def test_en_la_ficha_y_en_estadisticas(self):
        self.client.force_login(self.oficina)
        for url in (reverse('detalle_proyecto', args=[self.obra.pk]), reverse('estadisticas')):
            respuesta = self.client.get(url)
            self.assertContains(respuesta, 'Balance')
            self.assertNotContains(respuesta, 'Economía')
