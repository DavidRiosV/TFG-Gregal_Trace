"""Panel de Claude: gasto y botones. No se llama a Anthropic de verdad: se sustituye su respuesta."""
from datetime import date, datetime, timedelta, timezone as zona
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from django.core.cache import cache
from django.core.files.base import ContentFile
from django.test import SimpleTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from gestion import clasificador, lector, uso_claude
from gestion.models import Albaran, Usuario, UsoClaude
from .base import PruebaBase


def respuesta_de_claude(texto='{"lineas": []}', parada='end_turn', modelo='claude-opus-5-5'):
    uso = SimpleNamespace(input_tokens=1000, output_tokens=2000, cache_read_input_tokens=10000, cache_creation_input_tokens=0)
    return SimpleNamespace(model=modelo, usage=uso, stop_reason=parada, content=[SimpleNamespace(type='text', text=texto)])


def cliente_de_claude(respuesta):
    cliente = mock.Mock()
    cliente.beta.messages.create.return_value = respuesta
    return cliente


def fila_de_costes(dia, modelo, centimos):
    return SimpleNamespace(starting_at=datetime(2026, 12, dia, tzinfo=zona.utc), group=SimpleNamespace(model=modelo),
                           cost=SimpleNamespace(amount=centimos))


class CosteTests(SimpleTestCase):
    def test_coste_con_cache(self):
        uso = respuesta_de_claude().usage
        self.assertEqual(uso_claude.coste('claude-opus-5-5', uso), Decimal('0.0460'))
        self.assertIsNone(uso_claude.coste('otro-modelo', uso))

    def test_nombre_del_modelo(self):
        self.assertEqual(uso_claude.nombre_modelo('claude-opus-5-5'), 'Opus 5.5')
        self.assertEqual(uso_claude.nombre_modelo('claude-haiku-4-5-20251001'), 'Haiku 4.5')
        self.assertEqual(uso_claude.nombre_modelo(None), 'Otros')


@override_settings(ANTHROPIC_API_KEY='clave-falsa', ANTHROPIC_ADMIN_KEY='', MATERIALES_CON_CLAUDE=True,
                   ALBARANES_EN_SEGUNDO_PLANO=False)
