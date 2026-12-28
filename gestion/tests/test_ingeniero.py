"""Rol Ingeniero: los permisos de Oficina, pero diferenciado."""
from django.urls import reverse

from gestion.models import Oficina, Operario, Usuario

from .base import PruebaBase


class RolIngeniero(PruebaBase):
    def setUp(self):
        self.client.force_login(self.oficina)

    def datos(self, **cambios):
        return {'first_name': 'Laura', 'last_name': 'Vidal', 'username': 'laura', 'email': '', 'telefono': '',
                'rol': Usuario.INGENIERO, 'is_active': 'on', 'password1': self.CLAVE, 'password2': self.CLAVE, **cambios}

    def crear(self):
        self.client.post(reverse('empleado_crear'), self.datos())
        return Usuario.objects.get(username='laura')

    def test_tiene_los_permisos_de_oficina(self):
        laura = self.crear()
        self.assertEqual(laura.get_rol_display(), 'Ingeniero')
        self.assertEqual(laura.get_all_permissions(), self.oficina.get_all_permissions())
        self.assertTrue(Oficina.objects.filter(usuario=laura).exists())
        self.assertFalse(Operario.objects.filter(usuario=laura).exists())
        self.assertFalse(laura.es_operario())

    def test_sale_con_oficina_y_no_con_los_de_obra(self):
        self.crear()
        respuesta = self.client.get(reverse('empleados_oficina'))
        self.assertContains(respuesta, 'laura')
        self.assertContains(respuesta, 'rol--5')
        self.assertNotContains(self.client.get(reverse('lista_empleados')), 'laura')

    def test_pasar_de_oficial_a_ingeniero_cambia_los_permisos(self):
        self.client.post(reverse('empleado_editar', args=[self.oficial.pk]),
                         self.datos(username='pablo', first_name='Pablo', password1='', password2=''))
        pablo = Usuario.objects.get(pk=self.oficial.pk)
        self.assertEqual([g.name for g in pablo.groups.all()], ['Oficina'])

    def test_uno_mismo_no_puede_pasar_a_oficial(self):
        laura = self.crear()
        self.client.force_login(laura)
        self.client.post(reverse('empleado_editar', args=[laura.pk]), self.datos(rol=Usuario.OFICIAL, password1='', password2=''))
        laura.refresh_from_db()
        self.assertEqual(laura.rol, Usuario.INGENIERO)
