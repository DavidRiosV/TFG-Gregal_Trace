"""Lista de subcontratas (Oficina) y elección de la empresa al añadir un gasto."""
from datetime import date
from decimal import Decimal

from django.urls import reverse

from gestion.economia import resumen
from gestion.models import GastoSubcontrata, Subcontrata

from .base import PruebaBase, subcontrata


class ListaSubcontratas(PruebaBase):
    def setUp(self):
        self.client.force_login(self.oficina)
        self.url = reverse('contactos', args=['subcontratas'])
        self.nueva = reverse('contacto_crear', args=['subcontratas'])

    def gasto(self, empresa, importe='100'):
        return self.client.post(reverse('subcontratas'), {
            'trabajo': self.obra.nombre, 'forma': 'FAC', 'fecha': '2026-05-10', 'empresa': empresa,
            'importe': importe}, follow=True)

    def test_anadir_editar_y_eliminar(self):
        self.client.post(self.nueva, {'nombre': 'grúas  llevant', 'oficio': 'Grúas', 'telefono': '971000000', 'correo': ''})
        s = Subcontrata.objects.get()
        self.assertEqual(s.nombre, 'Grúas llevant')
        self.assertContains(self.client.get(self.url), '971000000')
        self.client.post(reverse('subcontrata_editar', args=[s.pk]), {'nombre': 'Grúas Llevant SL'})
        s.refresh_from_db()
        self.assertEqual(s.nombre, 'Grúas Llevant SL')
        self.client.post(reverse('subcontrata_eliminar', args=[s.pk]))
        self.assertFalse(Subcontrata.objects.exists())

    def test_no_se_repite_con_otras_tildes_o_mayusculas(self):
        subcontrata('Grúas Llevant')
        self.assertContains(self.client.post(self.nueva, {'nombre': 'GRUAS llevant'}), 'ya está en la lista')
        self.assertEqual(Subcontrata.objects.count(), 1)

    def test_con_gastos_no_se_elimina(self):
        s = subcontrata('Energy')
        GastoSubcontrata.objects.create(proyecto=self.obra, empresa=s, importe=Decimal('1600'))
        self.assertContains(self.client.get(self.url), '1 trabajo · 1.600,00 €')
        self.assertNotContains(self.client.get(self.url), reverse('subcontrata_eliminar', args=[s.pk]))
        self.client.post(reverse('subcontrata_eliminar', args=[s.pk]))
        self.assertTrue(Subcontrata.objects.filter(pk=s.pk).exists())

    def test_buscar(self):
        subcontrata('Grúas Llevant')
        subcontrata('Excavaciones Pons')
        respuesta = self.client.get(self.url, {'q': 'gruas'})
        self.assertContains(respuesta, 'Grúas Llevant')
        self.assertNotContains(respuesta, 'Excavaciones Pons')

    def test_el_gasto_usa_la_de_la_lista(self):
        s = subcontrata('Grúas Llevant')
        self.assertContains(self.client.get(reverse('subcontratas')), '<option value="Grúas Llevant">')
        self.gasto('gruas llevant')
        self.assertEqual(GastoSubcontrata.objects.get().empresa, s)

    def test_una_nueva_se_anade_a_la_lista(self):
        self.assertContains(self.gasto('Pladur Manacor'), 'se ha añadido a la lista')
        self.assertEqual(GastoSubcontrata.objects.get().empresa.nombre, 'Pladur Manacor')

    def test_si_el_gasto_no_vale_no_se_anade(self):
        self.gasto('Pladur Manacor', importe='0')
        self.assertFalse(Subcontrata.objects.exists())

    def test_editar_el_gasto_trae_la_empresa_puesta(self):
        gasto = GastoSubcontrata.objects.create(proyecto=self.obra, empresa=subcontrata('Energy'), importe=Decimal('5'))
        self.assertContains(self.client.get(reverse('gasto_subcontrata_editar', args=[gasto.pk])), 'value="Energy"')

    def test_un_operario_no_entra(self):
        s = subcontrata('Energy')
        self.client.force_login(self.oficial)
        for url in (self.nueva, reverse('subcontrata_editar', args=[s.pk]), reverse('subcontrata_eliminar', args=[s.pk])):
            self.assertNotEqual(self.client.post(url, {'nombre': 'X'}).status_code, 200)
        self.assertEqual(Subcontrata.objects.get().nombre, 'Energy')
        self.assertNotContains(self.client.get(reverse('index')), self.url)


