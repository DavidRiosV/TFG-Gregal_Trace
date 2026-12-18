"""Almacén: todos ven qué hay y qué no; solo Oficina cambia las unidades."""
import json
import tempfile
from decimal import Decimal
from io import StringIO
from pathlib import Path

from django.core.management import call_command
from django.urls import reverse

from gestion.models import Categoria, Material

from .base import PruebaBase


class AlmacenTests(PruebaBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        fontaneria, _ = Categoria.objects.get_or_create(codigo='FON', defaults={'nombre': 'Fontanería'})
        cls.codo = Material.objects.create(nombre='Codo 32, 90 · Fusión', categoria=fontaneria, precio=0,
                                           stock=Decimal('12'))
        cls.te = Material.objects.create(nombre='Te 40 · Fusión', categoria=fontaneria, precio=0, stock=0)

    def test_hace_falta_entrar(self):
        respuesta = self.client.get(reverse('almacen'))
        self.assertEqual(respuesta.status_code, 302)
        self.assertIn(reverse('login'), respuesta.url)

    def test_un_peon_ve_lo_que_hay_y_lo_que_no(self):
        self.client.force_login(self.peon)
        respuesta = self.client.get(reverse('almacen'))
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'Codo 32, 90 · Fusión')
        self.assertContains(respuesta, '12 ud')
        self.assertContains(respuesta, 'No hay')
        # Las horas no son material de almacén
        self.assertNotContains(respuesta, 'Hora Oficial')
        # Un trabajador no puede cambiar las unidades
        self.assertNotContains(respuesta, reverse('almacen_cambiar', args=[self.codo.pk]))

    def test_buscar_sin_tildes_ni_mayusculas(self):
        self.client.force_login(self.oficial)
        respuesta = self.client.get(reverse('almacen'), {'q': 'CODO 32'})
        self.assertContains(respuesta, 'Codo 32, 90 · Fusión')
        self.assertNotContains(respuesta, 'Te 40 · Fusión')

    def test_filtrar_hay_y_no_hay(self):
        self.client.force_login(self.peon)
        hay = self.client.get(reverse('almacen'), {'hay': 'si'})
        self.assertIn(self.codo, hay.context['materiales'])
        self.assertNotIn(self.te, hay.context['materiales'])
        no_hay = self.client.get(reverse('almacen'), {'hay': 'no'})
        self.assertIn(self.te, no_hay.context['materiales'])
        self.assertNotIn(self.codo, no_hay.context['materiales'])

    def test_oficina_cambia_las_unidades(self):
        self.client.force_login(self.oficina)
        volver = reverse('almacen') + '?q=te'
        respuesta = self.client.post(reverse('almacen_cambiar', args=[self.te.pk]), {'stock': '5', 'volver': volver})
        self.assertRedirects(respuesta, volver, fetch_redirect_response=False)
        self.te.refresh_from_db()
        self.assertEqual(self.te.stock, Decimal('5'))

    def test_no_se_aceptan_unidades_negativas_ni_texto(self):
        self.client.force_login(self.oficina)
        for valor in ['-3', 'muchos', '', 'NaN']:
            self.client.post(reverse('almacen_cambiar', args=[self.codo.pk]), {'stock': valor})
            self.codo.refresh_from_db()
            self.assertEqual(self.codo.stock, Decimal('12'), valor)

    def test_volver_solo_a_la_web(self):
        self.client.force_login(self.oficina)
        respuesta = self.client.post(reverse('almacen_cambiar', args=[self.codo.pk]),
                                     {'stock': '3', 'volver': 'https://otra-web.com/'})
        self.assertEqual(respuesta.url, reverse('almacen'))

    def test_un_trabajador_no_puede_cambiar_unidades(self):
        self.client.force_login(self.oficial)
        respuesta = self.client.post(reverse('almacen_cambiar', args=[self.codo.pk]), {'stock': '0'})
        self.assertNotEqual(respuesta.status_code, 200)
        self.codo.refresh_from_db()
        self.assertEqual(self.codo.stock, Decimal('12'))

    def test_enlace_en_el_menu_para_todos(self):
        for usuario in (self.peon, self.oficina):
            self.client.force_login(usuario)
            self.assertContains(self.client.get(reverse('index')), reverse('almacen'))

    def test_cargar_stock_desde_archivo(self):
        with tempfile.TemporaryDirectory() as carpeta:
            archivo = Path(carpeta) / 'stock.json'
            archivo.write_text(json.dumps([
                {'nombre': 'Te 40 · Fusión', 'unidades': 7},
                {'nombre': 'No existe', 'unidades': 1},
            ]), encoding='utf-8')
            salida = StringIO()
            call_command('cargar_stock', str(archivo), stdout=salida)
        self.te.refresh_from_db()
        self.assertEqual(self.te.stock, Decimal('7'))
        self.assertIn('No existe', salida.getvalue())

    def test_formulario_de_material_guarda_el_stock(self):
        self.client.force_login(self.oficina)
        datos = {'nombre': 'Te 40 · Fusión', 'categoria': 'FON', 'tipo': '', 'clase': 'PRI', 'unidad': 'UD',
                 'precio': '1.00', 'stock': '9', 'proveedor': ''}
        self.client.post(reverse('material_editar', args=[self.te.pk]), datos)
        self.te.refresh_from_db()
        self.assertEqual(self.te.stock, Decimal('9'))
