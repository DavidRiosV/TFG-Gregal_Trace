"""Contactos (Oficina): clientes, proveedores y subcontratas."""
from decimal import Decimal

from django.urls import reverse

from gestion.models import Contacto, GastoSubcontrata, Material, Proyecto, Subcontrata

from .base import PruebaBase, subcontrata


class ContactosTests(PruebaBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        Material.objects.filter(pk=cls.tuberia.pk).update(proveedor='Fontgas')

    def setUp(self):
        self.client.force_login(self.oficina)
        self.clientes = reverse('contactos', args=['clientes'])
        self.nuevo = reverse('contacto_crear', args=['clientes'])

    def nombres(self, url, **datos):
        return [f['nombre'] for f in self.client.get(url, datos).context['filas']]

    def test_salen_los_que_ya_estan_en_uso(self):
        self.assertEqual(self.nombres(reverse('contactos')), ['Marta Pons'])
        self.assertContains(self.client.get(self.clientes), '1 trabajo · sin datos')
        self.assertEqual(self.nombres(reverse('contactos', args=['proveedores'])), ['Fontgas'])
        subcontrata('Energy')
        self.assertEqual(self.nombres(reverse('contactos', args=['subcontratas'])), ['Energy'])
        self.assertEqual(self.client.get(reverse('contactos', args=['nada'])).status_code, 404)

    def test_poner_los_datos_de_uno_en_uso(self):
        respuesta = self.client.get(self.nuevo + '?nombre=Marta+Pons')
        self.assertContains(respuesta, 'value="Marta Pons"')
        self.client.post(self.nuevo + '?nombre=Marta+Pons', {'nombre': 'Marta Pons', 'telefono': '971111111'})
        respuesta = self.client.get(self.clientes)
        self.assertEqual(len(respuesta.context['filas']), 1)
        self.assertContains(respuesta, 'tel:971111111')

    def test_cambiar_el_nombre_cambia_los_trabajos(self):
        Proyecto.objects.filter(pk=self.terminada.pk).update(cliente='MARTA  pons')
        contacto = Contacto.objects.create(tipo='CLI', nombre='Marta Pons')
        self.client.post(reverse('contacto_editar', args=[contacto.pk]), {'nombre': 'Marta Pons Vidal'})
        self.assertEqual(set(Proyecto.objects.values_list('cliente', flat=True)), {'Marta Pons Vidal'})
        self.assertEqual(self.nombres(self.clientes), ['Marta Pons Vidal'])

    def test_no_se_repite(self):
        Contacto.objects.create(tipo='CLI', nombre='José Vidal')
        self.assertContains(self.client.post(self.nuevo, {'nombre': 'jose vidal'}), 'ya está en Contactos')
        # El mismo nombre sí puede ser cliente y proveedor
        self.client.post(reverse('contacto_crear', args=['proveedores']), {'nombre': 'José Vidal'})
        self.assertEqual(Contacto.objects.count(), 2)

    def test_eliminar_solo_si_no_esta_en_uso(self):
        en_uso = Contacto.objects.create(tipo='CLI', nombre='Marta Pons')
        libre = Contacto.objects.create(tipo='CLI', nombre='Otro')
        for contacto in (en_uso, libre):
            self.client.post(reverse('contacto_eliminar', args=[contacto.pk]))
        self.assertEqual(list(Contacto.objects.all()), [en_uso])

    def test_se_sugieren_al_crear_trabajos_y_materiales(self):
        Contacto.objects.create(tipo='CLI', nombre='Hotel Nuevo')
        Contacto.objects.create(tipo='PRO', nombre='Saltoki')
        respuesta = self.client.get(reverse('proyecto_editar', args=[self.obra.pk]))
        self.assertEqual(respuesta.context['clientes'], ['Hotel Nuevo', 'Marta Pons'])
        respuesta = self.client.get(reverse('material_editar', args=[self.tuberia.pk]))
        self.assertEqual(respuesta.context['proveedores'], ['Fontgas', 'Saltoki'])

    def test_buscar(self):
        Contacto.objects.create(tipo='CLI', nombre='Hotel Nuevo', telefono='971222222')
        self.assertEqual(self.nombres(self.clientes, q='971222'), ['Hotel Nuevo'])

    def test_editar_una_subcontrata_desde_contactos(self):
        s = subcontrata('Energy')
        url = reverse('subcontrata_editar', args=[s.pk])
        self.assertRedirects(self.client.post(url, {'nombre': 'Energy System'}), reverse('contactos', args=['subcontratas']))
        self.assertEqual(Subcontrata.objects.get().nombre, 'Energy System')

    def test_crear_una_subcontrata_sin_salir_de_contactos(self):
        lista, nueva = reverse('contactos', args=['subcontratas']), reverse('contacto_crear', args=['subcontratas'])
        self.assertEqual(self.client.get(lista).context['url_nuevo'], nueva)
        respuesta = self.client.get(nueva)
        self.assertEqual((respuesta.context['titulo'], respuesta.context['seccion']), ('Nueva subcontrata', 'contactos'))
        # Los datos de la empresa
        self.assertEqual(list(respuesta.context['formulario'].fields), ['nombre', 'oficio', 'telefono', 'correo'])
        datos = {'nombre': 'Grúas Llevant', 'oficio': 'Grúas', 'telefono': '971000000'}
        self.assertRedirects(self.client.post(nueva, datos), lista)
        self.assertEqual(self.nombres(lista), ['Grúas Llevant'])
        self.assertContains(self.client.post(nueva, {'nombre': 'GRUAS llevant'}), 'ya está en la lista')
        self.assertEqual(Subcontrata.objects.count(), 1)

    def test_eliminar_una_subcontrata_desde_contactos(self):
        lista = reverse('contactos', args=['subcontratas'])
        con_gasto, libre = subcontrata('Energy'), subcontrata('Grúas Llevant')
        GastoSubcontrata.objects.create(proyecto=self.obra, empresa=con_gasto, importe=Decimal('1600'))
        respuesta = self.client.get(lista)
        self.assertContains(respuesta, '1 trabajo · 1.600,00 €')
        self.assertNotContains(respuesta, reverse('subcontrata_eliminar', args=[con_gasto.pk]))
        url = reverse('subcontrata_eliminar', args=[libre.pk])
        self.assertContains(respuesta, url)
        self.assertRedirects(self.client.post(url), lista)
        self.assertEqual(self.nombres(lista), ['Energy'])

    def test_subcontratas_no_sale_en_el_menu(self):
        # Todo lo de las subcontratas está en Contactos, también lo pagado en cada trabajo
        lista, gastos = reverse('contactos', args=['subcontratas']), reverse('subcontratas')
        self.assertNotContains(self.client.get(reverse('index')), f'href="{gastos}"')
        self.assertContains(self.client.get(lista), f'href="{gastos}"')
        self.assertNotContains(self.client.get(self.clientes), f'href="{gastos}"')
        respuesta = self.client.get(gastos)
        self.assertEqual(respuesta.context['seccion'], 'contactos')
        self.assertContains(respuesta, f'href="{lista}"')

    def test_la_direccion_antigua_de_empresas_lleva_a_contactos(self):
        self.assertRedirects(self.client.get('/subcontratas/empresas/'), reverse('contactos', args=['subcontratas']))

    def test_un_cliente_abre_sus_trabajos(self):
        Proyecto.objects.filter(pk=self.terminada.pk).update(cliente='MARTA  pons')
        otro = Proyecto.objects.create(nombre='INT26001 · Otra', tipo='INT', cliente='Otro')
        mantenimiento = Proyecto.objects.create(nombre='MAN26001 · Caldera', tipo='MAN', cliente='Marta Pons')
        Contacto.objects.create(tipo='CLI', nombre='Marta Pons', telefono='971111111')
        url = reverse('cliente_ver') + '?nombre=Marta+Pons'
        self.assertContains(self.client.get(self.clientes), f'href="{url}"')
        respuesta = self.client.get(url)
        # Agrupados por tipo y, dentro, primero los que están en proceso
        self.assertEqual([(g['titulo'], list(g['trabajos'])) for g in respuesta.context['grupos']],
                         [('Obras', [self.obra, self.terminada]), ('Mantenimientos', [mantenimiento])])
        self.assertContains(respuesta, 'tel:971111111')
        for trabajo in (self.obra, self.terminada, mantenimiento):
            self.assertContains(respuesta, f'href="{reverse("detalle_proyecto", args=[trabajo.pk])}"')
        self.assertNotContains(respuesta, otro.nombre)

    def test_un_cliente_sin_datos_tambien_se_abre(self):
        respuesta = self.client.get(reverse('cliente_ver') + '?nombre=Marta+Pons')
        self.assertContains(respuesta, self.obra.nombre)
        self.assertContains(respuesta, 'Añadir datos')

    def test_un_cliente_sin_trabajos(self):
        Contacto.objects.create(tipo='CLI', nombre='Hotel Nuevo')
        self.assertContains(self.client.get(reverse('cliente_ver') + '?nombre=Hotel+Nuevo'), 'no tiene trabajos')
        for nombre in ('', '?nombre=Nadie'):
            self.assertEqual(self.client.get(reverse('cliente_ver') + nombre).status_code, 404)

    def test_una_subcontrata_abre_sus_trabajos(self):
        s = subcontrata('Energy')
        for importe in ('1000', '600'):   # dos gastos en el mismo trabajo: sale una vez, con la suma
            GastoSubcontrata.objects.create(proyecto=self.obra, empresa=s, importe=Decimal(importe))
        GastoSubcontrata.objects.create(proyecto=self.terminada, empresa=subcontrata('Otra'), importe=Decimal('5'))
        url = reverse('subcontrata_ver', args=[s.pk])
        self.assertContains(self.client.get(reverse('contactos', args=['subcontratas'])), f'href="{url}"')
        respuesta = self.client.get(url)
        self.assertEqual([list(g['trabajos']) for g in respuesta.context['grupos']], [[self.obra]])
        self.assertContains(respuesta, '1.600,00 €')
        self.assertContains(respuesta, f'href="{reverse("detalle_proyecto", args=[self.obra.pk])}"')
        self.assertNotContains(respuesta, self.terminada.nombre)

    def test_al_editar_desde_su_pagina_se_vuelve_a_ella(self):
        contacto = Contacto.objects.create(tipo='CLI', nombre='Marta Pons')
        url = reverse('contacto_editar', args=[contacto.pk]) + '?ver=1'
        self.assertContains(self.client.get(reverse('cliente_ver') + '?nombre=Marta+Pons'), f'href="{url}"')
        self.assertRedirects(self.client.post(url, {'nombre': 'Marta Vidal'}), reverse('cliente_ver') + '?nombre=Marta+Vidal')
        nuevo = self.nuevo + '?nombre=Marta+Vidal&ver=1'
        contacto.delete()
        self.assertRedirects(self.client.post(nuevo, {'nombre': 'Marta Vidal'}), reverse('cliente_ver') + '?nombre=Marta+Vidal')
        s = subcontrata('Energy')
        url = reverse('subcontrata_editar', args=[s.pk]) + '?ver=1'
        self.assertRedirects(self.client.post(url, {'nombre': 'Energy SL'}), reverse('subcontrata_ver', args=[s.pk]))

    def test_un_operario_no_entra(self):
        contacto = Contacto.objects.create(tipo='CLI', nombre='Privado', telefono='600000000')
        self.client.force_login(self.oficial)
        self.assertNotEqual(self.client.get(self.clientes).status_code, 200)
        self.assertNotEqual(self.client.get(reverse('cliente_ver') + '?nombre=Privado').status_code, 200)
        self.assertNotEqual(self.client.get(reverse('subcontrata_ver', args=[subcontrata('E').pk])).status_code, 200)
        Subcontrata.objects.all().delete()
        self.client.post(self.nuevo, {'nombre': 'X'})
        self.client.post(reverse('contacto_crear', args=['subcontratas']), {'nombre': 'X'})
        self.assertFalse(Subcontrata.objects.exists())
        self.client.post(reverse('contacto_editar', args=[contacto.pk]), {'nombre': 'X'})
        self.client.post(reverse('contacto_eliminar', args=[contacto.pk]))
        self.assertEqual(Contacto.objects.get().nombre, 'Privado')
