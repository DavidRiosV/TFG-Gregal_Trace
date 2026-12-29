"""Tesorería: cuándo entra y cuándo sale el dinero. Ventas: las facturas a clientes. Compras: los pagos que apunta
Oficina y los gastos de subcontratas a los que se les pone plazo."""
from datetime import date, timedelta
from decimal import Decimal

from django.urls import reverse

from gestion.models import Certificacion, GastoSubcontrata, Pago, SaldoBanco
from gestion.tesoreria import compras, flujo_del_anio, ventas

from .base import PruebaBase, subcontrata

HOY = date(2026, 12, 29)


class FechasDeCaja(PruebaBase):
    def factura(self, importe='1000', **datos):
        datos = {'factura': 'FO26-1', 'fecha': date(2026, 11, 30), **datos}
        return Certificacion.objects.create(proyecto=self.obra, importe=Decimal(importe), **datos)

    def pago(self, importe='100', **datos):
        datos = {'tipo': Pago.PROVEEDOR, 'nombre': 'Saltoki', 'fecha': date(2026, 12, 1), 'plazo': '60', **datos}
        return Pago.objects.create(importe=Decimal(importe), **datos)

    def test_la_venta_entra_el_dia_que_la_pagan(self):
        self.factura(pagada_el=date(2026, 12, 10), vence=date(2027, 1, 15))
        venta, = ventas(HOY)
        self.assertEqual((venta.fecha_caja, venta.importe, venta.pagado, venta.atrasado),
                         (date(2026, 12, 10), Decimal('1210.00'), True, False))

    def test_sin_pagar_cuenta_en_su_vencimiento(self):
        self.factura(vence=date(2027, 1, 15))
        self.assertEqual(ventas(HOY)[0].fecha_caja, date(2027, 1, 15))

    def test_sin_vencimiento_se_calculan_30_dias(self):
        self.factura(fecha=date(2026, 12, 20))
        self.assertEqual(ventas(HOY)[0].fecha_caja, date(2027, 1, 19))

    def test_vencida_sin_pagar_se_espera_ya(self):
        self.factura(vence=date(2026, 12, 1))
        venta, = ventas(HOY)
        self.assertEqual((venta.fecha_caja, venta.atrasado), (HOY, True))

    def test_lo_que_no_tiene_factura_no_cuenta(self):
        self.factura(factura='')
        self.assertEqual(ventas(HOY), [])

    def test_plazos_de_las_compras(self):
        for plazo, vence, caja in (('0', None, HOY), ('30', None, date(2026, 12, 31)), ('60', None, date(2027, 1, 30)),
                                   ('OTR', date(2027, 2, 5), date(2027, 2, 5))):
            with self.subTest(plazo=plazo):
                Pago.objects.all().delete()
                self.pago(plazo=plazo, vence=vence)
                self.assertEqual(compras(HOY)[0].fecha_caja, caja)

    def test_las_subcontratas_cuentan_al_ponerles_plazo(self):
        gasto = GastoSubcontrata.objects.create(proyecto=self.obra, empresa=subcontrata('Pladur Sur'), importe=Decimal('500'),
                                                fecha=date(2026, 12, 10))
        self.assertEqual(compras(HOY), [])
        gasto.plazo, gasto.iva = '30', 0
        gasto.save()
        compra, = compras(HOY)
        self.assertEqual((compra.quien, compra.importe, compra.fecha_caja), ('Pladur Sur', Decimal('500.00'), date(2027, 1, 9)))

    def test_flujo_de_cada_mes(self):
        self.factura(pagada_el=date(2026, 12, 10))
        self.pago(plazo='OTR', vence=date(2026, 12, 31))
        self.pago('40', plazo='OTR', vence=date(2027, 1, 5))
        meses = flujo_del_anio(2026, HOY)['meses']
        self.assertEqual((meses[11]['ventas'], meses[11]['compras'], meses[11]['neto']),
                         (Decimal('1210.00'), Decimal('100'), Decimal('1110.00')))
        self.assertEqual(meses[10]['neto'], 0)
        self.assertEqual(flujo_del_anio(2027, HOY)['meses'][0]['compras'], Decimal('40'))

    def test_saldo_previsto(self):
        SaldoBanco.objects.create(fecha=date(2026, 11, 1), importe=Decimal('1'))
        SaldoBanco.objects.create(fecha=date(2026, 12, 15), importe=Decimal('5000'))
        self.factura(pagada_el=date(2026, 12, 10))      # ya estaba en ese saldo: no se suma otra vez
        self.factura('100', factura='FO26-2', pagada_el=date(2026, 12, 20), iva=0)
        self.pago('700', plazo='OTR', vence=date(2027, 2, 5))
        meses = flujo_del_anio(2026, HOY)['meses']
        self.assertIsNone(meses[10]['saldo'])           # antes de apuntar el saldo no se sabe
        self.assertEqual(meses[11]['saldo'], Decimal('5100'))
        siguiente = flujo_del_anio(2027, HOY)['meses']
        self.assertEqual((siguiente[0]['saldo'], siguiente[1]['saldo'], siguiente[11]['saldo']),
                         (Decimal('5100'), Decimal('4400'), Decimal('4400')))

    def test_sin_saldo_apuntado(self):
        self.assertTrue(all(m['saldo'] is None for m in flujo_del_anio(2026, HOY)['meses']))


