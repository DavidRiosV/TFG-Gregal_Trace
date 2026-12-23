"""Materiales por revisar: lo que sale en un albarán y no está en el catálogo.
No se llama a la API de verdad: se sustituye la respuesta de Claude."""
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from django.core.files.base import ContentFile
from django.test import SimpleTestCase, override_settings
from django.urls import reverse

from gestion import clasificador
from gestion.lector import guardar_lineas, leer_albaran
from gestion.models import (Albaran, Categoria, Consumo, LineaAlbaran, Material, NombreAlbaran, ParRepetido,
                            PropuestaMaterial, Proyecto, Tipo, TrabajoClaude)
from .base import PruebaBase

COSTE = Decimal('0.0200')


class MedidasTests(SimpleTestCase):
    def test_medidas_compatibles(self):
        self.assertTrue(clasificador.medidas_compatibles('CELO ABRAZ. ISOF. M8 35mm', 'Abrazadera isofónica M8+M10 35'))
        self.assertTrue(clasificador.medidas_compatibles('CODO 90 25 PVC', 'Codo 25, 90 · Piscina'))
        self.assertTrue(clasificador.medidas_compatibles('COLA ARMAFLEX 1 L', 'Cola Armaflex'))
        self.assertFalse(clasificador.medidas_compatibles('CODO 90 20 PVC', 'Codo 25, 90 · Piscina'))
        # El albarán no dice la medida y el catálogo sí: no se puede dar por seguro
        self.assertFalse(clasificador.medidas_compatibles('CODO PVC', 'Codo 25, 90 · Piscina'))


@override_settings(ANTHROPIC_API_KEY='clave-falsa', ALBARANES_EN_SEGUNDO_PLANO=False, MATERIALES_CON_CLAUDE=True,
                   API_TOKEN='clave-n8n')
