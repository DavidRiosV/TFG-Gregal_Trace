"""Lista de subcontratas (Oficina) y elección de la empresa al añadir un gasto."""
from decimal import Decimal

from django.urls import reverse

from gestion.models import GastoSubcontrata, Subcontrata

from .base import PruebaBase, subcontrata


class ListaSubcontratas(PruebaBase):
    def setUp(self):
        self.client.force_login(self.oficina)
        self.url = reverse('lista_subcontratas')
        self.ficha = reverse('detalle_proyecto', args=[self.obra.pk])

    def gasto(self, empresa, importe='100'):
        return self.client.post(self.ficha, {'apunte': 'subcontrata', 'fecha': '2026-05-10', 'empresa': empresa,
                                             'importe': importe}, follow=True)

    def test_anadir_editar_y_eliminar(self):
        self.client.post(self.url, {'nombre': 'grúas  llevant', 'oficio': 'Grúas', 'telefono': '971000000', 'correo': ''})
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
        self.assertContains(self.client.post(self.url, {'nombre': 'GRUAS llevant'}), 'ya está en la lista')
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
        self.assertContains(self.client.get(self.ficha), '<option value="Grúas Llevant">')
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
        self.assertContains(self.client.get(reverse('economia_editar', args=['subcontrata', gasto.pk])), 'value="Energy"')

    def test_un_operario_no_entra(self):
        s = subcontrata('Energy')
        self.client.force_login(self.oficial)
        for url in (self.url, reverse('subcontrata_editar', args=[s.pk]), reverse('subcontrata_eliminar', args=[s.pk])):
            self.assertNotEqual(self.client.post(url, {'nombre': 'X'}).status_code, 200)
        self.assertEqual(Subcontrata.objects.get().nombre, 'Energy')
        self.assertNotContains(self.client.get(reverse('index')), self.url)