class PanelTests(PruebaBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.jefe = Usuario.objects.create_superuser('david', password=cls.CLAVE)

    def setUp(self):
        cache.clear()
        self.url = reverse('panel')
        self.client.force_login(self.jefe)

    def albaran(self, **datos):
        albaran = Albaran(proyecto=self.obra, subido_por=self.oficina, **{'lectura': 'ERR', **datos})
        albaran.archivo.save('a.pdf', ContentFile(b'%PDF'), save=True)
        return albaran

    def test_solo_lo_ve_oficina(self):
        for usuario in (self.jefe, self.oficina):
            self.client.force_login(usuario)
            self.assertEqual(self.client.get(self.url).status_code, 200)
            self.assertContains(self.client.get(reverse('index')), f'href="{self.url}"')
        self.client.force_login(self.oficial)
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.assertNotContains(self.client.get(reverse('index')), f'href="{self.url}"')
        with mock.patch('gestion.views.panel.lanzar_lecturas') as lanzar:
            self.client.post(reverse('panel_leer_albaranes'))
        lanzar.assert_not_called()

    def test_cada_pregunta_a_claude_se_apunta(self):
        clasificador.preguntar('PRE', '', '', '', {}, cliente_de_claude(respuesta_de_claude()))
        lector.preguntar_a_claude(self.albaran(), [], cliente=cliente_de_claude(respuesta_de_claude()))
        # Aunque la respuesta no sirva, se ha pagado
        with self.assertRaises(lector.NoSePuedeLeer):
            lector.preguntar_a_claude(self.albaran(), [], cliente=cliente_de_claude(respuesta_de_claude(parada='refusal')))
        self.assertEqual(sorted(UsoClaude.objects.values_list('funcion', 'coste', 'tokens_entrada', 'tokens_salida')),
                         [('LEE', Decimal('0.0460'), 11000, 2000)] * 2 + [('PRE', Decimal('0.0460'), 11000, 2000)])

    def test_sin_clave_de_administrador_ensena_lo_apuntado(self):
        UsoClaude.objects.create(funcion='LEE', modelo='x', coste=Decimal('1.25'))
        UsoClaude.objects.create(funcion='REP', modelo='x', coste=Decimal('0.50'))
        UsoClaude.objects.create(funcion='REP', modelo='sin-precio', coste=None)
        UsoClaude.objects.create(funcion='LEE', modelo='x', coste=Decimal('9'), fecha=timezone.now() - timedelta(days=40))
        respuesta = self.client.get(self.url)
        self.assertEqual((respuesta.context['total'], respuesta.context['total_hoy']), (Decimal('1.75'), Decimal('1.75')))
        self.assertContains(respuesta, 'solo está en la Consola')
        self.assertEqual([s['nombre'] for s in respuesta.context['grafico']['series']], ['Leer albaranes', 'Buscar repetidos'])

    @override_settings(ANTHROPIC_ADMIN_KEY='sk-ant-admin-falsa')
    def test_con_clave_de_administrador_ensena_el_informe_de_anthropic(self):
        cliente = mock.Mock()
        lista = cliente.beta.organization.analytics.cost.list
        lista.return_value = [fila_de_costes(21, 'claude-opus-5-5', '251.000000'), fila_de_costes(21, None, '9.000000'),
                              fila_de_costes(23, 'claude-opus-5-5', '323.500000')]
        with mock.patch('anthropic.Anthropic', return_value=cliente):
            dias = uso_claude.informe_por_dia(date(2026, 12, 1), date(2027, 1, 1))
            uso_claude.informe_por_dia(date(2026, 12, 1), date(2027, 1, 1))
        self.assertEqual(dias, {date(2026, 12, 21): {'Opus 5.5': Decimal('2.51'), 'Otros': Decimal('0.09')},
                                date(2026, 12, 23): {'Opus 5.5': Decimal('3.235')}})
        # La segunda vez sale de lo guardado
        self.assertEqual(lista.call_count, 1)
        hoy = date.today()
        with mock.patch('gestion.uso_claude.informe_por_dia', return_value={hoy: {'Opus 5.5': Decimal('3.23')}}):
            respuesta = self.client.get(self.url)
        self.assertContains(respuesta, 'datos de Anthropic')
        self.assertContains(respuesta, '3,23 $')

    @override_settings(ANTHROPIC_ADMIN_KEY='sk-ant-admin-falsa')
    def test_si_anthropic_falla_la_pagina_sale_con_lo_apuntado(self):
        UsoClaude.objects.create(funcion='LEE', modelo='x', coste=Decimal('1.25'))
        cliente = mock.Mock()
        cliente.beta.organization.analytics.cost.list.side_effect = OSError('sin red')
        with mock.patch('anthropic.Anthropic', return_value=cliente), self.assertLogs('gestion.uso_claude', 'ERROR'):
            respuesta = self.client.get(self.url)
        self.assertContains(respuesta, 'no ha contestado')
        self.assertContains(respuesta, '1,25 $')

    def test_meses(self):
        self.assertEqual(uso_claude.limites_del_mes('2026-02'), (date(2026, 2, 1), date(2026, 3, 1)))
        actual = date.today().replace(day=1)
        for raro in ('', 'x', '2999-01', '2020-01'):
            self.assertEqual(uso_claude.limites_del_mes(raro)[0], actual)
        self.assertContains(self.client.get(self.url, {'mes': '2026-01'}), 'No hay gasto apuntado')

    def test_leer_los_que_fallaron_sin_los_que_volverian_a_fallar(self):
        fallo = self.albaran(lectura_nota='Ha fallado la conexión con Claude.')
        self.albaran(lectura_nota='Este albarán ya estaba subido en OBR1: no se ha vuelto a apuntar su material.')
        self.albaran(lectura='OK')
        self.albaran(lectura='PEN')
        atascado = self.albaran(lectura='PEN')
        Albaran.objects.filter(pk=atascado.pk).update(fecha=timezone.now() - timedelta(hours=2))
        self.assertContains(self.client.get(self.url), 'Leer 2 que fallaron')
        with mock.patch('gestion.views.panel.lanzar_lecturas') as lanzar:
            self.client.post(reverse('panel_leer_albaranes'))
        self.assertEqual({a.pk for a in lanzar.call_args[0][0]}, {fallo.pk, atascado.pk})

    def test_los_botones_vuelven_al_panel(self):
        with mock.patch('gestion.clasificador.lanzar', return_value=True):
            for nombre in ('preparar_materiales', 'buscar_repetidos'):
                self.assertRedirects(self.client.post(reverse(nombre), {'volver': 'panel'}), self.url + '#tareas')
