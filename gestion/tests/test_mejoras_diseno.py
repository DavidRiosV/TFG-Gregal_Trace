"""Mejoras de diseño: guardar sin recargar, deshacer lo borrado, lo que pide atención en el Inicio y gráfica de Tesorería."""
import re
from datetime import date, timedelta
from decimal import Decimal

from django.contrib.messages import get_messages
from django.urls import reverse

from gestion.models import Certificacion, Cita, Consumo, Material, Nota, Pago, Proyecto, TarifaHora, Tipo
from gestion.views.tesoreria import grafica_caja

from .base import PruebaBase

HOY = date.today()


class GuardarSinRecargar(PruebaBase):
    def setUp(self):
        self.client.force_login(self.oficina)

    def test_unidades(self):
        url = reverse('almacen_cambiar', args=[self.tuberia.pk])
        respuesta = self.client.post(url, {'stock': '3,5'}, headers={'X-Requested-With': 'fetch'})
        self.assertEqual(respuesta.json(), {'ok': True, 'mensaje': '«Tubería PPR 25 mm»: 3.5 m en almacén.', 'valor': '3.50',
                                            'hay': True, 'texto': '3,50 m'})
        self.assertEqual(self.client.post(url, {'stock': '0'}, headers={'X-Requested-With': 'fetch'}).json()['texto'], 'No hay')
        # Con error no cambia nada, y el aviso no se queda guardado para la página siguiente
        self.assertFalse(self.client.post(url, {'stock': '-1'}, headers={'X-Requested-With': 'fetch'}).json()['ok'])
        self.assertNotContains(self.client.get(reverse('almacen')), 'class="aviso aviso--')

    def test_precio(self):
        url = reverse('material_precio', args=[self.tuberia.pk])
        datos = self.client.post(url, {'precio': '4.2'}, headers={'X-Requested-With': 'fetch'}).json()
        self.assertEqual((datos['ok'], datos['valor']), (True, '4.20'))
        self.assertFalse(self.client.post(url, {'precio': '0.001'}, headers={'X-Requested-With': 'fetch'}).json()['ok'])
        self.tuberia.refresh_from_db()
        self.assertEqual(self.tuberia.precio, Decimal('4.20'))

    def test_sin_javascript_vuelve_a_la_lista(self):
        volver = reverse('almacen') + '?q=tub'
        self.assertRedirects(self.client.post(reverse('almacen_cambiar', args=[self.tuberia.pk]), {'stock': '2', 'volver': volver}), volver)
        self.assertRedirects(self.client.post(reverse('almacen_cambiar', args=[self.tuberia.pk]), {'stock': '2', 'volver': 'https://otra.com'}), reverse('almacen'))


class Deshacer(PruebaBase):
    def setUp(self):
        self.client.force_login(self.oficina)

    def borrar(self, ruta, *args):
        """Borra y devuelve la clave del botón «Deshacer» del aviso."""
        respuesta = self.client.post(reverse(ruta, args=args), follow=True)
        clave = re.search(r'name="clave" value="(\w+)"', respuesta.content.decode())
        self.assertIsNotNone(clave)
        return clave[1]

    def deshacer(self, clave, volver='/'):
        return self.client.post(reverse('deshacer'), {'clave': clave, 'volver': volver})

    def avisos(self, respuesta):
        return [str(m) for m in get_messages(respuesta.wsgi_request)]

    def test_apunte_de_material_del_almacen(self):
        Material.objects.filter(pk=self.tuberia.pk).update(stock=6)
        apunte = Consumo.objects.create(proyecto=self.obra, material=self.tuberia, trabajador=self.oficina, cantidad=4,
                                        precio_unitario=Decimal('3.40'), del_almacen=True, fecha=HOY - timedelta(days=9))
        clave = self.borrar('consumo_eliminar', apunte.pk)
        self.tuberia.refresh_from_db()
        self.assertEqual(self.tuberia.stock, 10)
        volver = reverse('detalle_proyecto', args=[self.obra.pk]) + '#apuntes'
        self.assertRedirects(self.deshacer(clave, volver), volver, fetch_redirect_response=False)
        vuelto = Consumo.objects.get(pk=apunte.pk)
        self.assertEqual((vuelto.cantidad, vuelto.fecha, vuelto.trabajador), (4, HOY - timedelta(days=9), self.oficina))
        self.tuberia.refresh_from_db()
        self.assertEqual(self.tuberia.stock, 6)
        # Una sola vez: si se vuelve a pulsar no se duplica ni se saca más del almacén
        self.assertIn('Ya no se puede deshacer', self.avisos(self.deshacer(clave))[-1])
        self.tuberia.refresh_from_db()
        self.assertEqual((self.tuberia.stock, Consumo.objects.count()), (6, 1))

    def test_si_ya_no_estan_las_unidades_no_se_deshace(self):
        apunte = Consumo.objects.create(proyecto=self.obra, material=self.tuberia, trabajador=self.oficina, cantidad=4,
                                        precio_unitario=1, del_almacen=True)
        clave = self.borrar('consumo_eliminar', apunte.pk)
        Material.objects.filter(pk=self.tuberia.pk).update(stock=1)
        self.assertIn('ya no están en el almacén', self.avisos(self.deshacer(clave))[-1])
        self.assertFalse(Consumo.objects.exists())

    def test_cita_nota_y_pago(self):
        cita = Cita.objects.create(proyecto=self.obra, fecha=HOY, motivo='Visita')
        nota = Nota.objects.create(proyecto=self.obra, autor=self.oficina, texto='Falta el cuadro')
        fecha = nota.fecha
        pago = Pago.objects.create(tipo=Pago._meta.get_field('tipo').choices[0][0], nombre='Gestoría', importe=90, fecha=HOY)
        for ruta, objeto in (('cita_eliminar', cita), ('nota_eliminar', nota), ('pago_eliminar', pago)):
            pk, modelo = objeto.pk, type(objeto)
            clave = self.borrar(ruta, pk)
            self.assertFalse(modelo.objects.filter(pk=pk).exists())
            self.deshacer(clave)
            self.assertTrue(modelo.objects.filter(pk=pk).exists())
        self.assertLess(abs(Nota.objects.get(pk=nota.pk).fecha - fecha), timedelta(milliseconds=1))

    def test_tipo_vuelve_con_sus_materiales(self):
        tipo = Tipo.objects.create(nombre='Codos', categoria=self.tuberia.categoria)
        Material.objects.filter(pk=self.tuberia.pk).update(tipo=tipo)
        clave = self.borrar('tipo_eliminar', tipo.pk)
        self.tuberia.refresh_from_db()
        self.assertIsNone(self.tuberia.tipo)
        self.deshacer(clave)
        self.tuberia.refresh_from_db()
        self.assertEqual(self.tuberia.tipo, tipo)

    def test_puesto_vuelve_con_sus_precios(self):
        TarifaHora.objects.create(puesto=self.hora_peon, campo=self.electricidad, precio=30)
        clave = self.borrar('puesto_eliminar', self.hora_peon.pk)
        self.assertFalse(TarifaHora.objects.filter(puesto_id=self.hora_peon.pk).exists())
        self.deshacer(clave)
        self.assertEqual(TarifaHora.objects.get(puesto=self.hora_peon.pk).precio, 30)

    def test_solo_lo_deshace_quien_lo_borro(self):
        nota = Nota.objects.create(proyecto=self.obra, autor=self.oficina, texto='Mía')
        clave = self.borrar('nota_eliminar', nota.pk)
        self.client.force_login(self.oficial)
        self.deshacer(clave)
        self.assertFalse(Nota.objects.exists())

    def test_no_sale_a_otra_web(self):
        self.assertRedirects(self.deshacer('x', 'https://otra.com/'), reverse('index'))

    def test_lo_que_no_se_puede_deshacer_pregunta_antes(self):
        html = self.client.get(reverse('detalle_proyecto', args=[self.obra.pk])).content.decode()
        self.assertIn('data-confirmar="Se borrará «OBR26001 · Prueba» con todos sus apuntes', html)
        self.assertNotIn('confirm(', html)


