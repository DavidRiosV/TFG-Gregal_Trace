"""Barra inferior del móvil: Oficina tiene los grupos de la web; oficiales y peones, accesos directos."""
from django.urls import reverse

from .base import PruebaBase


class BarraMovil(PruebaBase):
    def barra(self, usuario):
        self.client.force_login(usuario)
        html = self.client.get(reverse('index')).content.decode()
        return html[html.index('<nav class="pestanas'):]

    def test_oficina_tiene_grupos(self):
        barra = self.barra(self.oficina)
        for grupo in ('Trabajos', 'Materiales', 'Dinero', 'Empresa'):
            self.assertIn(f'<span>{grupo}</span>', barra)
        self.assertIn(reverse('lista_empleados'), barra)
        self.assertIn('<span>Vehículos</span>', barra)

    def test_operarios_trabajos_vehiculo_y_calendario(self):
        # Inicio · Trabajos (obras, intervenciones, mantenimientos y urgencias) · Almacén · Vehículo · Calendario
        for usuario in (self.oficial, self.peon):
            barra = self.barra(usuario)
            for texto in ('Inicio', 'Trabajos', 'Urgencias', 'Vehículo', 'Calendario', 'Obras', 'Intervenciones', 'Mantenimientos'):
                self.assertIn(f'<span>{texto}</span>', barra)
            self.assertNotIn('<span>Dinero</span>', barra)
            self.assertNotIn(reverse('lista_empleados'), barra)

    def test_vehiculo_sin_ninguno_a_su_cargo(self):
        self.client.force_login(self.peon)
        self.assertContains(self.client.get(reverse('lista_vehiculos')), 'No tienes ningún vehículo a tu cargo.')

    def test_sin_boton_de_nueva_urgencia_pero_se_pueden_crear(self):
        for usuario in (self.oficina, self.oficial):
            self.client.force_login(usuario)
            self.assertNotContains(self.client.get(reverse('index')), 'Nueva urgencia')
            self.assertContains(self.client.get(reverse('urgencias')), 'Crear urgencia')
