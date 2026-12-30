"""Almacén y Material/Precios van por páginas: con cientos de materiales, la lista entera congelaba el navegador."""
from decimal import Decimal

from django.urls import reverse

from gestion.models import Material

from .base import PruebaBase


class PaginasDeMateriales(PruebaBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        Material.objects.update(stock=0)
        Material.objects.bulk_create([
            Material(nombre=f'Pieza {n:03}', categoria=cls.tuberia.categoria, precio=2, stock=1) for n in range(120)])

    def setUp(self):
        self.client.force_login(self.oficina)

    def ver(self, lista, **datos):
        return self.client.get(reverse(lista), {'q': 'pieza', 'orden': 'nombre', **datos})

    def nombres(self, respuesta):
        return [m.nombre for m in respuesta.context['materiales']]

    def test_cada_pagina_ensena_50(self):
        for lista in ('almacen', 'lista_materiales'):
            with self.subTest(lista):
                primera, ultima = self.ver(lista), self.ver(lista, pagina=3)
                self.assertEqual(self.nombres(primera), [f'Pieza {n:03}' for n in range(50)])
                self.assertEqual(self.nombres(ultima), [f'Pieza {n:03}' for n in range(100, 120)])
                self.assertContains(primera, '120 materiales')
                self.assertContains(primera, '?q=pieza&amp;orden=nombre&amp;pagina=2')

    def test_el_valor_del_almacen_suma_todas_las_paginas(self):
        respuesta = self.ver('almacen', pagina=2)
        self.assertEqual(respuesta.context['valor']['total'], Decimal('240'))
        self.assertEqual(respuesta.context['valor']['tipos'][0]['n'], 120)

    def test_al_cambiar_un_filtro_se_vuelve_a_la_primera_pagina(self):
        respuesta = self.ver('almacen', pagina=2)
        self.assertTrue(all('pagina=' not in b['url'] for b in respuesta.context['botones_hay']))
        self.assertNotIn('pagina=', respuesta.context['url_sin_filtros'])
        respuesta = self.ver('lista_materiales', pagina=2)
        self.assertTrue(all('pagina=' not in b['url'] for b in respuesta.context['botones_clase']))

    def test_al_guardar_unidades_se_sigue_en_la_misma_pagina(self):
        url = self.ver('almacen', pagina=2).context['url_actual']
        self.assertIn('pagina=2', url)
        pieza = Material.objects.get(nombre='Pieza 060')
        self.assertRedirects(self.client.post(reverse('almacen_cambiar', args=[pieza.pk]), {'stock': '3', 'volver': url}), url)
