"""n8n en el panel. No se llama a n8n de verdad: se sustituye lo que contesta su API."""
from datetime import datetime, timedelta, timezone as zona
from unittest import mock

from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse

from gestion import n8n
from .base import PruebaBase


@override_settings(N8N_URL='https://n8n.prueba/', N8N_API_KEY='clave-falsa', ANTHROPIC_ADMIN_KEY='')
class N8nTests(PruebaBase):
    def setUp(self):
        cache.clear()
        self.client.force_login(self.oficina)
        self.url = reverse('panel_n8n')
        self.insights = {'total': {'value': 900}, 'failed': {'value': 4}}
        self.pedidas = []

    def ejecucion(self, pk, estado, dias=0, flujo='AAA', **datos):
        fecha = (datetime.now(zona.utc) - timedelta(days=dias)).strftime('%Y-%m-%dT%H:%M:%S.000Z')
        return {'id': pk, 'status': estado, 'workflowId': flujo, 'startedAt': fecha, **datos}

    def contestar(self, ruta, metodo='GET', **parametros):
        self.pedidas.append((ruta, metodo))
        if ruta == 'workflows':
            return {'data': [{'id': 'AAA', 'name': 'Avisar', 'active': True}, {'id': 'BBB', 'name': 'Viejo', 'active': False},
                             {'id': 'CCC', 'name': 'Archivado', 'active': False, 'isArchived': True}]}
        if ruta == 'executions':
            if parametros.get('cursor'):
                return {'data': [self.ejecucion('2', 'error', 1), self.ejecucion('1', 'success', 45)], 'nextCursor': 'z'}
            return {'data': [self.ejecucion('5', 'running'), self.ejecucion('4', 'success'),
                             self.ejecucion('3', 'error', 1, retrySuccessId='4')], 'nextCursor': 'x'}
        if ruta == 'insights/summary':
            if self.insights is None:
                raise n8n.ErrorN8n('no')
            return self.insights
        return {}

    def con_n8n(self):
        return mock.patch('gestion.n8n.pedir', side_effect=self.contestar)

    def test_resumen(self):
        with self.con_n8n():
            datos = n8n.resumen()
        self.assertEqual((datos['bien'], datos['mal'], datos['encendidos']), (1, 2, 1))
        self.assertEqual([(f['nombre'], f['bien'], f['fallos'], f['ultima_mal']) for f in datos['flujos']],
                         [('Avisar', 1, 2, False), ('Viejo', 0, 0, False)])
        # El que se repitió bien ya no sale en la lista de fallos
        self.assertEqual([f['id'] for f in datos['fallos']], ['2'])
        # Al llegar a las de hace más de 30 días deja de pedir páginas
        self.assertEqual(self.pedidas.count(('executions', 'GET')), 2)

    def test_la_pagina(self):
        with self.con_n8n():
            respuesta = self.client.get(self.url)
        for texto in ('Avisar', 'https://n8n.prueba/workflow/AAA', 'Reintentar', 'Apagar', 'Encender', '900', '1 de 2'):
            self.assertContains(respuesta, texto)
        self.assertContains(self.client.get(reverse('panel')), f'data-cargar="{self.url}"')
        self.assertContains(self.client.get(reverse('index')), '<span>Herramientas web</span>')

    def test_sin_estadisticas_de_n8n_la_pagina_sale_igual(self):
        self.insights = None
        with self.con_n8n():
            self.assertNotContains(self.client.get(self.url), 'Ejecuciones este mes')

    def test_si_n8n_no_contesta_se_dice(self):
        with mock.patch('gestion.n8n.urllib.request.urlopen', side_effect=OSError), self.assertLogs('gestion.n8n', 'ERROR'):
            self.assertContains(self.client.get(self.url), 'No se ha podido conectar con n8n')

    def test_encender_apagar_y_reintentar(self):
        with self.con_n8n():
            self.assertRedirects(self.client.post(reverse('panel_n8n_encender'), {'flujo': 'AAA', 'encendido': '0'}),
                                 reverse('panel') + '#n8n')
            self.client.post(reverse('panel_n8n_encender'), {'flujo': '../BBB', 'encendido': '1'})
            self.client.post(reverse('panel_n8n_reintentar'), {'ejecucion': '2'})
            self.client.post(reverse('panel_n8n_reintentar'), {'ejecucion': 'x/..'})
        self.assertEqual(self.pedidas, [('workflows/AAA/deactivate', 'POST'), ('workflows/..%2FBBB/activate', 'POST'),
                                        ('executions/2/retry', 'POST')])

    def test_solo_oficina(self):
        self.client.force_login(self.oficial)
        with self.con_n8n():
            self.assertEqual(self.client.get(self.url).status_code, 302)
            self.client.post(reverse('panel_n8n_encender'), {'flujo': 'AAA', 'encendido': '0'})
            self.client.post(reverse('panel_n8n_reintentar'), {'ejecucion': '2'})
        self.assertEqual(self.pedidas, [])

    @override_settings(N8N_API_KEY='')
    def test_sin_clave_no_sale(self):
        self.assertNotContains(self.client.get(reverse('panel')), 'data-cargar')
