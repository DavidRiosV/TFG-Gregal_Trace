"""Lectura automática de albaranes: lo que devuelve Claude se apunta o queda por revisar.
No se llama a la API de verdad: se sustituye la respuesta de Claude."""
from decimal import Decimal
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse

from gestion.lector import NoSePuedeLeer, leer_albaran
from gestion.models import Albaran, Consumo, LineaAlbaran, Material, Proyecto
from .base import PruebaBase

PDF = b'%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF'


@override_settings(ANTHROPIC_API_KEY='clave-falsa', ALBARANES_EN_SEGUNDO_PLANO=False)
class PruebasLector(PruebaBase):

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.termo = Material.objects.create(nombre='Termo eléctrico 80 l', categoria=cls.tuberia.categoria,
                                            unidad='UD', precio=Decimal('180.00'))

    def respuesta(self, *lineas, tipo='albaran', obra='', numero='4512'):
        return {'tipo_documento': tipo, 'proveedor': 'Saltoki', 'numero_albaran': numero, 'obra': obra,
                'lineas': list(lineas)}

    def linea(self, texto, cantidad, material_id=0, precio=0):
        return {'texto': texto, 'referencia': '', 'cantidad': cantidad, 'precio_unitario': precio, 'material_id': material_id}

    def subir(self, usuario=None, nombre='alb.pdf', tipo='ALB'):
        self.client.force_login(usuario or self.oficial)
        return self.client.post(reverse('detalle_proyecto', args=[self.obra.pk]), {
            'apunte': 'albaran', 'tipo': tipo, 'descripcion': '',
            'archivo': SimpleUploadedFile(nombre, PDF, content_type='application/pdf')}, follow=True)

    def test_al_subir_apunta_lo_reconocido_y_deja_el_resto_por_revisar(self):
        datos = self.respuesta(self.linea('TUBO PPR 25', 30, self.tuberia.pk, 2.1),
                               self.linea('MANGUITO RARO 3/4', 4),
                               self.linea('Material que no existe', 2, 999999),
                               self.linea('Línea vacía', 0, self.termo.pk))
        with mock.patch('gestion.lector.preguntar_a_claude', return_value=datos):
            respuesta = self.subir()
        self.assertContains(respuesta, 'Se está leyendo para apuntar su material')
        albaran = Albaran.objects.get()
        self.assertEqual(albaran.lectura, 'OK')
        self.assertEqual(albaran.descripcion, 'Saltoki 4512')
        apuntada, revisar, inexistente = albaran.lineas.all()
        self.assertEqual(apuntada.estado, 'APU')
        consumo = apuntada.consumo
        self.assertEqual((consumo.proyecto, consumo.material, consumo.cantidad), (self.obra, self.tuberia, Decimal('30')))
        # Precio del albarán
        self.assertEqual(consumo.precio_unitario, Decimal('2.10'))
        self.assertEqual(apuntada.precio, Decimal('2.10'))
        self.assertEqual(albaran.referencia, 'Saltoki 4512')
        self.assertEqual(consumo.trabajador, self.oficial)
        self.assertEqual((revisar.estado, inexistente.estado), ('REV', 'REV'))
        self.assertEqual(Consumo.objects.count(), 1)

    def test_varios_a_la_vez_se_leen_todos_y_el_repetido_no_se_apunta(self):
        uno = self.respuesta(self.linea('TUBO PPR 25', 30, self.tuberia.pk, 2.1), numero='1')
        dos = self.respuesta(self.linea('TUBO PPR 25', 5, self.tuberia.pk, 2.1), numero='2')
        self.client.force_login(self.oficial)
        with mock.patch('gestion.lector.preguntar_a_claude', side_effect=[uno, dos, uno]):
            respuesta = self.client.post(reverse('detalle_proyecto', args=[self.obra.pk]), {
                'apunte': 'albaran', 'tipo': 'ALB', 'descripcion': '',
                'archivo': [SimpleUploadedFile(f'{n}.pdf', PDF, content_type='application/pdf') for n in range(3)]}, follow=True)
        self.assertContains(respuesta, '3 archivos subidos. Se están leyendo')
        self.assertEqual(sorted(Consumo.objects.values_list('cantidad', flat=True)), [Decimal('5'), Decimal('30')])
        self.assertEqual(Albaran.objects.filter(lectura_nota__contains='ya estaba subido').count(), 1)

    def test_las_fotos_de_la_obra_no_se_leen(self):
        with mock.patch('gestion.lector.preguntar_a_claude') as claude:
            self.subir(tipo='FOT')
        claude.assert_not_called()
        self.assertEqual(Albaran.objects.get().lectura, '')

    @override_settings(ANTHROPIC_API_KEY='')
    def test_sin_clave_no_se_lee(self):
        with mock.patch('gestion.lector.preguntar_a_claude') as claude:
            self.subir()
        claude.assert_not_called()

    def test_si_falla_queda_marcado_y_no_apunta(self):
        with mock.patch('gestion.lector.preguntar_a_claude', side_effect=NoSePuedeLeer('Archivo raro.')):
            self.subir()
        albaran = Albaran.objects.get()
        self.assertEqual((albaran.lectura, albaran.lectura_nota), ('ERR', 'Archivo raro.'))
        with mock.patch('gestion.lector.preguntar_a_claude', side_effect=ConnectionError):
            leer_albaran(albaran)
        albaran.refresh_from_db()
        self.assertIn('conexión', albaran.lectura_nota)
        self.assertFalse(Consumo.objects.exists())

    def test_heic_no_se_puede_leer(self):
        self.client.force_login(self.oficial)
        with mock.patch('gestion.forms.AlbaranForm.clean_archivo', lambda f: f.cleaned_data['archivo']):
            self.subir(nombre='foto.heic')
        self.assertIn('HEIC', Albaran.objects.get().lectura_nota)

    def test_oficina_apunta_o_descarta_las_lineas_por_revisar(self):
        datos = self.respuesta(self.linea('TERMO 80L', 1), self.linea('PORTES', 1))
        with mock.patch('gestion.lector.preguntar_a_claude', return_value=datos):
            self.subir()
        termo, portes = LineaAlbaran.objects.all()

        # Un operario no puede
        self.client.force_login(self.oficial)
        self.client.post(reverse('linea_albaran_apuntar', args=[termo.pk]), {'material': self.termo.pk})
        termo.refresh_from_db()
        self.assertEqual(termo.estado, 'REV')

        self.client.force_login(self.oficina)
        respuesta = self.client.get(reverse('detalle_proyecto', args=[self.obra.pk]))
        self.assertContains(respuesta, 'Elige el material…')
        self.assertContains(respuesta, 'Termo eléctrico 80 l')
        # No se puede elegir una hora como material
        self.client.post(reverse('linea_albaran_apuntar', args=[termo.pk]), {'material': self.hora_oficial.pk})
        termo.refresh_from_db()
        self.assertEqual(termo.estado, 'REV')

        self.client.post(reverse('linea_albaran_apuntar', args=[termo.pk]), {'material': self.termo.pk})
        self.client.post(reverse('linea_albaran_descartar', args=[portes.pk]))
        termo.refresh_from_db()
        portes.refresh_from_db()
        self.assertEqual((termo.estado, portes.estado), ('APU', 'DES'))
        # El albarán no traía precio: el del catálogo
        self.assertEqual(termo.consumo.precio_unitario, Decimal('180.00'))
        self.assertFalse(Consumo.objects.filter(material__nombre='PORTES').exists())

    def test_el_catalogo_sale_una_sola_vez_aunque_haya_varias_lineas(self):
        datos = self.respuesta(self.linea('TERMO 80L', 1), self.linea('PORTES', 1), self.linea('CODO RARO', 3))
        with mock.patch('gestion.lector.preguntar_a_claude', return_value=datos):
            self.subir()
        self.client.force_login(self.oficina)
        respuesta = self.client.get(reverse('detalle_proyecto', args=[self.obra.pk]))
        self.assertContains(respuesta, 'data-catalogo', count=3)
        self.assertContains(respuesta, f'<option value="{self.termo.pk}">', count=1)
        self.assertContains(respuesta, 'js/lineas_albaran.js')

    def test_guardar_en_el_catalogo_y_reconocerlo_la_proxima_vez(self):
        datos = self.respuesta(self.linea('VALVULA  ESFERA 1"', 2, precio=7.5))
        with mock.patch('gestion.lector.preguntar_a_claude', return_value=datos):
            self.subir()
        linea = LineaAlbaran.objects.get()
        # Un operario no puede crear materiales
        self.client.force_login(self.oficial)
        self.client.post(reverse('linea_albaran_crear_material', args=[linea.pk]))
        self.assertFalse(Material.objects.filter(nombre__iexact='VALVULA ESFERA 1"').exists())

        self.client.force_login(self.oficina)
        self.assertContains(self.client.get(reverse('detalle_proyecto', args=[self.obra.pk])), 'Añadir a Materiales')
        self.client.post(reverse('linea_albaran_crear_material', args=[linea.pk]))
        material = Material.objects.get(nombre='VALVULA ESFERA 1"')
        self.assertEqual((material.precio, material.categoria_id, material.unidad), (Decimal('7.50'), 'OTR', 'UD'))
        # Solo el material: la cantidad del albarán no va ni al almacén ni a la obra
        self.assertEqual(material.stock, 0)
        self.assertFalse(Consumo.objects.exists())
        linea.refresh_from_db()
        self.assertEqual((linea.estado, linea.material, linea.consumo), ('REV', material, None))

        # Otro albarán con la misma línea: se apunta solo aunque Claude no elija el material
        datos = self.respuesta(self.linea('Valvula esfera 1"', 3, precio=7.2), numero='4513')
        with mock.patch('gestion.lector.preguntar_a_claude', return_value=datos):
            self.subir()
        nueva = LineaAlbaran.objects.exclude(pk=linea.pk).get()
        self.assertEqual((nueva.estado, nueva.material), ('APU', material))
        self.assertEqual(Material.objects.filter(nombre__iexact='VALVULA ESFERA 1"').count(), 1)

    def pedir(self, vista, linea, **datos):
        # Como lo pide lineas_albaran.js
        return self.client.post(reverse(vista, args=[linea.pk]), datos, headers={'X-Requested-With': 'fetch'})

    def test_guardar_en_materiales_sin_recargar(self):
        datos = self.respuesta(self.linea('CODO 90 LATON', 100, precio=1.5), self.linea('Codo 90  laton', 20, precio=1.6),
                               self.linea('PORTES', 1))
        with mock.patch('gestion.lector.preguntar_a_claude', return_value=datos):
            self.subir()
        codo, repetido, portes = LineaAlbaran.objects.all()
        familia = self.tuberia.categoria

        # Un operario no puede
        self.client.force_login(self.oficial)
        self.assertEqual(self.pedir('linea_albaran_crear_material', codo, nombre='X', categoria=familia.pk, precio='1').status_code, 302)
        self.assertFalse(Material.objects.filter(nombre='X').exists())

        self.client.force_login(self.oficina)
        # Sin familia no se guarda y dice por qué
        respuesta = self.pedir('linea_albaran_crear_material', codo, nombre='Codo latón 90', categoria='', precio='1.5').json()
        self.assertEqual((respuesta['ok'], respuesta['mensaje']), (False, 'Elige la familia.'))

        respuesta = self.pedir('linea_albaran_crear_material', codo, nombre='Codo latón 90', categoria=familia.pk, precio='1.50').json()
        material = Material.objects.get(nombre='Codo latón 90')
        self.assertEqual((material.categoria, material.precio, material.stock), (familia, Decimal('1.50'), 0))
        self.assertEqual(respuesta['material'], {'id': material.pk, 'nombre': 'Codo latón 90', 'familia': familia.nombre})
        # La línea repetida se queda con el mismo material, sin crear otro
        self.assertEqual([linea['id'] for linea in respuesta['lineas']], [codo.pk, repetido.pk])
        repetido.refresh_from_db()
        self.assertEqual((repetido.material, repetido.estado), (material, 'REV'))
        self.assertFalse(Consumo.objects.exists())

        # Apuntar y descartar tampoco recargan
        respuesta = self.pedir('linea_albaran_apuntar', codo, material=material.pk).json()
        self.assertTrue(respuesta['apuntado'])
        self.assertIn('linea-albaran--apu', respuesta['lineas'][0]['html'])
        self.assertEqual(Consumo.objects.get().cantidad, Decimal('100'))
        self.assertFalse(self.pedir('linea_albaran_apuntar', repetido, material='').json()['ok'])
        self.assertIn('linea-albaran--des', self.pedir('linea_albaran_descartar', portes).json()['lineas'][0]['html'])

    def test_volver_a_leer_no_duplica_lo_apuntado_y_borrar_quita_sus_apuntes(self):
        datos = self.respuesta(self.linea('TUBO PPR 25', 30, self.tuberia.pk), self.linea('RARO', 1))
        with mock.patch('gestion.lector.preguntar_a_claude', return_value=datos):
            self.subir()
            albaran = Albaran.objects.get()
            self.client.force_login(self.oficina)
            self.client.post(reverse('albaran_leer', args=[albaran.pk]))
        # Se vuelve a leer: la línea por revisar se rehace y la apuntada no se apunta dos veces
        self.assertEqual(albaran.lineas.filter(estado='REV').count(), 1)
        self.assertEqual(albaran.lineas.filter(estado='APU').count(), 1)
        self.assertEqual(Consumo.objects.count(), 1)

        self.client.post(reverse('albaran_eliminar', args=[albaran.pk]))
        self.assertFalse(Albaran.objects.exists())
        self.assertFalse(Consumo.objects.exists())