class PactadoYFactura(PruebaBase):
    def setUp(self):
        self.client.force_login(self.oficina)
        self.url = reverse('subcontratas')

    def datos(self, **cambios):
        return {'trabajo': self.obra.nombre, 'empresa': 'Energy', 'forma': 'PAC', 'importe': '1500',
                'fecha': '2026-05-10', 'concepto': '', **cambios}

    def test_el_pactado_cuenta_como_gasto(self):
        self.assertRedirects(self.client.post(self.url, self.datos()), self.url)
        gasto = GastoSubcontrata.objects.get()
        self.assertEqual((gasto.forma, gasto.pactado, gasto.creado_por), ('PAC', Decimal('1500'), self.oficina))
        self.assertEqual(resumen(self.obra).gastado, Decimal('1500'))

    def test_la_factura_sustituye_al_pactado_sin_sumarse(self):
        self.client.post(self.url, self.datos())
        gasto = GastoSubcontrata.objects.get()
        url = reverse('gasto_subcontrata_editar', args=[gasto.pk])
        respuesta = self.client.get(url + '?factura=1')
        self.assertEqual(respuesta.context['formulario']['forma'].value(), 'FAC')
        self.assertEqual(respuesta.context['formulario']['fecha'].value(), date.today())
        self.assertContains(respuesta, 'Precio pactado: 1.500,00 €')
        self.client.post(url, self.datos(forma='FAC', importe='1600', fecha='2026-06-01'))
        gasto.refresh_from_db()
        self.assertEqual((gasto.forma, gasto.importe, gasto.pactado), ('FAC', Decimal('1600'), Decimal('1500')))
        self.assertEqual(resumen(self.obra).gastado, Decimal('1600'))
        self.assertContains(self.client.get(self.url), 'Se pactó en 1.500,00 €')

    def test_cambiar_el_precio_pactado(self):
        self.client.post(self.url, self.datos())
        gasto = GastoSubcontrata.objects.get()
        self.client.post(reverse('gasto_subcontrata_editar', args=[gasto.pk]), self.datos(importe='1400'))
        gasto.refresh_from_db()
        self.assertEqual((gasto.importe, gasto.pactado), (Decimal('1400'), Decimal('1400')))

    def test_hay_que_elegir_pactado_o_factura(self):
        self.assertContains(self.client.post(self.url, self.datos(forma='')), 'Elige si es el precio pactado')
        self.assertFalse(GastoSubcontrata.objects.exists())

    def test_trabajo_que_no_existe(self):
        self.assertContains(self.client.post(self.url, self.datos(trabajo='Zzz')), 'No hay ningún trabajo con ese nombre')
        self.assertFalse(Subcontrata.objects.exists())

    def test_desde_la_ficha_sale_el_trabajo_puesto_y_solo_lo_suyo(self):
        self.client.post(self.url, self.datos())
        self.client.post(self.url, self.datos(trabajo=self.terminada.nombre, empresa='Pladur'))
        url = f'{self.url}?proyecto={self.obra.pk}'
        respuesta = self.client.get(url)
        self.assertEqual(respuesta.context['formulario']['trabajo'].value(), self.obra.nombre)
        self.assertEqual([g.empresa.nombre for g in respuesta.context['gastos']], ['Energy'])
        self.assertRedirects(self.client.post(url, self.datos()), url)

    def test_filtrar_y_buscar(self):
        self.client.post(self.url, self.datos())
        self.client.post(self.url, self.datos(empresa='Pladur', forma='FAC', importe='200'))
        respuesta = self.client.get(self.url, {'estado': 'PAC'})
        self.assertEqual((len(respuesta.context['gastos']), respuesta.context['total']), (1, Decimal('1500')))
        self.assertEqual(len(self.client.get(self.url, {'q': 'pladur'}).context['gastos']), 1)

    def test_borrar(self):
        self.client.post(self.url, self.datos())
        self.client.post(reverse('gasto_subcontrata_eliminar', args=[GastoSubcontrata.objects.get().pk]))
        self.assertFalse(GastoSubcontrata.objects.exists())

    def test_un_operario_no_entra(self):
        gasto = GastoSubcontrata.objects.create(proyecto=self.obra, empresa=subcontrata('Energy'), importe=Decimal('5'))
        self.client.force_login(self.oficial)
        self.client.post(self.url, self.datos())
        self.client.post(reverse('gasto_subcontrata_editar', args=[gasto.pk]), self.datos())
        self.client.post(reverse('gasto_subcontrata_eliminar', args=[gasto.pk]))
        self.assertEqual(GastoSubcontrata.objects.get().importe, Decimal('5'))


