"""Ficha del trabajo: albaranes, informes y fotos por separado, y el contacto del cliente en los mantenimientos."""
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from gestion.models import Albaran, Contacto, Proyecto

from .base import PruebaBase

PDF = b'%PDF-1.4 prueba'
JPG = b'\xff\xd8\xff' + b'0' * 20


class Informes(PruebaBase):
    def subir(self, nombre, contenido, tipo, descripcion=''):
        self.client.force_login(self.oficial)
        return self.client.post(reverse('detalle_proyecto', args=[self.obra.pk]), {
            'apunte': 'albaran', 'tipo': tipo, 'descripcion': descripcion, 'archivo': SimpleUploadedFile(nombre, contenido)}, follow=True)

    def test_se_sube_como_un_albaran(self):
        self.assertContains(self.subir('revision.pdf', PDF, 'INF', 'Revisión anual'), 'Informe «Revisión anual» subido.')
        self.assertEqual(self.obra.albaranes.get().tipo, 'INF')

    def test_solo_pdf(self):
        self.assertContains(self.subir('foto.jpg', JPG, 'INF'), 'Los informes tienen que ser PDF.')
        self.assertFalse(Albaran.objects.exists())

    def test_claude_no_los_lee(self):
        with mock.patch('gestion.lector.lectura_activada', return_value=True), mock.patch('gestion.lector.leer_albaran') as leer:
            self.subir('revision.pdf', PDF, 'INF')
        leer.assert_not_called()
        self.assertEqual(Albaran.objects.get().lectura, '')

    def test_cada_tipo_en_su_grupo(self):
        for nombre, contenido, tipo in [('a.pdf', PDF, 'ALB'), ('f.jpg', JPG, 'FOT'), ('i.pdf', PDF, 'INF'), ('b.pdf', PDF, 'ALB')]:
            respuesta = self.subir(nombre, contenido, tipo)
        grupos = [(g['titulo'], g['total'], len(g['albaranes'])) for g in respuesta.context['grupos_albaranes']]
        self.assertEqual(grupos, [('Albaranes', 2, 2), ('Informes', 1, 1), ('Fotos de la obra', 1, 1)])
        # Dentro de cada grupo, el último subido va primero
        self.assertIn('b', respuesta.context['grupos_albaranes'][0]['albaranes'][0].nombre_archivo())

    def test_el_total_es_el_de_todas_las_paginas(self):
        for n in range(27):
            Albaran.objects.create(proyecto=self.obra, archivo=f'albaranes/{n}.pdf', subido_por=self.oficial)
        Albaran.objects.create(proyecto=self.obra, archivo='albaranes/i.pdf', tipo='INF', subido_por=self.oficial)
        self.client.force_login(self.oficina)
        url = reverse('detalle_proyecto', args=[self.obra.pk])
        primera = self.client.get(url).context['grupos_albaranes']
        self.assertEqual([(g['tipo'], g['total'], len(g['albaranes'])) for g in primera], [('ALB', 27, 25)])
        segunda = self.client.get(url + '?albaranes=2').context['grupos_albaranes']
        self.assertEqual([(g['tipo'], g['total'], len(g['albaranes'])) for g in segunda], [('ALB', 27, 2), ('INF', 1, 1)])


class ContactoEnMantenimientos(PruebaBase):
    def setUp(self):
        self.mantenimiento = Proyecto.objects.create(nombre='MAN26001 · Hotel', tipo='MAN', cliente='Hotel Sol')
        self.url = reverse('detalle_proyecto', args=[self.mantenimiento.pk])
        self.client.force_login(self.oficina)

    def test_anadirlo_desde_la_ficha_y_volver(self):
        respuesta = self.client.get(self.url)
        self.assertContains(respuesta, 'Añadir contacto')
        respuesta = self.client.post(respuesta.context['contacto_cliente']['url'], {
            'nombre': 'Hotel Sol', 'persona': 'Aina', 'telefono': '600111222', 'correo': '', 'direccion': 'Calle Mayor 1'})
        self.assertRedirects(respuesta, self.url)
        respuesta = self.client.get(self.url)
        for texto in ('Aina', 'href="tel:600111222"', 'Calle Mayor 1'):
            self.assertContains(respuesta, texto)
        # Y para cambiarlo, también se vuelve a la ficha
        respuesta = self.client.post(respuesta.context['contacto_cliente']['url'], {
            'nombre': 'Hotel Sol', 'persona': 'Joan', 'telefono': '', 'correo': '', 'direccion': ''})
        self.assertRedirects(respuesta, self.url)
        self.assertEqual(Contacto.objects.get().persona, 'Joan')

    def test_sin_cliente_lleva_a_ponerlo(self):
        Proyecto.objects.filter(pk=self.mantenimiento.pk).update(cliente='')
        respuesta = self.client.get(self.url)
        self.assertContains(respuesta, 'Poner el cliente')
        self.assertEqual(respuesta.context['contacto_cliente']['url'], reverse('proyecto_editar', args=[self.mantenimiento.pk]))

    def test_solo_en_mantenimientos_y_solo_oficina(self):
        self.assertNotIn('contacto_cliente', self.client.get(reverse('detalle_proyecto', args=[self.obra.pk])).context)
        self.client.force_login(self.oficial)
        self.assertNotIn('contacto_cliente', self.client.get(self.url).context)

    def test_ficha_inventada_no_molesta(self):
        for ficha in ('99999', 'abc', '//malo.com'):
            respuesta = self.client.post(reverse('contacto_crear', args=['clientes']) + f'?ficha={ficha}', {'nombre': f'Cliente {ficha}'})
            self.assertRedirects(respuesta, reverse('contactos', args=['clientes']))
