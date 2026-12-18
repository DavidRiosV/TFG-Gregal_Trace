from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.contrib.staticfiles import finders
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse


class PruebasBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('loaddata', 'grupos', verbosity=0)
        Usuario = get_user_model()
        cls.oficina = Usuario.objects.create_user('ofi', password='ClaveLarga123!', rol=Usuario.OFICINA)
        cls.oficina.groups.add(Group.objects.get(name='Oficina'))
        cls.oficial = Usuario.objects.create_user('ofic', password='ClaveLarga123!', rol=Usuario.OFICIAL)
        cls.oficial.groups.add(Group.objects.get(name='Operarios'))


class PresupuestosTests(PruebasBase):
    def test_oficina_ve_el_presupuestador(self):
        self.client.force_login(self.oficina)
        r = self.client.get(reverse('presupuestos'))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'presupuestos/pdf.min.js')
        self.assertContains(r, 'js/presupuestos.js')

    def test_un_oficial_no_entra(self):
        self.client.force_login(self.oficial)
        r = self.client.get(reverse('presupuestos'))
        self.assertNotEqual(r.status_code, 200)

    def test_sin_sesion_va_al_login(self):
        r = self.client.get(reverse('presupuestos'))
        self.assertEqual(r.status_code, 302)

    def test_estan_las_librerias_y_el_logo(self):
        for ruta in ('presupuestos/pdf-lib.min.js', 'presupuestos/pdf.min.js',
                     'presupuestos/pdf.worker.min.js', 'presupuestos/logo-portada.jpg', 'js/presupuestos.js'):
            self.assertIsNotNone(finders.find(ruta), ruta)


class CambiarContrasenaTests(PruebasBase):
    def test_cualquier_usuario_la_cambia_y_sigue_dentro(self):
        self.client.force_login(self.oficial)
        r = self.client.post(reverse('cambiar_contrasena'), {
            'old_password': 'ClaveLarga123!', 'new_password1': 'OtraClave2026x', 'new_password2': 'OtraClave2026x'})
        self.assertRedirects(r, reverse('index'))
        self.oficial.refresh_from_db()
        self.assertTrue(self.oficial.check_password('OtraClave2026x'))
        self.assertEqual(self.client.get(reverse('index')).status_code, 200)

    def test_con_la_actual_mal_no_cambia(self):
        self.client.force_login(self.oficial)
        r = self.client.post(reverse('cambiar_contrasena'), {
            'old_password': 'mal', 'new_password1': 'OtraClave2026x', 'new_password2': 'OtraClave2026x'})
        self.assertEqual(r.status_code, 200)
        self.oficial.refresh_from_db()
        self.assertTrue(self.oficial.check_password('ClaveLarga123!'))

    def test_la_nueva_corta_no_vale(self):
        self.client.force_login(self.oficial)
        r = self.client.post(reverse('cambiar_contrasena'), {
            'old_password': 'ClaveLarga123!', 'new_password1': 'Corta1!', 'new_password2': 'Corta1!'})
        self.assertEqual(r.status_code, 200)
        self.oficial.refresh_from_db()
        self.assertTrue(self.oficial.check_password('ClaveLarga123!'))

    def test_sin_sesion_va_al_login(self):
        self.assertEqual(self.client.get(reverse('cambiar_contrasena')).status_code, 302)
