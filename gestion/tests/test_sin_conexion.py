"""Apuntar horas sin cobertura: los datos que se guarda el móvil y el envío de los apuntes pendientes."""
import json
import re
import uuid
from decimal import Decimal

from django.contrib.staticfiles import finders
from django.test import Client
from django.urls import reverse

from gestion.models import Consumo, Proyecto, TarifaHora

from .base import PruebaBase


class DatosParaElMovil(PruebaBase):
    def datos(self, usuario):
        self.client.force_login(usuario)
        return self.client.get(reverse('horas_datos'))

    def test_trabajos_abiertos_y_campos(self):
        datos = self.datos(self.peon).json()
        self.assertEqual(datos['usuario'], {'id': self.peon.pk, 'nombre': 'Toni'})
        self.assertEqual([t['nombre'] for t in datos['trabajos']], [self.obra.nombre])
        self.assertIn({'id': self.electricidad.pk, 'nombre': 'Electricidad'}, datos['campos'])
        self.assertTrue(datos['csrf'])

    def test_el_operario_solo_recibe_su_puesto_y_oficina_todos(self):
        self.assertEqual([p['id'] for p in self.datos(self.peon).json()['puestos']], [self.hora_peon.pk])
        self.assertGreater(len(self.datos(self.oficina).json()['puestos']), 1)

    def test_no_lleva_precios(self):
        TarifaHora.objects.create(puesto=self.hora_peon, campo=self.electricidad, precio=Decimal('77.31'))
        self.obra.presupuesto = Decimal('98765.00')
        self.obra.save()
        for usuario in (self.peon, self.oficina):
            texto = self.datos(usuario).content.decode()
            for prohibido in ('precio', 'presupuesto', '77.31', '98765', '25.00'):
                self.assertNotIn(prohibido, texto)

    def test_sin_sesion_responde_401_y_no_se_guarda_en_cache(self):
        self.assertEqual(self.client.get(reverse('horas_datos')).status_code, 401)
        self.assertIn('no-store', self.datos(self.peon)['Cache-Control'])


