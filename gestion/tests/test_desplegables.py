"""Elegir un trabajo: siempre con buscador y agrupado por tipo. El buscador lo pone desplegables.js sobre
los <select data-buscar> y los campos con sugerencias; aquí se comprueba lo que recibe del servidor."""
from django.urls import reverse

from gestion.forms import agrupar_por_tipo
from gestion.models import Albaran, Cita, Proyecto

from .base import PruebaBase


class ElegirTrabajo(PruebaBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.reforma = Proyecto.objects.create(nombre='INT26040 · Cala Blanca', tipo='INT', cliente='Hotel Mar')
        cls.estudio = Proyecto.objects.create(nombre='ING26001 · Memoria', tipo='ING')

    def setUp(self):
        self.client.force_login(self.oficina)

    def grupos(self, respuesta):
        return [linea.split('"')[1] for linea in respuesta.content.decode().split('<optgroup label=')[1:]
                for linea in ['=' + linea]]

    def test_los_tipos_salen_en_plural_y_en_el_orden_del_menu(self):
        grupos = agrupar_por_tipo([self.estudio, self.reforma, self.obra])
        self.assertEqual(grupos, [('Obras', [self.obra]), ('Intervenciones', [self.reforma]), ('Ingeniería', [self.estudio])])

    def test_cita_con_un_solo_campo_y_tambien_ingenieria(self):
        respuesta = self.client.get(reverse('lista_citas'))
        self.assertContains(respuesta, 'data-buscar')
        self.assertNotContains(respuesta, 'data-filtrar-select')
        self.assertContains(respuesta, '<optgroup label="Ingeniería">')
        self.assertContains(respuesta, 'INT26040 · Cala Blanca · Hotel Mar')

    def test_al_editar_una_cita_de_ingenieria_sale_su_trabajo(self):
        cita = Cita.objects.create(proyecto=self.estudio, fecha='2027-01-10', motivo='Visita')
        self.assertContains(self.client.get(reverse('cita_editar', args=[cita.pk])),
                            f'<option value="{self.estudio.pk}" selected>')

    def test_agenda_agrupada_y_sin_ingenieria(self):
        respuesta = self.client.get(reverse('empleado_agenda', args=[self.peon.pk]))
        self.assertEqual(self.grupos(respuesta), ['Obras', 'Intervenciones'])
        self.assertContains(respuesta, '<option value="INT26040 · Cala Blanca">Hotel Mar</option>')

    def test_factura_agrupada_con_los_terminados_marcados(self):
        respuesta = self.client.get(reverse('factura_crear'))
        self.assertContains(respuesta, '<optgroup label="Obras">', count=1)
        self.assertContains(respuesta, '<optgroup label="Intervenciones">', count=1)
        self.assertRegex(respuesta.content.decode(), f'<option value="{self.terminada.nombre}">[^<]*Terminado</option>')

    def test_gasto_de_subcontrata_agrupado(self):
        respuesta = self.client.get(reverse('subcontratas'))
        self.assertContains(respuesta, '<datalist id="trabajos"')
        self.assertContains(respuesta, '<optgroup label="Intervenciones">', count=1)

    def test_albaran_sin_obra(self):
        Albaran.objects.create(archivo='albaranes/x.pdf', subido_por=self.oficina)
        respuesta = self.client.get(reverse('lista_albaranes'))
        self.assertContains(respuesta, 'data-buscar')
        self.assertEqual(self.grupos(respuesta), ['Obras', 'Intervenciones'])

    def test_la_pagina_sin_conexion_lleva_el_buscador(self):
        self.assertContains(self.client.get(reverse('sin_conexion')), 'js/desplegables.js')
        self.assertContains(self.client.get('/sw.js'), 'js/desplegables.js')