class PrecioPorUnidad(PruebaBase):
    """Como un material: unidades x precio. El importe se calcula al guardar."""
    def setUp(self):
        self.client.force_login(self.oficina)
        self.url = reverse('subcontratas')

    def datos(self, **cambios):
        return {'trabajo': self.obra.nombre, 'empresa': 'Energy', 'forma': 'PAC', 'por_unidades': 'on', 'unidades': '120.5',
                'precio_unidad': '18', 'importe': '', 'fecha': '2026-05-10', 'concepto': 'Falso techo', **cambios}

    def test_el_importe_se_calcula(self):
        # Aunque llegue otro importe, manda la cuenta
        self.assertRedirects(self.client.post(self.url, self.datos(importe='7')), self.url)
        gasto = GastoSubcontrata.objects.get()
        self.assertEqual((gasto.importe, gasto.pactado), (Decimal('2169'), Decimal('2169')))
        self.assertEqual(resumen(self.obra).gastado, Decimal('2169'))
        for url in (self.url, reverse('detalle_proyecto', args=[self.obra.pk])):
            self.assertContains(self.client.get(url), '120,50 ud × 18,00 €')

    def test_desde_la_ficha(self):
        self.client.post(reverse('detalle_proyecto', args=[self.obra.pk]), {'apunte': 'subcontrata', **self.datos()})
        self.assertEqual(GastoSubcontrata.objects.get().importe, Decimal('2169'))

    def test_faltan_datos(self):
        respuesta = self.client.post(self.url, self.datos(unidades='', precio_unidad='0'))
        self.assertContains(respuesta, 'Pon cuántas unidades son.')
        self.assertContains(respuesta, 'Pon el precio de cada unidad.')
        self.assertContains(self.client.post(self.url, self.datos(unidades='0.01', precio_unidad='0.01')), 'el importe no es válido')
        self.assertContains(self.client.post(self.url, self.datos(unidades='99999999', precio_unidad='99')), 'el importe no es válido')
        self.assertContains(self.client.post(self.url, self.datos(por_unidades='')), 'Pon el importe.')
        self.assertFalse(GastoSubcontrata.objects.exists())

    def test_la_factura_con_otras_unidades(self):
        self.client.post(self.url, self.datos())
        gasto = GastoSubcontrata.objects.get()
        url = reverse('gasto_subcontrata_editar', args=[gasto.pk]) + '?factura=1'
        formulario = self.client.get(url).context['formulario']
        self.assertTrue(formulario['por_unidades'].value())
        self.client.post(url, self.datos(forma='FAC', unidades='130'))
        gasto.refresh_from_db()
        self.assertEqual((gasto.importe, gasto.pactado), (Decimal('2340'), Decimal('2169')))

    def test_pasar_a_importe_total(self):
        self.client.post(self.url, self.datos())
        gasto = GastoSubcontrata.objects.get()
        self.client.post(reverse('gasto_subcontrata_editar', args=[gasto.pk]), self.datos(por_unidades='', importe='2000'))
        gasto.refresh_from_db()
        self.assertEqual((gasto.importe, gasto.unidades, gasto.precio_unidad), (Decimal('2000'), None, None))
        self.assertNotContains(self.client.get(self.url), ' ud × ')


class DesdeLaFicha(PruebaBase):
    """Las subcontratas se añaden, cambian y borran sin salir de la ficha del trabajo."""
    def setUp(self):
        self.client.force_login(self.oficina)
        self.ficha = reverse('detalle_proyecto', args=[self.obra.pk])

    def anadir(self, **cambios):
        return self.client.post(self.ficha, {'apunte': 'subcontrata', 'empresa': 'Energy', 'forma': 'PAC',
                                             'importe': '1500', 'fecha': '2026-05-10', **cambios})

    def test_elegir_una_de_la_lista(self):
        s = subcontrata('Energy')
        respuesta = self.client.get(self.ficha)
        self.assertContains(respuesta, '<option value="Energy">')
        self.assertNotContains(respuesta, 'name="trabajo"')   # el trabajo es este: no se pregunta
        self.assertRedirects(self.anadir(), self.ficha + '#economia', fetch_redirect_response=False)
        gasto = GastoSubcontrata.objects.get()
        self.assertEqual((gasto.empresa, gasto.proyecto, gasto.forma, gasto.creado_por), (s, self.obra, 'PAC', self.oficina))

    def test_poner_una_nueva(self):
        self.anadir(empresa='Pladur Manacor')
        self.assertEqual(GastoSubcontrata.objects.get().empresa.nombre, 'Pladur Manacor')

    def test_con_errores_se_queda_abierto(self):
        respuesta = self.anadir(forma='')
        self.assertContains(respuesta, 'Elige si es el precio pactado')
        self.assertFalse(Subcontrata.objects.exists())

    def test_factura_editar_y_borrar_vuelven_a_la_ficha(self):
        self.anadir()
        gasto = GastoSubcontrata.objects.get()
        editar = reverse('gasto_subcontrata_editar', args=[gasto.pk])
        self.assertContains(self.client.get(self.ficha), editar + '?factura=1&ficha=1')
        respuesta = self.client.post(editar + '?factura=1&ficha=1', {
            'trabajo': self.obra.nombre, 'empresa': 'Energy', 'forma': 'FAC', 'importe': '1600', 'fecha': '2026-06-01'})
        self.assertRedirects(respuesta, self.ficha + '#economia', fetch_redirect_response=False)
        self.assertContains(self.client.get(self.ficha), 'se pactó en 1.500,00 €')
        respuesta = self.client.post(reverse('gasto_subcontrata_eliminar', args=[gasto.pk]) + '?ficha=1')
        self.assertRedirects(respuesta, self.ficha + '#economia', fetch_redirect_response=False)
        self.assertFalse(GastoSubcontrata.objects.exists())

    def test_un_operario_no_puede(self):
        self.client.force_login(self.oficial)
        self.anadir()
        self.assertFalse(GastoSubcontrata.objects.exists())
