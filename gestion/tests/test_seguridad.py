"""Seguridad del acceso: bloqueo tras intentos fallidos (django-axes), contraseñas mínimas y páginas no publicadas."""
from axes.models import AccessAttempt
from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.urls import reverse

from .base import PruebaBase


class BloqueoIntentosTests(PruebaBase):

    def entrar(self, clave):
        return self.client.post(reverse('login'), {'username': 'pablo', 'password': clave})

    def test_cinco_fallos_bloquean_aunque_luego_acierte(self):
        for _ in range(settings.AXES_FAILURE_LIMIT):
            self.entrar('mal')
        respuesta = self.entrar(self.CLAVE)
        self.assertEqual(respuesta.status_code, 429)
        self.assertContains(respuesta, 'Acceso bloqueado', status_code=429)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_pocos_fallos_no_bloquean_y_acertar_pone_el_contador_a_cero(self):
        for _ in range(settings.AXES_FAILURE_LIMIT - 1):
            self.entrar('mal')
        respuesta = self.entrar(self.CLAVE)
        self.assertRedirects(respuesta, reverse('index'), fetch_redirect_response=False)
        self.assertFalse(AccessAttempt.objects.filter(username='pablo').exists())

    def test_el_bloqueo_de_un_usuario_no_afecta_a_otro(self):
        for _ in range(settings.AXES_FAILURE_LIMIT):
            self.entrar('mal')
        respuesta = self.client.post(reverse('login'), {'username': 'toni', 'password': self.CLAVE})
        self.assertEqual(respuesta.status_code, 302)


class ContrasenasYPaginasTests(PruebaBase):

    def test_contrasena_corta_no_vale(self):
        with self.assertRaises(ValidationError):
            validate_password('Gregal-12')
        validate_password('Gregal-2026-obra')

    def test_no_hay_recuperar_contrasena_por_correo(self):
        respuesta = self.client.get('/accounts/password_reset/')
        self.assertEqual(respuesta.status_code, 404)


class PaginaLegalTests(PruebaBase):

    def test_se_ve_sin_iniciar_sesion_y_tiene_los_datos_de_la_empresa(self):
        respuesta = self.client.get(reverse('legal'))
        self.assertContains(respuesta, 'B26750430')
        self.assertContains(respuesta, 'Agencia Española de Protección de Datos')
        self.assertContains(respuesta, 'sessionid')

    def test_el_login_enlaza_a_la_pagina_legal(self):
        self.assertContains(self.client.get(reverse('login')), reverse('legal'))
