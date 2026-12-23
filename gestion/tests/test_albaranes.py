"""Subir albaranes y fotos de la obra."""
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from gestion.models import Albaran

from .base import PruebaBase


class Albaranes(PruebaBase):
    def subir(self, nombre, contenido, tipo='ALB'):
        self.client.force_login(self.oficial)
        return self.client.post(reverse('detalle_proyecto', args=[self.obra.pk]), {
            'apunte': 'albaran', 'tipo': tipo, 'descripcion': nombre,
            'archivo': SimpleUploadedFile(nombre, contenido),
        })

    def test_pdf_y_foto(self):
        self.subir('albaran.pdf', b'%PDF-1.4 prueba')
        self.subir('obra.jpg', b'\xff\xd8\xff' + b'0' * 20, tipo='FOT')
        self.assertEqual(Albaran.objects.count(), 2)
        self.assertEqual(Albaran.objects.get(tipo='FOT').etiqueta(), 'FOTO')

    def test_no_vale_cambiar_la_extension(self):
        self.subir('falso.pdf', b'esto no es un pdf')
        self.subir('falso.jpg', b'tampoco una foto')
        self.subir('programa.exe', b'MZ')
        self.assertFalse(Albaran.objects.exists())

    def test_solo_se_ve_con_sesion(self):
        self.subir('albaran.pdf', b'%PDF-1.4 prueba')
        albaran = Albaran.objects.get()
        self.assertEqual(self.client.get(reverse('albaran_ver', args=[albaran.pk])).status_code, 200)
        self.client.logout()
        self.assertEqual(self.client.get(reverse('albaran_ver', args=[albaran.pk])).status_code, 302)


class VariosALaVez(PruebaBase):
    PDF = b'%PDF-1.4 prueba'

    def subir(self, *archivos, tipo='ALB', descripcion=''):
        self.client.force_login(self.oficial)
        return self.client.post(reverse('detalle_proyecto', args=[self.obra.pk]), {
            'apunte': 'albaran', 'tipo': tipo, 'descripcion': descripcion,
            'archivo': [SimpleUploadedFile(nombre, contenido) for nombre, contenido in archivos]}, follow=True)

    def test_el_campo_deja_elegir_varios(self):
        self.client.force_login(self.oficial)
        campo = str(self.client.get(reverse('detalle_proyecto', args=[self.obra.pk])).context['formulario_albaran']['archivo'])
        self.assertIn(' multiple', campo)

    def test_se_guardan_todos(self):
        respuesta = self.subir(('uno.pdf', self.PDF), ('dos.pdf', self.PDF), ('tres.pdf', self.PDF), descripcion='Saltoki')
        self.assertContains(respuesta, '3 archivos subidos.')
        self.assertEqual(self.obra.albaranes.filter(subido_por=self.oficial, descripcion='Saltoki', tipo='ALB').count(), 3)

    def test_los_malos_no_impiden_subir_los_buenos(self):
        respuesta = self.subir(('bueno.pdf', self.PDF), ('programa.exe', b'MZ'))
        self.assertEqual(Albaran.objects.count(), 1)
        self.assertContains(respuesta, 'No se ha subido «programa.exe»')

    def test_ninguno_vale_o_no_se_elige(self):
        self.assertContains(self.subir(('a.exe', b'MZ'), ('b.exe', b'MZ')), 'No se ha subido «b.exe»')
        self.assertContains(self.subir(), 'Elige el PDF o la foto del albarán.')
        self.assertFalse(Albaran.objects.exists())

    def test_como_mucho_veinte(self):
        respuesta = self.subir(*[(f'{n}.pdf', self.PDF) for n in range(21)])
        self.assertContains(respuesta, 'Sube como mucho 20 de una vez')
        self.assertFalse(Albaran.objects.exists())