class PaginasDeTesoreria(PruebaBase):
    def setUp(self):
        self.client.force_login(self.oficina)
        self.hoy = date.today()

    def nuevo(self, **datos):
        datos = {'tipo': 'PRO', 'nombre': 'Saltoki', 'fecha': self.hoy.isoformat(), 'importe': '121', 'plazo': '60', 'veces': '1', **datos}
        return self.client.post(reverse('pago_crear'), datos, follow=True)

    def test_nuevo_pago(self):
        self.assertContains(self.nuevo(numero='A-15'), 'Pago de 121,00 € a Saltoki guardado.')
        pago = Pago.objects.get()
        self.assertEqual((pago.numero, pago.vencimiento(), pago.creado_por), ('A-15', self.hoy + timedelta(days=60), self.oficina))

    def test_pago_inmediato_queda_pagado(self):
        self.nuevo(plazo='0')
        self.assertEqual(Pago.objects.get().pagada_el, self.hoy)

    def test_repetir_cada_mes(self):
        self.nuevo(tipo='SS', nombre='Seguridad Social', fecha='2026-01-31', plazo='OTR', vence='2026-01-31', veces='3')
        self.assertEqual(list(Pago.objects.order_by('fecha').values_list('fecha', 'vence')),
                         [(date(2026, 1, 31),) * 2, (date(2026, 2, 28),) * 2, (date(2026, 3, 31),) * 2])

    def test_datos_no_validos(self):
        self.assertContains(self.nuevo(importe='0'), 'El importe tiene que ser mayor que 0.')
        self.assertContains(self.nuevo(plazo='OTR'), 'Pon el día en que se paga.')
        self.assertContains(self.nuevo(plazo=''), 'Elige cuándo se paga.')
        self.assertContains(self.nuevo(pagada_el=(self.hoy + timedelta(days=1)).isoformat()), 'déjalo vacío')
        self.assertFalse(Pago.objects.exists())

    def test_marcar_pagado_editar_y_borrar(self):
        self.nuevo()
        pago = Pago.objects.get()
        self.client.post(reverse('compra_pagada', args=['pago', pago.pk]))
        pago.refresh_from_db()
        self.assertEqual(pago.pagada_el, self.hoy)
        self.client.post(reverse('compra_editar', args=['pago', pago.pk]),
                         {'tipo': 'PRO', 'nombre': 'Saltoki', 'fecha': self.hoy.isoformat(), 'importe': '99', 'plazo': '30'})
        pago.refresh_from_db()
        self.assertEqual((pago.importe, pago.pagada_el), (Decimal('99'), None))
        self.client.get(reverse('pago_eliminar', args=[pago.pk]))
        self.assertTrue(Pago.objects.exists())
        self.client.post(reverse('pago_eliminar', args=[pago.pk]))
        self.assertFalse(Pago.objects.exists())

    def test_poner_plazo_a_una_subcontrata(self):
        gasto = GastoSubcontrata.objects.create(proyecto=self.obra, empresa=subcontrata('Pladur Sur'), importe=Decimal('500'))
        pagina = self.client.get(reverse('tesoreria_compras'), {'estado': 'sin'})
        self.assertContains(pagina, 'Pladur Sur')
        url = reverse('compra_editar', args=['subcontrata', gasto.pk])
        self.assertContains(self.client.get(url), 'Pladur Sur')
        self.client.post(url, {'iva': '21', 'plazo': '30'})
        gasto.refresh_from_db()
        self.assertEqual((gasto.plazo, gasto.importe), ('30', Decimal('500')))
        self.assertNotContains(self.client.get(reverse('tesoreria_compras'), {'estado': 'sin'}), 'Poner plazo')
        self.assertEqual(self.client.get(reverse('compra_editar', args=['otro', gasto.pk])).status_code, 404)

    def test_listado_por_mes_y_estado(self):
        self.nuevo(nombre='Uno', plazo='0')
        self.nuevo(nombre='Dos', plazo='OTR', vence=self.hoy.isoformat())
        url = reverse('tesoreria_compras')
        def nombres(**filtro):
            return [m.quien for m in self.client.get(url, filtro).context['movimientos']]
        self.assertEqual(sorted(nombres()), ['Dos', 'Uno'])
        self.assertEqual(nombres(estado='pendiente'), ['Dos'])
        self.assertEqual(nombres(estado='pagado'), ['Uno'])
        self.assertEqual(nombres(q='uno'), ['Uno'])
        self.assertEqual(len(nombres(mes=str(self.hoy.month))), 2)
        self.assertEqual(nombres(mes=str(self.hoy.month % 12 + 1)), [])
        self.assertEqual(nombres(anio=str(self.hoy.year + 1)), [])
        self.assertEqual(self.client.get(url, {'anio': 'x', 'mes': '99'}).status_code, 200)

    def test_resumen_y_saldo(self):
        url = reverse('tesoreria')
        self.assertContains(self.client.get(url), 'Apunta el saldo')
        respuesta = self.client.post(url, {'fecha': self.hoy.isoformat(), 'importe': '-250.50'}, follow=True)
        self.assertContains(respuesta, '-250,50')
        self.assertEqual(SaldoBanco.objects.get().importe, Decimal('-250.50'))
        manana = (self.hoy + timedelta(days=1)).isoformat()
        self.assertContains(self.client.post(url, {'fecha': manana, 'importe': '1'}), 'La fecha no puede ser futura.')

    def test_ventas_enlaza_con_la_factura(self):
        dato = Certificacion.objects.create(proyecto=self.obra, importe=Decimal('100'), factura='FO26-1', pagada_el=self.hoy)
        self.assertContains(self.client.get(reverse('tesoreria_ventas')), reverse('factura_editar', args=['certificacion', dato.pk]))

    def test_el_resumen_dice_lo_pendiente_del_anio_que_viene(self):
        anio = date.today().year + 1
        Pago.objects.create(nombre='Seguros Sol', importe=Decimal('300'), plazo='OTR', vence=date(anio, 2, 1))
        self.assertContains(self.client.get(reverse('tesoreria')), f'300,00 € en {anio}')

    def test_el_tipo_no_se_repite_si_es_el_nombre(self):
        Pago.objects.create(tipo='SS', nombre='Seguridad Social', importe=Decimal('300'), plazo='0')
        self.assertEqual(compras(date.today())[0].detalle, '')

    def test_al_marcar_pagada_se_vuelve_al_mismo_mes(self):
        dato = Certificacion.objects.create(proyecto=self.obra, importe=Decimal('100'), factura='FO26-1')
        lista = reverse('tesoreria_ventas') + '?anio=2026&mes=3'
        url = reverse('factura_pagada', args=['certificacion', dato.pk])
        self.assertRedirects(self.client.post(url, {'volver': lista}), lista)
        self.assertRedirects(self.client.post(url, {'volver': 'https://otra.web/'}), reverse('facturas'))

    def test_solo_oficina(self):
        self.nuevo()
        pago = Pago.objects.get()
        self.assertContains(self.client.get(reverse('index')), f'href="{reverse("tesoreria")}"')
        self.client.force_login(self.oficial)
        self.assertNotContains(self.client.get(reverse('index')), f'href="{reverse("tesoreria")}"')
        for nombre in ('tesoreria', 'tesoreria_compras', 'tesoreria_ventas', 'pago_crear'):
            self.assertNotEqual(self.client.get(reverse(nombre)).status_code, 200)
        self.client.post(reverse('pago_eliminar', args=[pago.pk]))
        self.client.post(reverse('compra_pagada', args=['pago', pago.pk]))
        pago.refresh_from_db()
        self.assertIsNone(pago.pagada_el)
