"""Entrada para n8n: crear trabajos desde Notion y subir albaranes desde OneDrive."""
import json

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse

from gestion.models import Albaran, Proyecto
from .base import PruebaBase

CLAVE_API = 'clave-de-n8n-para-pruebas'
PDF = b'%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF'


@override_settings(API_TOKEN=CLAVE_API)
class PruebasApi(PruebaBase):

    def post_json(self, nombre_url, datos, clave=CLAVE_API):
        return self.client.post(reverse(nombre_url), json.dumps(datos), content_type='application/json',
                                HTTP_AUTHORIZATION=f'Bearer {clave}')

    def subir(self, numero='INT26087', origen='onedrive-1', clave=CLAVE_API, nombre='alb.pdf', contenido=PDF):
        return self.client.post(reverse('api_albaran'), {
            'numero': numero, 'origen': origen,
            'archivo': SimpleUploadedFile(nombre, contenido, content_type='application/pdf'),
        }, HTTP_AUTHORIZATION=f'Bearer {clave}')

    def test_sin_clave_o_con_clave_mala_no_entra(self):
        respuesta = self.client.post(reverse('api_trabajo'), '{}', content_type='application/json')
        self.assertEqual(respuesta.status_code, 401)
        self.assertEqual(self.post_json('api_trabajo', {'numero': 'INT1', 'nombre': 'x'}, clave='mala').status_code, 401)
        self.assertFalse(Proyecto.objects.filter(numero='INT1').exists())

    @override_settings(API_TOKEN='')
    def test_sin_clave_en_el_env_la_entrada_esta_cerrada(self):
        respuesta = self.client.post(reverse('api_trabajo'), '{}', content_type='application/json',
                                     HTTP_AUTHORIZATION='Bearer ')
        self.assertEqual(respuesta.status_code, 401)

    def test_solo_post(self):
        self.assertEqual(self.client.get(reverse('api_trabajo')).status_code, 405)

    def test_crea_el_trabajo_y_no_lo_duplica(self):
        datos = {'numero': 'int 26087', 'nombre': 'FV Baterías Sa Sinia', 'cliente': 'Stephan Herman',
                 'tipo': 'Obra', 'fecha_inicio': '2026-12-21'}
        respuesta = self.post_json('api_trabajo', datos)
        self.assertEqual(respuesta.status_code, 201)
        proyecto = Proyecto.objects.get(pk=respuesta.json()['id'])
        self.assertEqual(proyecto.numero, 'INT26087')
        self.assertEqual(proyecto.nombre, 'INT26087 · FV Baterías Sa Sinia')
        self.assertEqual(proyecto.cliente, 'Stephan Herman')
        self.assertEqual(proyecto.tipo, 'OBR')
        self.assertEqual(str(proyecto.fecha_inicio), '2026-12-21')
        self.assertEqual(proyecto.creado_por.username, 'automatico')
        self.assertFalse(proyecto.creado_por.is_active)

        otra = self.post_json('api_trabajo', datos)
        self.assertEqual(otra.status_code, 200)
        self.assertEqual(otra.json(), {'id': proyecto.pk, 'creado': False, 'actualizado': False})
        self.assertEqual(Proyecto.objects.filter(numero='INT26087').count(), 1)

        # Se cambia el nombre en Notion: se actualiza
        self.post_json('api_trabajo', dict(datos, nombre='FV Baterías Sa Sinia 2'))
        proyecto.refresh_from_db()
        self.assertEqual(proyecto.nombre, 'INT26087 · FV Baterías Sa Sinia 2')

    def test_reconoce_el_trabajo_creado_a_mano_sin_numero(self):
        hecho_a_mano = Proyecto.objects.create(nombre='INT26050 · Pinzones', cliente='X', tipo='INT')
        otro = Proyecto.objects.create(nombre='INT26034.02 · Cala Serena', cliente='X', tipo='INT')
        total = Proyecto.objects.count()
        respuesta = self.post_json('api_trabajo', {'numero': 'int26050', 'nombre': 'Pinzones', 'cliente': 'Y'})
        self.assertEqual(respuesta.status_code, 200)
        hecho_a_mano.refresh_from_db()
        self.assertEqual(hecho_a_mano.numero, 'INT26050')
        self.assertEqual(hecho_a_mano.cliente, 'X')  # lo demás no se toca
        # INT26034 no es INT26034.02: se crea aparte
        self.assertEqual(self.post_json('api_trabajo', {'numero': 'INT26034', 'nombre': 'Cala Serena'}).status_code, 201)
        otro.refresh_from_db()
        self.assertEqual(otro.numero, '')
        self.assertEqual(Proyecto.objects.count(), total + 1)

    def test_no_toca_los_trabajos_creados_a_mano(self):
        self.obra.numero = 'INT26087'
        self.obra.save()
        respuesta = self.post_json('api_trabajo', {'numero': 'INT26087', 'nombre': 'Otro nombre', 'cliente': 'X'})
        self.assertEqual(respuesta.json()['actualizado'], False)
        self.obra.refresh_from_db()
        self.assertEqual(self.obra.nombre, 'OBR26001 · Prueba')

    def test_sin_tipo_es_intervencion_y_faltan_datos(self):
        respuesta = self.post_json('api_trabajo', {'numero': 'INT26090', 'nombre': 'Avería'})
        self.assertEqual(Proyecto.objects.get(pk=respuesta.json()['id']).tipo, 'INT')
        self.assertEqual(self.post_json('api_trabajo', {'numero': 'INT26091'}).status_code, 400)
        self.assertEqual(self.post_json('api_trabajo', {'numero': 'INT26092', 'nombre': 'x',
                                                        'fecha_inicio': 'ayer'}).status_code, 400)

    def test_proyecto_de_ingenieria_con_su_estado(self):
        datos = {'numero': 'ING26001', 'nombre': 'PA Local', 'tipo': 'Ingeniería', 'estado': 'TER',
                 'fecha_inicio': '2026-01-13', 'fecha_fin': '2026-02-05'}
        proyecto = Proyecto.objects.get(pk=self.post_json('api_trabajo', datos).json()['id'])
        self.assertEqual((proyecto.tipo, proyecto.estado, str(proyecto.fecha_fin)), ('ING', 'TER', '2026-02-05'))
        # Al repetirlo no se cambia el estado que haya puesto Oficina
        Proyecto.objects.filter(pk=proyecto.pk).update(estado='PRO', fecha_fin=None)
        self.post_json('api_trabajo', datos)
        proyecto.refresh_from_db()
        self.assertEqual((proyecto.estado, proyecto.fecha_fin), ('PRO', None))

    def test_estado_por_defecto_y_estado_o_fechas_que_no_valen(self):
        datos = {'numero': 'ING26002', 'nombre': 'PA Bar', 'tipo': 'ING'}
        self.assertEqual(self.post_json('api_trabajo', dict(datos, estado='XXX')).status_code, 400)
        self.assertEqual(self.post_json('api_trabajo', dict(datos, estado='TER', fecha_fin='ayer')).status_code, 400)
        self.assertEqual(self.post_json('api_trabajo', dict(datos, estado='TER', fecha_inicio='2026-03-02',
                                                            fecha_fin='2026-03-01')).status_code, 400)
        proyecto = Proyecto.objects.get(pk=self.post_json('api_trabajo', dict(datos, fecha_fin='2026-03-01')).json()['id'])
        self.assertEqual((proyecto.estado, proyecto.fecha_fin), ('PRO', None))   # solo los terminados llevan fecha de fin

    def test_sube_el_albaran_a_su_trabajo_una_sola_vez(self):
        self.obra.numero = 'INT26087'
        self.obra.save()
        respuesta = self.subir()
        self.assertEqual(respuesta.status_code, 201)
        albaran = Albaran.objects.get(pk=respuesta.json()['id'])
        self.assertEqual(albaran.proyecto, self.obra)
        self.assertEqual(albaran.origen, 'onedrive-1')
        self.assertEqual(albaran.subido_por.username, 'automatico')

        otra = self.subir()
        self.assertEqual(otra.status_code, 200)
        self.assertEqual(Albaran.objects.filter(origen='onedrive-1').count(), 1)

    def test_albaran_de_un_trabajo_que_no_existe_o_archivo_malo(self):
        self.assertEqual(self.subir(numero='INT99999').status_code, 404)
        self.assertFalse(Albaran.objects.exists())
        self.obra.numero = 'INT26087'
        self.obra.save()
        self.assertEqual(self.subir(nombre='virus.exe', contenido=b'MZ').status_code, 400)
        self.assertEqual(self.subir(clave='mala').status_code, 401)
        self.assertFalse(Albaran.objects.exists())

    def test_oficina_pone_el_numero_al_editar_y_no_se_repite(self):
        self.client.force_login(self.oficina)
        datos = {'numero': ' int26087', 'nombre': self.obra.nombre, 'cliente': '', 'tipo': 'OBR',
                 'descripcion': '', 'fecha_inicio': '2026-01-01', 'estado': 'PRO'}
        self.client.post(reverse('proyecto_editar', args=[self.obra.pk]), datos)
        self.obra.refresh_from_db()
        self.assertEqual(self.obra.numero, 'INT26087')
        respuesta = self.client.post(reverse('proyecto_editar', args=[self.terminada.pk]),
                                     dict(datos, nombre='Otra', estado='TER', fecha_fin='2026-02-01'))
        self.assertContains(respuesta, 'Ya hay otro trabajo con este número.')
