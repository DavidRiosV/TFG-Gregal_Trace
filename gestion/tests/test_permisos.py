"""Quién puede entrar en cada página."""
from django.urls import reverse

from .base import PruebaBase


class AccesoSinSesion(PruebaBase):
    def test_sin_sesion_va_al_login(self):
        # Ninguna página de la aplicación se ve sin iniciar sesión
        for nombre in ['index', 'lista_citas', 'lista_materiales', 'lista_empleados']:
            respuesta = self.client.get(reverse(nombre))
            self.assertEqual(respuesta.status_code, 302, nombre)
            self.assertIn('/accounts/login/', respuesta.url)

    def test_el_login_se_ve(self):
        self.assertEqual(self.client.get('/accounts/login/').status_code, 200)


class PaginasDeOficina(PruebaBase):
    PAGINAS = ['lista_materiales', 'precios_horas', 'lista_empleados', 'empleados_oficina',
               'lista_citas', 'lista_albaranes', 'lista_categorias', 'lista_tipos']

    def test_oficina_entra(self):
        self.client.force_login(self.oficina)
        for nombre in self.PAGINAS:
            self.assertEqual(self.client.get(reverse(nombre)).status_code, 200, nombre)

    def test_operarios_no_entran(self):
        # Un oficial o un peón vuelve al inicio de sesión (no tiene el permiso)
        for usuario in (self.oficial, self.peon):
            self.client.force_login(usuario)
            for nombre in self.PAGINAS:
                self.assertEqual(self.client.get(reverse(nombre)).status_code, 302, f'{usuario} {nombre}')

    def test_operario_va_al_inicio_con_aviso(self):
        # Ya ha iniciado sesión: no se le enseña el login como si se le hubiera cerrado la sesión
        self.client.force_login(self.peon)
        respuesta = self.client.get(reverse('lista_materiales'), follow=True)
        self.assertEqual(respuesta.redirect_chain[-1][0], reverse('index'))
        self.assertContains(respuesta, 'solo para Oficina')


class CatalogoDeHoras(PruebaBase):
    def test_las_horas_no_se_borran(self):
        self.client.force_login(self.oficina)
        self.client.post(reverse('material_eliminar', args=[self.hora_peon.pk]))
        self.assertTrue(type(self.hora_peon).objects.filter(pk=self.hora_peon.pk).exists())


class MenuDeOficina(PruebaBase):
    def test_precios_horas_solo_se_abre_desde_materiales(self):
        self.client.force_login(self.oficina)
        # Ni en el menú de ordenador ni en el del móvil (los dos van en todas las páginas)
        self.assertNotContains(self.client.get(reverse('index')), reverse('precios_horas'))
        self.assertContains(self.client.get(reverse('lista_materiales')), f'href="{reverse("precios_horas")}"', count=1)


class PaginasDeTodos(PruebaBase):
    def test_inicio_y_proyecto(self):
        for usuario in (self.oficina, self.oficial, self.peon):
            self.client.force_login(usuario)
            self.assertEqual(self.client.get(reverse('index')).status_code, 200)
            self.assertEqual(self.client.get(reverse('detalle_proyecto', args=[self.obra.pk])).status_code, 200)
            self.assertEqual(self.client.get(reverse('lista_proyectos', args=['obras'])).status_code, 200)


class NuevoTrabajo(PruebaBase):
    def test_el_tipo_sale_del_listado_y_empieza_en_proceso(self):
        from gestion.models import Proyecto
        self.client.force_login(self.oficina)
        # Aunque se envíe otro tipo o «Terminado», se crea como obra en proceso
        self.client.post(reverse('proyecto_crear', args=['obras']), {
            'nombre': 'OBR26099 · Nueva', 'cliente': 'Pep', 'tipo': 'MAN', 'estado': 'TER',
            'fecha_inicio': '2026-12-01', 'descripcion': ''})
        nueva = Proyecto.objects.get(nombre='OBR26099 · Nueva')
        self.assertEqual((nueva.tipo, nueva.estado, nueva.fecha_fin), ('OBR', 'PRO', None))
        self.assertNotContains(self.client.get(reverse('proyecto_crear', args=['obras'])), 'name="estado"')
