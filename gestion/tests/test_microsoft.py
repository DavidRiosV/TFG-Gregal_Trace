"""Entrar con la cuenta de Microsoft 365 de la empresa (sin llamar de verdad a Microsoft: mock)."""
from unittest import mock

from django.test import override_settings
from django.urls import reverse

from gestion.models import Usuario

from .base import PruebaBase

AJUSTES = dict(MICROSOFT_CLIENT_ID='id-app', MICROSOFT_CLIENT_SECRET='secreto', MICROSOFT_TENANT_ID='inquilino',
               MICROSOFT_DOMINIO='instalacionesgregal.com')


@override_settings(**AJUSTES)
class EntrarConMicrosoft(PruebaBase):
    def empezar(self):
        """Pulsa «Entrar con Microsoft» y devuelve el state que se ha guardado."""
        respuesta = self.client.get(reverse('microsoft_entrar'))
        self.assertTrue(respuesta['Location'].startswith('https://login.microsoftonline.com/inquilino/'))
        return self.client.session['microsoft_state']

    def volver(self, state, correo, nombre='Pablo', apellidos='García'):
        datos = {'correo': correo, 'nombre': nombre, 'apellidos': apellidos}
        with mock.patch('gestion.microsoft.pedir_token', return_value='token'), \
                mock.patch('gestion.microsoft.datos_usuario', return_value=datos):
            return self.client.get(reverse('microsoft_vuelta'), {'state': state, 'code': 'abc'})

    def test_el_boton_sale_en_el_login(self):
        self.assertContains(self.client.get(reverse('login')), 'Entrar con Microsoft')

    def test_cuenta_nueva_de_la_empresa_crea_el_usuario(self):
        respuesta = self.volver(self.empezar(), 'pablo.garcia@instalacionesgregal.com')
        self.assertRedirects(respuesta, reverse('index'), fetch_redirect_response=False)
        usuario = Usuario.objects.get(email='pablo.garcia@instalacionesgregal.com')
        self.assertEqual((usuario.username, usuario.first_name, usuario.rol), ('pablo.garcia', 'Pablo', Usuario.OFICIAL))
        self.assertFalse(usuario.has_usable_password())
        self.assertEqual(int(self.client.session['_auth_user_id']), usuario.pk)

    def test_usuario_existente_entra_con_el_suyo(self):
        self.oficina.email = 'Marta@InstalacionesGregal.com'
        self.oficina.save()
        antes = Usuario.objects.count()
        self.volver(self.empezar(), 'marta@instalacionesgregal.com')
        self.assertEqual(int(self.client.session['_auth_user_id']), self.oficina.pk)
        self.assertEqual(Usuario.objects.count(), antes)      # no se crea otro

    def test_cuenta_de_fuera_no_entra(self):
        self.volver(self.empezar(), 'alguien@gmail.com')
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertFalse(Usuario.objects.filter(email='alguien@gmail.com').exists())

    def test_state_que_no_coincide_no_entra(self):
        self.empezar()
        self.volver('otro-state', 'pablo@instalacionesgregal.com')
        self.assertNotIn('_auth_user_id', self.client.session)


@override_settings(MICROSOFT_CLIENT_ID='', MICROSOFT_CLIENT_SECRET='', MICROSOFT_TENANT_ID='')
class SinConfigurar(PruebaBase):
    def test_sin_datos_de_azure_no_sale_el_boton(self):
        self.assertNotContains(self.client.get(reverse('login')), 'Entrar con Microsoft')