class PideAtencion(PruebaBase):
    def setUp(self):
        self.client.force_login(self.oficina)

    def test_sin_nada_no_sale(self):
        self.assertNotContains(self.client.get(reverse('index')), 'Pide atención hoy')

    def test_facturas_pagos_y_trabajos(self):
        def certificacion(factura, vence, pagada=None):
            Certificacion.objects.create(proyecto=self.obra, importe=100, fecha=HOY - timedelta(days=60), factura=factura, vence=vence, pagada_el=pagada)
        certificacion('F1', HOY - timedelta(days=1))
        certificacion('F2', HOY)                                    # vence hoy: todavía no está vencida
        certificacion('F3', HOY - timedelta(days=9), pagada=HOY)
        tipo = Pago._meta.get_field('tipo').choices
        for nombre, vence in (('Atrasado', HOY - timedelta(days=2)), ('Pronto', HOY + timedelta(days=7)), ('Lejos', HOY + timedelta(days=8))):
            Pago.objects.create(tipo=tipo[0][0], nombre=nombre, importe=50, fecha=HOY, plazo='OTR', vence=vence)
        for nombre, presupuesto in (('Al 80', 125), ('Al 79', 126), ('Pasado', 60)):
            p = Proyecto.objects.create(nombre=nombre, tipo='OBR', presupuesto=presupuesto)
            Consumo.objects.create(proyecto=p, material=self.tuberia, trabajador=self.oficina, cantidad=100, precio_unitario=1)
        atencion = self.client.get(reverse('index')).context['atencion']
        self.assertEqual((atencion['vencidas']['n'], atencion['vencidas']['total']), (1, Decimal('121.00')))
        self.assertEqual((atencion['pagos']['n'], atencion['pagos']['atrasados'], atencion['pagos']['quienes']), (2, 1, 'Atrasado, Pronto'))
        self.assertEqual([(t['proyecto'].nombre, t['usado']) for t in atencion['trabajos']], [('Pasado', 166), ('Al 80', 80)])
        self.assertContains(self.client.get(reverse('index')), 'Pasado 40 €')

    def test_los_trabajadores_no_ven_dinero(self):
        self.client.force_login(self.oficial)
        self.assertNotIn('atencion', self.client.get(reverse('index')).context)


class GraficaTesoreria(PruebaBase):
    def test_escala_redonda(self):
        meses = [{'numero': n, 'ventas': Decimal(0), 'compras': Decimal(0)} for n in range(1, 13)]
        self.assertIsNone(grafica_caja(meses))
        meses[2] = {'numero': 3, 'ventas': Decimal('41651'), 'compras': Decimal('22360')}
        grafica = grafica_caja(meses)
        self.assertEqual([r['valor'] for r in grafica['rayas']], [0, 10000, 20000, 30000, 40000, 50000])
        self.assertEqual((grafica['meses'][2]['entra'], grafica['meses'][2]['sale']), ('83.30', '44.72'))

    def test_pagina(self):
        self.client.force_login(self.oficina)
        self.assertContains(self.client.get(reverse('tesoreria')), 'Apuntar un pago')
        Pago.objects.create(tipo=Pago._meta.get_field('tipo').choices[0][0], nombre='Gestoría', importe=90, fecha=HOY, pagada_el=HOY)
        self.assertContains(self.client.get(reverse('tesoreria')), 'class="caja__barra caja__barra--sale" style="height: 90.00%"')