class RevisarBase(PruebaBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.fon, _ = Categoria.objects.get_or_create(codigo='FON', defaults={'nombre': 'Fontanería y saneamiento'})
        cls.desagues = Tipo.objects.create(nombre='Desagües PVC', categoria=cls.fon)
        cls.codo = Material.objects.create(nombre='Codo 25, 90 · Piscina', categoria=cls.fon, precio=Decimal('0'), stock=4)
        cls.otra_obra = Proyecto.objects.create(nombre='OBR26003 · Otra', tipo='OBR')

    def albaran(self, *lineas, proyecto=None, referencia='Saltoki 1'):
        albaran = Albaran(proyecto=proyecto or self.obra, subido_por=self.oficina, lectura='OK', referencia=referencia)
        albaran.archivo.save('a.pdf', ContentFile(b'%PDF'), save=True)
        for texto, cantidad, precio in lineas:
            LineaAlbaran.objects.create(albaran=albaran, texto=texto, cantidad=cantidad, precio=Decimal(str(precio)))
        return albaran

    def ficha(self, n, accion='nuevo', es='', candidatos=(), nombre='Manguito 32', **extra):
        return {'n': n, 'accion': accion, 'es': es, 'candidatos': list(candidatos), 'nombre': nombre, 'familia': 'FON',
                'tipo': 'Desagües PVC', 'unidad': 'UD', 'clase': 'ACC', 'proveedor': 'Saltoki', 'motivo': 'Motivo', **extra}

    def claude(self, *fichas):
        return mock.patch('gestion.clasificador.preguntar', return_value=({'lineas': list(fichas)}, COSTE))

    def pendientes(self):
        return LineaAlbaran.objects.filter(estado='REV', material=None)


class PrepararTests(RevisarBase):
    def test_nuevo_agrupa_las_lineas_iguales_de_varias_obras(self):
        self.albaran(('MANGUITO  32', 2, 1.5))
        self.albaran(('manguito 32', 5, 1.6), proyecto=self.otra_obra)
        with self.claude(self.ficha(1)) as claude:
            clasificador.preparar(self.pendientes())
        self.assertEqual(claude.call_count, 1)
        propuesta = PropuestaMaterial.objects.get()
        self.assertEqual(propuesta.lineas.count(), 2)
        self.assertEqual((propuesta.decision, propuesta.nombre, propuesta.categoria, propuesta.tipo),
                         ('NUE', 'Manguito 32', self.fon, self.desagues))
        # El precio es el del último albarán, no lo que diga Claude
        self.assertEqual((propuesta.precio, propuesta.proveedor), (Decimal('1.60'), 'Saltoki'))
        # No se crea ni se apunta nada solo
        self.assertFalse(Material.objects.filter(nombre='Manguito 32').exists())
        self.assertFalse(Consumo.objects.exists())

    def test_si_ya_existe_se_usa_y_solo_se_apunta_si_se_pide(self):
        self.albaran(('CODO PVC 90 25', 3, 0.8))
        with self.claude(self.ficha(1, 'existe', f'M{self.codo.pk}')):
            clasificador.preparar(self.pendientes())
        linea = LineaAlbaran.objects.get()
        self.assertEqual((linea.material, linea.estado), (self.codo, 'REV'))
        self.assertFalse(Consumo.objects.exists())
        self.assertFalse(PropuestaMaterial.objects.exists())

        self.albaran(('CODO P. 90 25', 3, 0.8))
        with self.claude(self.ficha(1, 'existe', f'M{self.codo.pk}')):
            clasificador.preparar(self.pendientes(), apuntar_seguras=True)
        self.assertEqual(Consumo.objects.get().material, self.codo)

    def test_lo_que_no_va_por_unidades_no_se_apunta_solo(self):
        self.albaran(('TUBO PPR 25 ROLLO', 1, 90))
        with self.claude(self.ficha(1, 'existe', f'M{self.tuberia.pk}')):
            clasificador.preparar(self.pendientes(), apuntar_seguras=True)
        linea = LineaAlbaran.objects.get()
        self.assertEqual((linea.material, linea.estado), (self.tuberia, 'REV'))

    def test_si_la_medida_no_cuadra_queda_dudoso_aunque_claude_este_seguro(self):
        self.albaran(('CODO PVC 90 20', 3, 0.8))
        with self.claude(self.ficha(1, 'existe', f'M{self.codo.pk}')):
            clasificador.preparar(self.pendientes(), apuntar_seguras=True)
        propuesta = PropuestaMaterial.objects.get()
        self.assertEqual(propuesta.decision, 'DUD')
        self.assertEqual(list(propuesta.candidatos.all()), [self.codo])
        self.assertIn('medida', propuesta.motivo)

    def test_respuestas_raras_no_rompen_nada(self):
        self.albaran(('A 1', 1, 1), ('B 2', 1, 1), ('C 3', 1, 1), ('D 4', 1, 1))
        with self.claude(self.ficha(1, 'existe', 'M999999'), self.ficha(2, familia='ZZZ', tipo='Nada', nombre=''),
                         self.ficha(99), self.ficha(3, 'no_material')):
            clasificador.preparar(self.pendientes())
        por_texto = {p.texto: p for p in PropuestaMaterial.objects.all()}
        self.assertEqual(set(por_texto), {'A 1', 'B 2', 'C 3'})
        self.assertEqual((por_texto['A 1'].decision, por_texto['C 3'].decision), ('DUD', 'DUD'))
        self.assertEqual((por_texto['B 2'].nombre, por_texto['B 2'].categoria_id, por_texto['B 2'].tipo), ('B 2', 'OTR', None))

    def test_el_mismo_material_nuevo_con_dos_nombres_es_una_sola_propuesta(self):
        self.albaran(('MANGUITO PVC 32', 1, 1), ('MANG. PVC D32', 1, 1))
        with self.claude(self.ficha(1), self.ficha(2, 'existe', 'L1')):
            clasificador.preparar(self.pendientes())
        self.assertEqual(PropuestaMaterial.objects.get().lineas.count(), 2)

    def test_la_misma_linea_en_otro_albaran_no_vuelve_a_preguntar(self):
        self.albaran(('MANGUITO 32', 1, 1))
        with self.claude(self.ficha(1)):
            clasificador.preparar(self.pendientes())
        self.albaran(('Manguito 32', 7, 1))
        with self.claude() as claude:
            clasificador.preparar(self.pendientes().filter(propuesta=None))
        claude.assert_not_called()
        self.assertEqual(PropuestaMaterial.objects.get().lineas.count(), 2)

    def test_lo_que_oficina_resuelve_mientras_claude_piensa_no_se_toca(self):
        self.albaran(('MANGUITO 32', 1, 1))

        def responder(*args, **kwargs):
            LineaAlbaran.objects.update(estado='DES')
            return {'lineas': [self.ficha(1)]}, COSTE
        with mock.patch('gestion.clasificador.preguntar', side_effect=responder):
            clasificador.preparar(self.pendientes())
        self.assertFalse(PropuestaMaterial.objects.exists())
        self.assertEqual(LineaAlbaran.objects.get().estado, 'DES')

    def test_al_leer_un_albaran_se_preparan_sus_lineas(self):
        albaran = self.albaran()
        datos = {'tipo_documento': 'albaran', 'proveedor': 'Saltoki', 'numero_albaran': '7', 'obra': '', 'lineas': [
            {'texto': 'CODO P. 90 25', 'referencia': '', 'cantidad': 2, 'precio_unitario': 1, 'material_id': 0},
            {'texto': 'MANGUITO 32', 'referencia': '', 'cantidad': 2, 'precio_unitario': 1, 'material_id': 0}]}
        with mock.patch('gestion.lector.preguntar_a_claude', return_value=datos), \
                self.claude(self.ficha(1, 'existe', f'M{self.codo.pk}'), self.ficha(2)):
            leer_albaran(albaran)
        self.assertEqual(Consumo.objects.get().material, self.codo)
        self.assertEqual(PropuestaMaterial.objects.get().texto, 'MANGUITO 32')
        # Si falla esta segunda parte, el albarán queda leído igual
        otro = self.albaran()
        datos['numero_albaran'] = '8'
        with mock.patch('gestion.lector.preguntar_a_claude', return_value=datos), \
                mock.patch('gestion.clasificador.preguntar', side_effect=ConnectionError), self.assertLogs('gestion', 'ERROR'):
            leer_albaran(otro)
        otro.refresh_from_db()
        self.assertEqual(otro.lectura, 'OK')
        self.assertEqual(otro.lineas.count(), 2)


class NombresRecordadosTests(RevisarBase):
    def test_recuerda_el_otro_nombre_la_proxima_vez(self):
        clasificador.aprender('CODO P. 90 25', 'R1', self.codo)
        self.assertEqual(clasificador.material_recordado('codo  p. 90 25', 'R1'), self.codo)
        self.assertEqual(clasificador.material_recordado('codo p. 90 25', ''), self.codo)
        # El mismo texto con otra referencia es otro producto
        self.assertIsNone(clasificador.material_recordado('codo p. 90 25', 'R2'))
        albaran = self.albaran()
        guardar_lineas(albaran, {'lineas': [{'texto': 'Codo P. 90 25', 'referencia': 'R1', 'cantidad': 1,
                                            'precio_unitario': 2, 'material_id': 0}]}, list(Material.objects.all()))
        self.assertEqual(Consumo.objects.get().material, self.codo)

    def test_en_metros_no_se_apunta_por_el_nombre_recordado(self):
        # «1 rollo» se apuntaría como 1 metro: queda elegido, sin apuntar
        clasificador.aprender('ROLLO PPR 25', '', self.tuberia)
        albaran = self.albaran()
        guardar_lineas(albaran, {'lineas': [{'texto': 'ROLLO PPR 25', 'referencia': '', 'cantidad': 1,
                                            'precio_unitario': 90, 'material_id': 0}]}, list(Material.objects.all()))
        linea = albaran.lineas.get()
        self.assertEqual((linea.material, linea.estado), (self.tuberia, 'REV'))

    def test_el_catalogo_que_ve_claude_lleva_los_otros_nombres(self):
        clasificador.aprender('ROLLO PPR 25', '', self.tuberia)
        self.assertIn('ROLLO PPR 25', clasificador.catalogo_texto(clasificador.catalogo()))

    def test_elegir_a_mano_en_la_obra_tambien_resuelve_el_resto(self):
        self.albaran(('CODO RARO 25', 1, 1))
        self.albaran(('CODO RARO 25', 1, 1), proyecto=self.otra_obra)
        with self.claude(self.ficha(1, 'duda')):
            clasificador.preparar(self.pendientes())
        primera, segunda = LineaAlbaran.objects.order_by('pk')
        self.client.force_login(self.oficina)
        self.client.post(reverse('linea_albaran_apuntar', args=[primera.pk]), {'material': self.codo.pk})
        segunda.refresh_from_db()
        self.assertEqual((segunda.material, segunda.estado), (self.codo, 'REV'))
        self.assertEqual(clasificador.material_recordado('CODO RARO 25', ''), self.codo)


class PaginaTests(RevisarBase):
    def setUp(self):
        self.albaran(('MANGUITO 32', 2, 1.5), ('CODO RARO 25', 4, 2))
        self.albaran(('MANGUITO 32', 5, 1.5), proyecto=self.otra_obra)
        with self.claude(self.ficha(1), self.ficha(2, 'duda', candidatos=[self.codo.pk], nombre='Codo raro 25')):
            clasificador.preparar(self.pendientes())
        self.nueva = PropuestaMaterial.objects.get(decision='NUE')
        self.dudosa = PropuestaMaterial.objects.get(decision='DUD')
        self.url = reverse('materiales_por_revisar')
        self.client.force_login(self.oficina)

    def datos_nueva(self, **cambios):
        p = f'p{self.nueva.pk}-'
        datos = {'nombre': 'Manguito 32', 'categoria': 'FON', 'tipo': self.desagues.pk, 'unidad': 'UD', 'clase': 'ACC',
                 'precio': '1.50', 'proveedor': 'Saltoki', **cambios}
        return {'propuesta': [self.nueva.pk], **{p + campo: valor for campo, valor in datos.items()}}

    def test_un_operario_no_entra_ni_cambia_nada(self):
        self.client.force_login(self.oficial)
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.client.post(reverse('propuestas_guardar'), self.datos_nueva())
        self.client.post(reverse('propuesta_resolver', args=[self.dudosa.pk]), {'eleccion': self.codo.pk})
        self.assertFalse(Material.objects.filter(nombre='Manguito 32').exists())
        self.assertEqual(self.pendientes().count(), 3)

    def test_la_pagina_ensena_dudosos_y_nuevos_con_sus_obras(self):
        respuesta = self.client.get(self.url)
        for texto in ('CODO RARO 25', 'Codo 25, 90 · Piscina', 'Manguito 32', 'OBR26001 · Prueba', 'OBR26003 · Otra', 'Dudoso'):
            self.assertContains(respuesta, texto)
        self.assertContains(self.client.get(reverse('detalle_proyecto', args=[self.obra.pk])), 'Dudoso')
        self.assertContains(self.client.get(reverse('index')), self.url)

    def test_el_inicio_avisa_y_lleva_a_cada_apartado(self):
        ParRepetido.objects.create(uno=self.codo, otro=Material.objects.create(nombre='Codo 25', categoria=self.fon, precio=0))
        self.albaran(('SIN PREPARAR', 1, 1))
        LineaAlbaran.objects.create(albaran=self.albaran(), texto='Lista', cantidad=1, precio=1, material=self.codo)
        respuesta = self.client.get(reverse('index'))
        self.assertEqual([(a['ancla'], a['total']) for a in respuesta.context['avisos_revisar']],
                         [('dudosos', 1), ('nuevos', 1), ('listas', 1), ('repetidos', 1), ('sin-preparar', 1)])
        for ancla in ('dudosos', 'nuevos', 'listas', 'repetidos', 'sin-preparar'):
            self.assertContains(respuesta, f'href="{self.url}#{ancla}"')
            self.assertContains(self.client.get(self.url), f'id="{ancla}"')

    def test_el_inicio_no_avisa_si_no_hay_nada_o_no_es_oficina(self):
        self.client.force_login(self.oficial)
        self.assertNotContains(self.client.get(reverse('index')), 'Materiales por revisar')
        self.client.force_login(self.oficina)
        LineaAlbaran.objects.all().delete()
        self.assertNotContains(self.client.get(reverse('index')), 'panel__titulo">Materiales por revisar')

    def test_aprobar_crea_el_material_y_lo_deja_listo_en_todas_las_obras(self):
        self.client.post(reverse('propuestas_guardar'), self.datos_nueva())
        material = Material.objects.get(nombre='Manguito 32')
        self.assertEqual((material.categoria, material.tipo, material.proveedor, material.precio, material.stock, material.clase),
                         (self.fon, self.desagues, 'Saltoki', Decimal('1.50'), 0, 'ACC'))
        self.assertEqual(LineaAlbaran.objects.filter(material=material, estado='REV').count(), 2)
        self.assertFalse(Consumo.objects.exists())
        self.assertEqual(clasificador.material_recordado('manguito 32', ''), material)

    def test_solo_se_guardan_los_marcados_y_los_errores_se_dicen(self):
        datos = self.datos_nueva()
        datos['propuesta'] = []
        self.client.post(reverse('propuestas_guardar'), datos)
        self.assertFalse(Material.objects.filter(nombre='Manguito 32').exists())
        respuesta = self.client.post(reverse('propuestas_guardar'), self.datos_nueva(precio='-1'), follow=True)
        self.assertContains(respuesta, 'no puede ser negativo')
        self.assertFalse(Material.objects.filter(nombre='Manguito 32').exists())

    def test_si_el_nombre_ya_existe_se_usa_ese(self):
        self.client.post(reverse('propuestas_guardar'), self.datos_nueva(nombre='codo 25, 90 · piscina'))
        self.assertEqual(LineaAlbaran.objects.filter(material=self.codo).count(), 2)

    def test_resolver_un_dudoso(self):
        url = reverse('propuesta_resolver', args=[self.dudosa.pk])
        self.client.post(url, {'eleccion': 'otro', 'otro': 'no existe'})
        self.assertEqual(self.pendientes().filter(propuesta=self.dudosa).count(), 1)
        self.client.post(url, {'eleccion': self.hora_oficial.pk})
        self.assertEqual(self.pendientes().filter(propuesta=self.dudosa).count(), 1)
        self.client.post(url, {'eleccion': 'nuevo'})
        self.dudosa.refresh_from_db()
        self.assertEqual(self.dudosa.decision, 'NUE')
        self.client.post(url, {'eleccion': 'otro', 'otro': 'codo 25, 90 · Piscina'})
        self.assertEqual(self.dudosa.lineas.get().material, self.codo)

    def test_descartar_quita_sus_lineas(self):
        self.client.post(reverse('propuesta_resolver', args=[self.nueva.pk]), {'eleccion': 'descartar'})
        self.assertEqual(LineaAlbaran.objects.filter(estado='DES').count(), 2)

    def test_apuntar_las_listas_y_decir_que_no_es_ese(self):
        self.client.post(reverse('propuestas_guardar'), self.datos_nueva())
        una, otra = LineaAlbaran.objects.filter(material__nombre='Manguito 32')
        self.assertContains(self.client.get(self.url), 'Listas para apuntar')
        self.client.post(reverse('lineas_apuntar'), {'linea': [una.pk]})
        # Dos veces seguidas no lo apunta dos veces
        self.client.post(reverse('lineas_apuntar'), {'linea': [una.pk]})
        consumo = Consumo.objects.get()
        self.assertEqual((consumo.proyecto, consumo.cantidad, consumo.precio_unitario), (self.obra, Decimal('2'), Decimal('1.50')))
        self.client.post(reverse('linea_no_es', args=[otra.pk]))
        otra.refresh_from_db()
        self.assertEqual((otra.material, otra.propuesta.decision), (None, 'DUD'))
        self.assertIsNone(clasificador.material_recordado('MANGUITO 32', ''))

    def test_preparar_unas_pocas_y_ver_lo_que_ha_costado(self):
        self.albaran(('X 1', 1, 1), ('Y 2', 1, 1))
        with self.claude(self.ficha(1, nombre='Equis 1')) as claude:
            self.client.post(reverse('preparar_materiales'), {'limite': '1'})
        self.assertEqual(claude.call_count, 1)
        trabajo = TrabajoClaude.objects.get()
        self.assertEqual((trabajo.estado, trabajo.lineas, trabajo.coste), ('OK', 1, COSTE))
        self.assertContains(self.client.get(self.url), '0,02')
        self.assertEqual(self.pendientes().filter(propuesta=None).count(), 1)

    def test_no_se_lanza_dos_veces_a_la_vez(self):
        self.albaran(('X 1', 1, 1))
        TrabajoClaude.objects.create(tipo='PRE')
        with self.claude() as claude:
            self.client.post(reverse('preparar_materiales'))
        claude.assert_not_called()

    def test_si_falla_se_dice_y_queda_libre(self):
        self.albaran(('X 1', 1, 1))
        with mock.patch('gestion.clasificador.preguntar', side_effect=ConnectionError), self.assertLogs('gestion', 'ERROR'):
            self.client.post(reverse('preparar_materiales'))
        self.assertEqual(TrabajoClaude.objects.get().estado, 'ERR')
        self.assertContains(self.client.get(self.url), 'No se ha podido terminar')


class RepetidosTests(RevisarBase):
    def setUp(self):
        self.doble = Material.objects.create(nombre='Codo piscina 90º D25', categoria=self.fon, precio=Decimal('1.20'),
                                             stock=3, proveedor='Saltoki')
        self.client.force_login(self.oficina)

    def buscar(self):
        grupos = {'grupos': [{'ids': [self.codo.pk, self.doble.pk, 999999], 'motivo': 'Misma pieza'}]}
        with mock.patch('gestion.clasificador.preguntar', return_value=(grupos, COSTE)):
            self.client.post(reverse('buscar_repetidos'))

    def test_unir_pasa_los_apuntes_y_el_stock(self):
        self.buscar()
        par = ParRepetido.objects.get()
        self.assertContains(self.client.get(reverse('materiales_por_revisar')), 'Misma pieza')
        self.assertEqual(Material.objects.filter(pk__in=[self.codo.pk, self.doble.pk]).count(), 2)
        consumo = Consumo.objects.create(proyecto=self.obra, material=self.doble, trabajador=self.oficina, cantidad=2,
                                         precio_unitario=Decimal('1.10'))
        clasificador.aprender('CODO SALTOKI 25', '', self.doble)
        self.client.post(reverse('repetido_resolver', args=[par.pk]), {'queda': self.codo.pk})
        self.codo.refresh_from_db()
        consumo.refresh_from_db()
        self.assertFalse(Material.objects.filter(pk=self.doble.pk).exists())
        self.assertEqual((consumo.material, consumo.precio_unitario), (self.codo, Decimal('1.10')))
        # Se completa lo que le faltaba y se recuerdan los dos nombres
        self.assertEqual((self.codo.stock, self.codo.precio, self.codo.proveedor), (Decimal('7'), Decimal('1.20'), 'Saltoki'))
        self.assertEqual(clasificador.material_recordado('Codo piscina 90º D25', ''), self.codo)
        self.assertEqual(clasificador.material_recordado('CODO SALTOKI 25', ''), self.codo)

    def test_no_son_el_mismo_y_no_vuelve_a_salir(self):
        self.buscar()
        self.client.post(reverse('repetido_resolver', args=[ParRepetido.objects.get().pk]), {'queda': 'no'})
        self.buscar()
        self.assertEqual(ParRepetido.objects.filter(descartado=False).count(), 0)
        self.assertTrue(Material.objects.filter(pk=self.doble.pk).exists())

    def test_con_distinta_unidad_no_se_unen(self):
        self.buscar()
        Material.objects.filter(pk=self.doble.pk).update(unidad='M')
        self.client.post(reverse('repetido_resolver', args=[ParRepetido.objects.get().pk]), {'queda': self.codo.pk})
        self.assertTrue(Material.objects.filter(pk=self.doble.pk).exists())

    def test_un_operario_no_puede_unir(self):
        self.buscar()
        self.client.force_login(self.oficial)
        self.client.post(reverse('repetido_resolver', args=[ParRepetido.objects.get().pk]), {'queda': self.codo.pk})
        self.assertTrue(Material.objects.filter(pk=self.doble.pk).exists())


class AvisoTests(RevisarBase):
    """n8n pregunta cada hora si hay dudosos nuevos, manda un solo correo y lo confirma."""

    def pedir(self, datos=None, clave='clave-n8n'):
        return self.client.post(reverse('api_materiales_dudosos'), datos or {}, content_type='application/json',
                                HTTP_AUTHORIZATION=f'Bearer {clave}')

    def test_avisa_una_sola_vez_de_los_dudosos(self):
        self.assertEqual(self.pedir(clave='mala').status_code, 401)
        self.albaran(('MANGUITO 32', 2, 1.5), ('CODO RARO 25', 4, 2))
        with self.claude(self.ficha(1), self.ficha(2, 'duda', candidatos=[self.codo.pk])):
            clasificador.preparar(self.pendientes())
        datos = self.pedir().json()
        self.assertEqual((datos['dudosos'], datos['nuevos']), (1, 1))
        self.assertEqual(datos['materiales'][0]['texto'], 'CODO RARO 25')
        self.assertEqual(datos['materiales'][0]['obras'], ['OBR26001 · Prueba'])
        # Si el correo no llega a salir, se vuelve a dar
        self.assertEqual(self.pedir().json()['dudosos'], 1)
        self.assertEqual(self.pedir({'avisados': datos['ids']}).json(), {'avisados': 1})
        self.assertEqual(self.pedir().json()['dudosos'], 0)
        self.assertEqual(self.pedir({'avisados': 'x'}).status_code, 400)


class CosteTests(SimpleTestCase):
    def test_coste_con_cache(self):
        uso = SimpleNamespace(input_tokens=1000, output_tokens=2000, cache_read_input_tokens=10000, cache_creation_input_tokens=0)
        self.assertEqual(clasificador.coste('claude-opus-5-5', uso), Decimal('0.0460'))
        self.assertIsNone(clasificador.coste('otro-modelo', uso))


class NombreAlbaranTests(RevisarBase):
    def test_cambiar_de_opinion_se_queda_con_lo_ultimo(self):
        clasificador.aprender('X 25', '', self.tuberia)
        clasificador.aprender('X 25', '', self.codo)
        self.assertEqual(NombreAlbaran.objects.get().material, self.codo)