class EnviarPendientes(PruebaBase):
    def enviar(self, sesion=None, cliente=None, **cambios):
        cliente = cliente or self.client
        if sesion:
            cliente.force_login(sesion)
        datos = {'codigo': str(uuid.uuid4()), 'usuario': (sesion or self.peon).pk, 'proyecto': self.obra.pk,
                 'material': self.hora_peon.pk, 'campo': self.electricidad.pk, 'cantidad': '2.50',
                 'fecha': '2026-11-17', **cambios}
        return cliente.post(reverse('horas_enviar'), json.dumps(datos), content_type='application/json')

    def test_se_apunta_con_su_fecha_y_su_precio(self):
        TarifaHora.objects.create(puesto=self.hora_peon, campo=self.electricidad, precio=Decimal('27.00'))
        self.assertEqual(self.enviar(self.peon).status_code, 200)
        apunte = Consumo.objects.get()
        self.assertEqual((apunte.proyecto, apunte.trabajador, apunte.campo), (self.obra, self.peon, self.electricidad))
        self.assertEqual((apunte.cantidad, apunte.precio_unitario), (Decimal('2.50'), Decimal('27.00')))
        self.assertEqual(str(apunte.fecha), '2026-11-17')

    def test_el_mismo_codigo_no_se_apunta_dos_veces(self):
        codigo = str(uuid.uuid4())
        self.assertEqual(self.enviar(self.peon, codigo=codigo).status_code, 200)
        self.assertEqual(self.enviar(self.peon, codigo=codigo).status_code, 200)
        self.assertEqual(Consumo.objects.count(), 1)

    def test_si_se_borro_el_apunte_un_reenvio_no_lo_recupera(self):
        codigo = str(uuid.uuid4())
        self.enviar(self.peon, codigo=codigo)
        Consumo.objects.all().delete()
        self.assertEqual(self.enviar(self.peon, codigo=codigo).status_code, 200)
        self.assertFalse(Consumo.objects.exists())

    def test_no_se_envia_con_la_sesion_de_otro(self):
        self.assertEqual(self.enviar(self.oficial, usuario=self.peon.pk).status_code, 409)
        self.assertFalse(Consumo.objects.exists())

    def test_el_operario_apunta_siempre_con_su_puesto(self):
        self.enviar(self.peon, material=self.hora_oficial.pk)
        self.assertEqual(Consumo.objects.get().material, self.hora_peon)

    def test_si_se_termino_mientras_no_habia_red_se_apunta_igual(self):
        self.assertEqual(self.enviar(self.peon, proyecto=self.terminada.pk).status_code, 200)
        self.assertEqual(Consumo.objects.get().proyecto, self.terminada)

    def test_obra_rechazada_se_rechaza_con_el_motivo(self):
        Proyecto.objects.filter(pk=self.terminada.pk).update(estado='REC')
        respuesta = self.enviar(self.peon, proyecto=self.terminada.pk)
        self.assertEqual(respuesta.status_code, 422)
        self.assertIn('rechazado', respuesta.json()['motivo'])
        self.assertFalse(Consumo.objects.exists())

    def test_un_rechazo_se_puede_reintentar_con_el_mismo_codigo(self):
        codigo = str(uuid.uuid4())
        Proyecto.objects.filter(pk=self.terminada.pk).update(estado='REC')
        self.enviar(self.peon, proyecto=self.terminada.pk, codigo=codigo)
        Proyecto.objects.filter(pk=self.terminada.pk).update(estado='PRO', fecha_fin=None)
        self.assertEqual(self.enviar(self.peon, proyecto=self.terminada.pk, codigo=codigo).status_code, 200)
        self.assertEqual(Consumo.objects.count(), 1)

    def test_obra_borrada_se_rechaza(self):
        self.assertEqual(self.enviar(self.peon, proyecto=999999).status_code, 422)

    def test_horas_no_validas_se_rechazan(self):
        for cambios in ({'cantidad': '1.10'}, {'cantidad': '25'}, {'campo': None}, {'fecha': 'ayer'}):
            respuesta = self.enviar(self.peon, **cambios)
            self.assertEqual(respuesta.status_code, 422, cambios)
            self.assertTrue(respuesta.json()['motivo'])
        self.assertFalse(Consumo.objects.exists())

    def test_datos_rotos_se_rechazan_sin_error_500(self):
        self.client.force_login(self.peon)
        for cuerpo in ('{', '[]', '{}', '{"codigo": 5}'):
            respuesta = self.client.post(reverse('horas_enviar'), cuerpo, content_type='application/json')
            self.assertEqual(respuesta.status_code, 422, cuerpo)
        self.assertEqual(self.enviar(self.peon, proyecto={'a': 1}).status_code, 422)

    def test_sin_sesion_responde_401(self):
        self.assertEqual(self.enviar().status_code, 401)

    def test_sin_permiso_para_apuntar_se_rechaza(self):
        self.peon.groups.clear()
        self.assertEqual(self.enviar(self.peon).status_code, 422)

    def test_exige_el_token_csrf_que_dan_los_datos(self):
        cliente = Client(enforce_csrf_checks=True)
        self.assertEqual(self.enviar(self.peon, cliente=cliente).status_code, 403)
        token = cliente.get(reverse('horas_datos')).json()['csrf']
        datos = {'codigo': str(uuid.uuid4()), 'usuario': self.peon.pk, 'proyecto': self.obra.pk,
                 'campo': self.electricidad.pk, 'cantidad': '1.00', 'fecha': '2026-11-17'}
        respuesta = cliente.post(reverse('horas_enviar'), json.dumps(datos), content_type='application/json',
                                 headers={'X-CSRFToken': token})
        self.assertEqual(respuesta.status_code, 200)


class PaginaSinConexion(PruebaBase):
    def guardados(self):
        """Los archivos que el service worker se guarda en el móvil."""
        return re.findall(r"'(/static/[^']+)'", self.client.get('/sw.js').content.decode())

    def test_la_pagina_es_igual_para_todos(self):
        # Se guarda en el móvil, que puede ser compartido: no puede llevar nada del usuario que la abrió
        anonima = self.client.get(reverse('sin_conexion')).content
        self.client.force_login(self.peon)
        self.assertEqual(self.client.get(reverse('sin_conexion')).content, anonima)

    def test_todo_lo_que_usa_la_pagina_esta_guardado(self):
        html = self.client.get(reverse('sin_conexion')).content.decode()
        usados = re.findall(r'(?:src|href)="(/static/[^"]+)"', html)
        self.assertTrue(usados)
        guardados = self.guardados()
        for archivo in usados:
            self.assertIn(archivo, guardados)

    def test_los_archivos_guardados_existen(self):
        # Si falta uno solo, el navegador no instala el service worker
        for archivo in self.guardados():
            self.assertIsNotNone(finders.find(archivo.removeprefix('/static/').split('?')[0]), archivo)

    def test_misma_version_que_en_el_resto_de_la_web(self):
        self.client.force_login(self.peon)
        inicio = self.client.get(reverse('index')).content.decode()
        for archivo in self.guardados():
            nombre = archivo.split('?')[0]
            for usado in re.findall(re.escape(nombre) + r'[^"\' ]*', inicio):
                self.assertEqual(usado, archivo)

    def test_el_service_worker_no_se_queda_en_cache(self):
        # Cloudflare guarda los .js: sin esto, los móviles tardarían en recibir los cambios
        self.assertIn('no-cache', self.client.get('/sw.js')['Cache-Control'])