@override_settings(ANTHROPIC_API_KEY='clave-falsa', ALBARANES_EN_SEGUNDO_PLANO=False, API_TOKEN='clave-n8n')
class PruebasAlbaranesDeOneDrive(PruebaBase):
    """Los PDF de la carpeta de gastos llegan sin obra: Claude la busca dentro del documento."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.obra.numero = 'INT26093'
        cls.obra.save()

    def datos(self, tipo='albaran', obra='INT26093', numero='A-77', material=True):
        linea = {'texto': 'TUBO PPR 25', 'referencia': 'R1', 'cantidad': 10, 'precio_unitario': 2.5,
                 'material_id': self.tuberia.pk if material else 0}
        return {'tipo_documento': tipo, 'proveedor': 'Saltoki', 'numero_albaran': numero, 'obra': obra, 'lineas': [linea]}

    def subir(self, datos, origen='od-1'):
        with mock.patch('gestion.lector.preguntar_a_claude', return_value=datos) as claude:
            respuesta = self.client.post(reverse('api_albaran'), {
                'origen': origen, 'archivo': SimpleUploadedFile('doc.pdf', PDF, content_type='application/pdf'),
            }, HTTP_AUTHORIZATION='Bearer clave-n8n')
        self.assertEqual(respuesta.status_code, 201)
        return claude

    def test_claude_encuentra_la_obra_y_se_apunta(self):
        claude = self.subir(self.datos())
        # Se le pasan los trabajos abiertos con número para que busque la obra
        self.assertIn(self.obra, claude.call_args.args[2])
        albaran = Albaran.objects.get()
        self.assertEqual(albaran.proyecto, self.obra)
        self.assertEqual(albaran.lineas.get().consumo.precio_unitario, Decimal('2.50'))

    def test_las_facturas_y_lo_que_no_es_albaran_se_descartan(self):
        self.subir(self.datos(tipo='factura'))
        self.subir(self.datos(tipo='otro'), origen='od-2')
        self.assertFalse(Albaran.objects.exists())
        self.assertFalse(Consumo.objects.exists())

    def test_los_antiguos_sin_trabajo_abierto_no_se_guardan(self):
        self.subir(self.datos(obra='INT20001'), origen='historico:onedrive:1')
        self.assertFalse(Albaran.objects.exists())
        self.subir(self.datos(), origen='historico:onedrive:2')
        self.assertEqual(Albaran.objects.get().proyecto, self.obra)

    def test_factura_antigua_con_numero_de_obra_se_apunta(self):
        with mock.patch('gestion.lector.preguntar_a_claude', return_value=self.datos(tipo='factura')):
            respuesta = self.client.post(reverse('api_albaran'), {
                'origen': 'historico:onedrive:9', 'numero': 'INT26093',
                'archivo': SimpleUploadedFile('fra.pdf', PDF, content_type='application/pdf'),
            }, HTTP_AUTHORIZATION='Bearer clave-n8n')
        self.assertEqual(respuesta.status_code, 201)
        albaran = Albaran.objects.get()
        self.assertEqual(albaran.proyecto, self.obra)
        self.assertEqual(albaran.lineas.get().estado, 'APU')
        # Sin número de obra, una factura antigua no se guarda
        self.subir(self.datos(tipo='factura'), origen='historico:onedrive:10')
        self.assertEqual(Albaran.objects.count(), 1)

    def test_sin_obra_espera_a_que_oficina_la_asigne(self):
        self.subir(self.datos(obra=''))
        albaran = Albaran.objects.get()
        self.assertIsNone(albaran.proyecto)
        self.assertTrue(albaran.archivo.name.startswith('albaranes/sin_obra/'))
        linea = albaran.lineas.get()
        self.assertEqual((linea.estado, linea.material), ('REV', self.tuberia))
        self.assertFalse(Consumo.objects.exists())

        self.client.force_login(self.oficina)
        respuesta = self.client.get(reverse('lista_albaranes'))
        self.assertContains(respuesta, '¿De qué trabajo es?')
        self.assertContains(respuesta, 'se apunta al asignar la obra')
        # Un operario no puede asignar
        self.client.force_login(self.oficial)
        self.client.post(reverse('albaran_asignar', args=[albaran.pk]), {'proyecto': self.obra.pk})
        albaran.refresh_from_db()
        self.assertIsNone(albaran.proyecto)

        self.client.force_login(self.oficina)
        respuesta = self.client.post(reverse('albaran_asignar', args=[albaran.pk]), {'proyecto': self.obra.pk}, follow=True)
        self.assertContains(respuesta, 'Se han apuntado 1 líneas')
        albaran.refresh_from_db()
        self.assertEqual(albaran.proyecto, self.obra)
        self.assertEqual(Consumo.objects.get().cantidad, Decimal('10'))

    def test_una_obra_que_no_existe_se_queda_sin_obra(self):
        self.subir(self.datos(obra='INT99999'))
        self.assertIsNone(Albaran.objects.get().proyecto)

    def test_el_mismo_albaran_no_se_apunta_dos_veces(self):
        self.subir(self.datos())
        # Llega otra vez desde OneDrive (otro archivo): se descarta
        self.subir(self.datos(), origen='od-2')
        self.assertEqual(Albaran.objects.count(), 1)
        # Un operario lo sube también a mano: se guarda pero no se apunta
        self.client.force_login(self.oficial)
        with mock.patch('gestion.lector.preguntar_a_claude', return_value=self.datos(obra='')):
            self.client.post(reverse('detalle_proyecto', args=[self.obra.pk]), {
                'apunte': 'albaran', 'tipo': 'ALB', 'descripcion': '',
                'archivo': SimpleUploadedFile('foto.pdf', PDF, content_type='application/pdf')})
        repetido = Albaran.objects.exclude(origen='od-1').get()
        self.assertEqual(repetido.lectura, 'ERR')
        self.assertIn('ya estaba subido', repetido.lectura_nota)
        self.assertEqual(Consumo.objects.count(), 1)
