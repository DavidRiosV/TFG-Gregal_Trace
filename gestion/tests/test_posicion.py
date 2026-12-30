"""La página no pierde su sitio: al guardar o borrar se vuelve a la lista con sus filtros."""
from django.urls import reverse

from gestion.models import Contacto, Material

from .base import PruebaBase


class PruebasVolverA(PruebaBase):
    def setUp(self):
        self.client.force_login(self.oficina)
        self.material = self.tuberia
        self.lista = reverse('lista_materiales') + '?q=codo&orden=precio&pagina=3'

    def borrar(self, *direcciones):
        return self.client.post(reverse('material_eliminar', args=[self.material.pk]), {'volver_a': direcciones})

    def test_vuelve_a_la_lista_con_sus_filtros(self):
        self.assertRedirects(self.borrar('/obras/', self.lista), self.lista, fetch_redirect_response=False)

    def test_sin_javascript_va_a_la_lista_de_siempre(self):
        destino = reverse('lista_materiales') + f'?categoria={self.material.categoria_id}'
        self.assertRedirects(self.borrar(), destino, fetch_redirect_response=False)

    def test_no_se_va_a_otra_pagina_ni_a_otra_web(self):
        destino = reverse('lista_materiales') + f'?categoria={self.material.categoria_id}'
        ruta = reverse('lista_materiales')
        for url in ('/obras/', 'https://malo.example' + ruta, '//malo.example' + ruta, 'javascript:alert(1)'):
            with self.subTest(url=url):
                self.material = Material.objects.create(nombre='Codo', precio=1, categoria=self.tuberia.categoria)
                self.assertRedirects(self.borrar(url), destino, fetch_redirect_response=False)

    def test_conserva_la_pestana_del_destino(self):
        contacto = Contacto.objects.create(nombre='Cliente de prueba', tipo=Contacto.CLIENTE)
        lista = reverse('contactos', args=['clientes'])
        respuesta = self.client.post(reverse('contacto_eliminar', args=[contacto.pk]), {'volver_a': [lista + '?q=prueba#otra']})
        self.assertRedirects(respuesta, lista + '?q=prueba', fetch_redirect_response=False)

    def test_la_pagina_lleva_posicion_js(self):
        self.assertContains(self.client.get(reverse('index')), 'js/posicion.js')
