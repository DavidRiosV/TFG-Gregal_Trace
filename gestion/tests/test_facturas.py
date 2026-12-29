"""Facturas a clientes: los datos de factura van en la certificación (anticipo, cuota) o el ingreso del trabajo.
Emitida: tiene número y aún no se ha cobrado. Pagada: tiene la fecha en que la pagaron."""
from datetime import date, timedelta
from decimal import Decimal

from django.urls import reverse

from gestion.economia import resumen
from gestion.models import Certificacion, Ingreso, Proyecto

from .base import PruebaBase


class Facturas(PruebaBase):
    def setUp(self):
        self.url = reverse('facturas')
        self.client.force_login(self.oficina)

    def factura(self, numero='FO26-1', proyecto=None, clase=Certificacion, **datos):
        datos = {'fecha': date(2026, 11, 30), 'importe': Decimal('1000'), 'concepto': 'Noviembre', **datos}
        return clase.objects.create(proyecto=proyecto or self.obra, factura=numero, **datos)

    def nueva(self, **datos):
        datos = {'trabajo': self.obra.nombre, 'factura': 'FO26-1', 'fecha': '2026-11-30', 'importe': '1000', 'iva': '21',
                 **datos}
        return self.client.post(reverse('factura_crear'), datos, follow=True)

    # ---------- Nueva factura ----------

    def test_nueva_factura_cuenta_una_vez_en_el_balance(self):
        self.assertContains(self.nueva(), 'Factura FO26-1 guardada')
        dato = Certificacion.objects.get()
        self.assertEqual((dato.proyecto, dato.factura, dato.creada_por), (self.obra, 'FO26-1', self.oficina))
        self.assertEqual((dato.estado_factura(), dato.total_con_iva()), ('emitida', Decimal('1210.00')))
        self.assertEqual(resumen(self.obra).ingreso_real, Decimal('1000'))

    def test_si_el_trabajo_lleva_ingresos_se_apunta_como_ingreso(self):
        # Una certificación haría que los ingresos dejaran de contar
        Ingreso.objects.create(proyecto=self.obra, importe=Decimal('250'))
        self.nueva()
        self.assertEqual((Certificacion.objects.count(), Ingreso.objects.get(factura='FO26-1').creado_por), (0, self.oficina))
        self.assertEqual(resumen(self.obra).ingreso_real, Decimal('1250'))

    def test_datos_no_validos(self):
        self.assertContains(self.nueva(factura=''), 'Pon el número de la factura.')
        self.assertContains(self.nueva(importe='0'), 'El importe tiene que ser mayor que 0.')
        self.assertContains(self.nueva(trabajo='No existe'), 'No hay ningún trabajo con ese nombre')
        self.assertContains(self.nueva(vence='2026-11-01'), 'No puede vencer antes de la fecha de la factura.')
        manana = (date.today() + timedelta(days=1)).isoformat()
        self.assertContains(self.nueva(pagada_el=manana), 'Si todavía no la han pagado, déjalo vacío.')
        self.assertFalse(Certificacion.objects.exists())

    def test_el_numero_no_se_repite(self):
        self.factura('FO26-1', clase=Ingreso, proyecto=self.terminada)
        self.assertContains(self.nueva(factura=' fo26-1 '), 'Ya hay una factura con ese número, en «OBR26002 · Terminada».')
        self.assertFalse(Certificacion.objects.exists())

    def test_en_ingenieria_no_hay_facturas(self):
        trabajo = Proyecto.objects.create(nombre='ING26001 · Estudio', tipo='ING')
        self.assertContains(self.nueva(trabajo=trabajo.nombre), 'No hay ningún trabajo con ese nombre')

    # ---------- Listado ----------

    def test_listado_filtros_y_totales(self):
        self.factura('FO26-1')
        self.factura('FM26-7', clase=Ingreso, proyecto=self.terminada, importe=Decimal('500'), iva=10, fecha=date(2026, 12, 1),
                     pagada_el=date(2026, 12, 5))
        Certificacion.objects.create(proyecto=self.obra, importe=Decimal('77'), concepto='Diciembre')
        pagina = self.client.get(self.url)
        self.assertEqual([f.factura for f in pagina.context['facturas']], ['FM26-7', 'FO26-1'])
        self.assertEqual([(b['texto'], b['n']) for b in pagina.context['botones']],
                         [('Todas', 2), ('Emitidas', 1), ('Pagadas', 1), ('Sin facturar', 1)])
        self.assertEqual((pagina.context['por_cobrar'], pagina.context['cobrado']), (Decimal('1210.00'), Decimal('550.00')))
        self.assertContains(pagina, 'factura-estado--emitida')
        self.assertContains(pagina, 'factura-estado--pagada')
        for estado, numeros in (('emitida', ['FO26-1']), ('pagada', ['FM26-7']), ('sin', [''])):
            facturas = self.client.get(self.url, {'estado': estado}).context['facturas']
            self.assertEqual([f.factura for f in facturas], numeros)

    def test_sin_facturar_no_cuenta_ingresos_que_no_suman(self):
        # Con certificaciones, los ingresos no cuentan en el balance: facturarlos sería cobrar dos veces lo mismo
        self.factura()
        Ingreso.objects.create(proyecto=self.obra, importe=Decimal('250'))
        otro = Ingreso.objects.create(proyecto=self.terminada, importe=Decimal('90'))
        self.assertEqual(self.client.get(self.url, {'estado': 'sin'}).context['facturas'], [otro])

    def test_buscar_por_numero_trabajo_o_cliente(self):
        self.factura('FO26-1')
        self.factura('FO26-2', proyecto=self.terminada)
        for texto, numeros in (('fo26-2', ['FO26-2']), ('pons', ['FO26-1']), ('terminada', ['FO26-2']), ('mallorca', [])):
            facturas = self.client.get(self.url, {'q': texto}).context['facturas']
            self.assertEqual([f.factura for f in facturas], numeros)

    def test_vencida(self):
        ayer = date.today() - timedelta(days=1)
        self.assertTrue(self.factura(vence=ayer).vencida())
        self.assertFalse(self.factura('FO26-2', vence=date.today()).vencida())
        self.assertFalse(self.factura('FO26-3', vence=ayer, pagada_el=ayer).vencida())
        self.assertContains(self.client.get(self.url), 'Vencida')

    # ---------- Pagar, cambiar y quitar ----------

    def test_marcar_como_pagada(self):
        dato = self.factura()
        url = reverse('factura_pagada', args=['certificacion', dato.pk])
        self.client.get(url)
        dato.refresh_from_db()
        self.assertIsNone(dato.pagada_el)
        self.assertContains(self.client.post(url, follow=True), 'Factura FO26-1 marcada como pagada hoy.')
        dato.refresh_from_db()
        self.assertEqual((dato.pagada_el, dato.estado_factura()), (date.today(), 'pagada'))

    def test_marcar_como_pagada_lo_que_no_tiene_factura(self):
        dato = Certificacion.objects.create(proyecto=self.obra, importe=Decimal('77'))
        self.client.post(reverse('factura_pagada', args=['certificacion', dato.pk]))
        dato.refresh_from_db()
        self.assertIsNone(dato.pagada_el)

    def test_facturar_una_certificacion_que_ya_estaba(self):
        dato = Certificacion.objects.create(proyecto=self.obra, importe=Decimal('77'), concepto='Diciembre', fecha=date(2026, 12, 1))
        url = reverse('factura_editar', args=['certificacion', dato.pk]) + '?ficha=1'
        self.assertContains(self.client.get(url), 'value="77.00"')
        respuesta = self.client.post(url, {'factura': 'FO26-9', 'fecha': '2026-12-01', 'importe': '77', 'iva': '0', 'concepto': 'Diciembre'})
        self.assertRedirects(respuesta, reverse('detalle_proyecto', args=[self.obra.pk]) + '#economia')
        dato.refresh_from_db()
        self.assertEqual((dato.factura, dato.total_con_iva()), ('FO26-9', Decimal('77.00')))
        # Al guardarla otra vez, su propio número no cuenta como repetido
        self.assertEqual(self.client.post(url, {'factura': 'FO26-9', 'fecha': '2026-12-01', 'importe': '80', 'iva': '0'}).status_code, 302)
        self.assertEqual(Certificacion.objects.get().importe, Decimal('80'))

    def test_quitar_la_factura_deja_el_importe_en_el_balance(self):
        dato = self.factura(vence=date(2026, 12, 30), pagada_el=date(2026, 12, 5))
        self.client.post(reverse('factura_quitar', args=['certificacion', dato.pk]))
        dato.refresh_from_db()
        self.assertEqual((dato.factura, dato.vence, dato.pagada_el), ('', None, None))
        self.assertEqual(resumen(self.obra).ingreso_real, Decimal('1000'))

    def test_modelo_desconocido(self):
        self.assertEqual(self.client.get(reverse('factura_editar', args=['otro', 1])).status_code, 404)

    # ---------- Ficha, menú y permisos ----------

    def test_en_la_ficha(self):
        self.factura()
        self.factura('FO26-2', pagada_el=date(2026, 12, 5))
        suelta = Certificacion.objects.create(proyecto=self.obra, importe=Decimal('77'))
        ficha = self.client.get(reverse('detalle_proyecto', args=[self.obra.pk]))
        self.assertContains(ficha, 'factura-estado--emitida')
        self.assertContains(ficha, 'factura-estado--pagada')
        self.assertContains(ficha, reverse('factura_editar', args=['certificacion', suelta.pk]) + '?ficha=1')

    def test_en_el_menu_solo_de_oficina(self):
        self.assertContains(self.client.get(reverse('index')), f'href="{self.url}"')
        dato = self.factura()
        self.client.force_login(self.oficial)
        self.assertNotContains(self.client.get(reverse('index')), f'href="{self.url}"')
        for url in (self.url, reverse('factura_crear'), reverse('factura_editar', args=['certificacion', dato.pk])):
            self.assertNotEqual(self.client.get(url).status_code, 200)
        for nombre in ('factura_pagada', 'factura_quitar'):
            self.client.post(reverse(nombre, args=['certificacion', dato.pk]))
        dato.refresh_from_db()
        self.assertEqual((dato.factura, dato.pagada_el), ('FO26-1', None))
