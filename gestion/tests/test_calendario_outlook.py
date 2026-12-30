"""El calendario no espera a Outlook si ya tiene una copia, y no se queda parado si Outlook no responde."""
import tempfile
import time
from unittest import mock

from django.core.cache import caches
from django.test import override_settings
from django.urls import reverse

from gestion import calendario

from .base import PruebaBase

ICS = 'BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n'
CACHES = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'},
          'compartida': {'BACKEND': 'django.core.cache.backends.filebased.FileBasedCache', 'LOCATION': tempfile.mkdtemp()}}


@override_settings(OUTLOOK_ICS_URL='https://ejemplo.test/calendario.ics', CACHES=CACHES)
class CopiaDeOutlook(PruebaBase):
    def setUp(self):
        caches['compartida'].clear()
        self.client.force_login(self.oficina)
        parche = mock.patch('gestion.calendario.urllib.request.urlopen')
        self.urlopen = parche.start()
        self.addCleanup(parche.stop)
        self.urlopen.return_value.__enter__.return_value.read.return_value = ICS.encode()

    def ver(self):
        respuesta = self.client.get(reverse('calendario'))
        self.assertEqual(respuesta.status_code, 200)
        return respuesta

    def envejecer(self, segundos):
        caches['compartida'].set(calendario.COPIA, (time.time() - segundos, ICS), 3600)

    def test_la_segunda_visita_no_descarga(self):
        self.ver()
        self.assertIsNone(self.ver().context['copia_de'])
        self.assertEqual(self.urlopen.call_count, 1)

    def test_con_copia_vieja_la_ensena_y_descarga_por_detras(self):
        self.envejecer(900)
        with mock.patch('gestion.calendario.threading.Thread') as hilo:
            self.assertContains(self.ver(), 'Se está actualizando')
            self.ver()
        self.urlopen.assert_not_called()          # la página no ha esperado a Outlook
        self.assertEqual(hilo.call_count, 1)      # y dos visitas no la descargan dos veces
        hilo.call_args.kwargs['target']()
        self.assertIsNone(self.ver().context['copia_de'])

    def test_si_outlook_falla_no_espera_en_cada_visita(self):
        self.urlopen.side_effect = OSError
        self.assertContains(self.ver(), 'no se puede leer el calendario de Outlook')
        self.ver()
        self.assertEqual(self.urlopen.call_count, 1)

    def test_si_falla_al_actualizar_se_conserva_la_copia(self):
        self.envejecer(900)
        self.urlopen.side_effect = OSError
        with mock.patch('gestion.calendario.threading.Thread') as hilo:
            self.ver()
            with self.assertLogs('gestion.calendario', 'WARNING'):
                hilo.call_args.kwargs['target']()
        self.assertEqual(self.ver().context['error'], '')
