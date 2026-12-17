"""Apartado Empleados: alta, edición y baja de oficiales, peones y gente de oficina."""
from django.contrib.auth.models import Group
from django.urls import NoReverseMatch, reverse

from gestion.models import Usuario

from .base import PruebaBase


class Empleados(PruebaBase):
    DATOS = {'rol': Usuario.PEON, 'first_name': 'Xisco', 'last_name': 'Mas', 'username': 'xisco',
             'email': '', 'password1': 'Gregal-Prueba-26', 'password2': 'Gregal-Prueba-26', 'is_active': 'on'}

    def setUp(self):
        self.client.force_login(self.oficina)

    def test_dar_de_alta(self):
        self.client.post(reverse('empleado_crear'), self.DATOS)
        xisco = Usuario.objects.get(username='xisco')
        self.assertEqual(xisco.rol, Usuario.PEON)
        self.assertTrue(xisco.check_password('Gregal-Prueba-26'))
        self.assertTrue(xisco.groups.filter(name='Operarios').exists())

    def test_las_contrasenas_tienen_que_coincidir(self):
        respuesta = self.client.post(reverse('empleado_crear'), {**self.DATOS, 'password2': 'otra'})
        self.assertContains(respuesta, 'no coinciden')
        self.assertFalse(Usuario.objects.filter(username='xisco').exists())

    def test_crear_cuenta_de_oficina(self):
        self.client.post(reverse('empleado_crear'), {**self.DATOS, 'rol': Usuario.OFICINA})
        xisco = Usuario.objects.get(username='xisco')
        self.assertTrue(xisco.groups.filter(name='Oficina').exists())
        self.assertFalse(xisco.groups.filter(name='Operarios').exists())
        self.assertTrue(hasattr(xisco, 'oficina'))

    def test_cambiar_de_rol_cambia_el_grupo(self):
        self.client.post(reverse('empleado_editar', args=[self.peon.pk]), {
            **self.DATOS, 'username': 'toni', 'rol': Usuario.OFICINA, 'password1': '', 'password2': '',
        })
        grupos = set(self.peon.groups.values_list('name', flat=True))
        self.assertEqual(grupos, {'Oficina'})

    def test_sin_grupos_no_se_queda_a_medias(self):
        # transaction.atomic: si falta el grupo no se guarda ni el usuario
        Group.objects.filter(name='Operarios').delete()
        respuesta = self.client.post(reverse('empleado_crear'), self.DATOS, follow=True)
        self.assertContains(respuesta, 'faltan los grupos')
        self.assertFalse(Usuario.objects.filter(username='xisco').exists())

    def test_editar_sin_cambiar_la_contrasena(self):
        self.client.post(reverse('empleado_editar', args=[self.peon.pk]), {
            **self.DATOS, 'username': 'toni', 'rol': Usuario.OFICIAL, 'password1': '', 'password2': '',
        })
        self.peon.refresh_from_db()
        self.assertEqual(self.peon.rol, Usuario.OFICIAL)
        self.assertTrue(self.peon.check_password(self.CLAVE))

    def test_oficina_se_edita_desde_aqui(self):
        self.assertEqual(self.client.get(reverse('empleado_editar', args=[self.oficina.pk])).status_code, 200)

    def test_el_administrador_no_se_toca(self):
        admin = Usuario.objects.create_superuser('admin', password=self.CLAVE)
        self.assertEqual(self.client.get(reverse('empleado_editar', args=[admin.pk])).status_code, 404)

    def test_no_puedes_quitarte_el_acceso_ni_el_rol(self):
        datos = {**self.DATOS, 'username': 'marta', 'first_name': 'Marta', 'password1': '', 'password2': ''}
        self.client.post(reverse('empleado_editar', args=[self.oficina.pk]), {**datos, 'rol': Usuario.OFICINA, 'is_active': ''})
        self.client.post(reverse('empleado_editar', args=[self.oficina.pk]), {**datos, 'rol': Usuario.PEON})
        self.oficina.refresh_from_db()
        self.assertTrue(self.oficina.is_active)
        self.assertEqual(self.oficina.rol, Usuario.OFICINA)

    def test_cambiar_tu_contrasena_no_cierra_la_sesion(self):
        self.client.post(reverse('empleado_editar', args=[self.oficina.pk]), {
            **self.DATOS, 'username': 'marta', 'first_name': 'Marta', 'rol': Usuario.OFICINA,
            'password1': 'Otra-Clave-2026', 'password2': 'Otra-Clave-2026'})
        self.assertEqual(self.client.get(reverse('lista_empleados')).status_code, 200)

    def test_no_puedes_borrarte(self):
        self.client.post(reverse('empleado_eliminar', args=[self.oficina.pk]))
        self.assertTrue(Usuario.objects.filter(pk=self.oficina.pk).exists())

    def test_ya_no_hay_registro_publico(self):
        self.client.logout()
        with self.assertRaises(NoReverseMatch):
            reverse('registrar_usuario')
        self.assertNotContains(self.client.get(reverse('login')), 'Crea tu cuenta')

    def test_borrar_sin_apuntes(self):
        self.client.post(reverse('empleado_eliminar', args=[self.peon.pk]))
        self.assertFalse(Usuario.objects.filter(pk=self.peon.pk).exists())
