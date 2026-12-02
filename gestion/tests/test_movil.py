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
        for grupo in ('Trabajos', 'Gestión', 'Herramientas'):
            self.assertIn(f'<span>{grupo}</span>', barra)
        self.assertIn(reverse('lista_empleados'), barra)

    def test_operarios_trabajos_urgencia_y_calendario(self):
        # Inicio · Trabajos (obras, intervenciones y mantenimientos) · Urgencia · Calendario
        for usuario in (self.oficial, self.peon):
            barra = self.barra(usuario)
            for texto in ('Inicio', 'Trabajos', 'Urgencia', 'Calendario', 'Obras', 'Intervenciones', 'Mantenimientos'):
                self.assertIn(f'<span>{texto}</span>', barra)
            self.assertNotIn('<span>Gestión</span>', barra)
            self.assertNotIn(reverse('lista_empleados'), barra)
            # Sin vehículo a su cargo no sale la pestaña Vehículo
            self.assertNotIn('<span>Vehículo</span>', barra)

    def test_con_vehiculo_sale_su_pestana(self):
        from gestion.models import Vehiculo
        Vehiculo.objects.create(matricula='1234 ABC', modelo='Toyota Proace', responsable=self.peon)
        self.assertIn('<span>Vehículo</span>', self.barra(self.peon))
