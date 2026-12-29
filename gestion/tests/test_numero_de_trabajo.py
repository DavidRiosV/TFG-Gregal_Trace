"""El número del trabajo (OB26004, INT26034.02) va en su campo y sale solo delante del nombre."""
from importlib import import_module

from django.apps import apps
from django.test import SimpleTestCase
from django.urls import reverse

from gestion.models import Proyecto
from gestion.numeros import clave_numero, con_numero, separar_numero, sin_numero

from .base import PruebaBase


class NumerosTests(SimpleTestCase):
    def test_separar_el_numero_del_nombre(self):
        for texto, esperado in {
            'OB26004 · Casa Pons': ('OB26004', 'Casa Pons'),
            'obr26001 - Reforma': ('OBR26001', 'Reforma'),
            'INT 26034.02 Cala Serena': ('INT26034.02', 'Cala Serena'),
            'MAN26024_Sant Vicens': ('MAN26024', 'Sant Vicens'),
            'ING26031': ('ING26031', ''),
            'Calle Mayor 26001': ('', 'Calle Mayor 26001'),
            'INTERIOR 26001': ('', 'INTERIOR 26001'),
            'INT260345 · Rara': ('', 'INT260345 · Rara'),
            'Obra 12 pisos': ('', 'Obra 12 pisos'),
        }.items():
            with self.subTest(texto=texto):
                self.assertEqual(separar_numero(texto), esperado)

    def test_quitar_y_poner(self):
        self.assertEqual(sin_numero('INT26034', 'INT26034 · Cala'), 'Cala')
        self.assertEqual(sin_numero('INT26034', 'INT26034.02 · Cala'), 'INT26034.02 · Cala')   # es otro número
        self.assertEqual(sin_numero('', 'Cala'), 'Cala')
        self.assertEqual(con_numero('INT26034', 'Cala'), 'INT26034 · Cala')
        self.assertEqual(con_numero('INT26034', 'int26034 - Cala'), 'INT26034 · Cala')
        self.assertEqual(con_numero('', 'Cala'), 'Cala')

    def test_orden_por_numero_y_no_por_letras(self):
        numeros = ['INT26100', 'INT26034.10', 'INT26034.02', 'INT26034', 'INT2608', 'INT9']
        self.assertEqual(sorted(numeros, key=clave_numero),
                         ['INT9', 'INT2608', 'INT26034', 'INT26034.02', 'INT26034.10', 'INT26100'])
        self.assertIsNone(clave_numero(''))


class NumeroEnLaFichaTests(PruebaBase):
    def setUp(self):
        self.client.force_login(self.oficina)

    def crear(self, numero, nombre, tipo='intervenciones'):
        return self.client.post(reverse('proyecto_crear', args=[tipo]),
                                {'numero': numero, 'nombre': nombre, 'fecha_inicio': '2026-12-01'})

    def test_el_numero_sale_delante_sin_escribirlo_en_el_nombre(self):
        self.crear('int 26099', 'Casa Pons')
        proyecto = Proyecto.objects.get(numero='INT26099')
        self.assertEqual(proyecto.nombre, 'INT26099 · Casa Pons')
        self.assertContains(self.client.get(reverse('lista_proyectos', args=['intervenciones'])), 'INT26099 · Casa Pons')

    def test_si_se_escribe_en_el_nombre_no_se_repite(self):
        self.crear('INT26099', 'INT26099 - Casa Pons')
        self.crear('', 'INT26100 · Casa Marí')
        self.assertEqual(set(Proyecto.objects.filter(tipo='INT').values_list('numero', 'nombre')),
                         {('INT26099', 'INT26099 · Casa Pons'), ('INT26100', 'INT26100 · Casa Marí')})

    def test_no_se_repite_un_numero_aunque_vaya_en_el_nombre(self):
        self.crear('INT26099', 'Uno')
        self.assertContains(self.crear('', 'INT26099 · Dos'), 'Ya hay otro trabajo con este número.')

    def test_solo_el_numero_no_es_un_nombre(self):
        self.assertContains(self.crear('INT26099', 'INT26099'), 'Escribe también el nombre.')

    def test_al_editar_el_nombre_sale_sin_el_numero(self):
        self.crear('INT26099', 'Casa Pons')
        proyecto = Proyecto.objects.get(numero='INT26099')
        url = reverse('proyecto_editar', args=[proyecto.pk])
        self.assertEqual(self.client.get(url).context['formulario']['nombre'].value(), 'Casa Pons')
        datos = {'nombre': 'Casa Pons', 'tipo': 'INT', 'estado': 'PRO', 'fecha_inicio': '2026-12-01'}
        self.client.post(url, datos | {'numero': 'INT26101'})
        proyecto.refresh_from_db()
        self.assertEqual(proyecto.nombre, 'INT26101 · Casa Pons')
        self.client.post(url, datos | {'numero': ''})
        proyecto.refresh_from_db()
        self.assertEqual((proyecto.numero, proyecto.nombre), ('', 'Casa Pons'))

    def test_demasiado_largo_con_el_numero(self):
        self.assertContains(self.crear('INT26099', 'x' * 145), 'El nombre es demasiado largo')

    def test_dice_cual_es_el_ultimo_numero(self):
        for numero in ('INT26099', 'INT26100.02', 'INT2608'):
            self.crear(numero, 'Casa')
        self.assertContains(self.client.get(reverse('proyecto_crear', args=['intervenciones'])), 'El último es INT26100.02')
        self.assertNotContains(self.client.get(reverse('proyecto_crear', args=['mantenimientos'])), 'El último es')


class ListadoPorNumeroTests(PruebaBase):
    def setUp(self):
        self.client.force_login(self.oficina)
        for numero, nombre in (('INT26100', 'Alfa'), ('', 'Sin número'), ('INT26034.02', 'Beta'), ('INT26034', 'Zeta')):
            Proyecto.objects.create(numero=numero, nombre=con_numero(numero, nombre), tipo='INT')
        self.url = reverse('lista_proyectos', args=['intervenciones'])

    def numeros(self, **datos):
        return [p.numero for p in self.client.get(self.url, datos).context['proyectos']]

    def test_de_entrada_por_numero_de_menor_a_mayor(self):
        self.assertEqual(self.numeros(), ['INT26034', 'INT26034.02', 'INT26100', ''])
        self.assertEqual(self.numeros(orden='-numero'), ['INT26100', 'INT26034.02', 'INT26034', ''])

    def test_los_terminados_tambien(self):
        Proyecto.objects.filter(tipo='INT').update(estado='TER', fecha_fin='2026-12-20')
        self.assertEqual(self.numeros(estado='TER')[0], 'INT26034')
        self.assertContains(self.client.get(self.url, {'estado': 'TER'}), 'Último terminado')

    def test_por_nombre_no_cuenta_el_numero(self):
        self.assertEqual(self.numeros(orden='nombre'), ['INT26100', 'INT26034.02', '', 'INT26034'])

    def test_se_puede_seguir_ordenando_por_la_cita(self):
        self.assertContains(self.client.get(self.url), 'Próxima cita')
        self.assertEqual(self.client.get(self.url, {'orden': 'cita'}).context['orden_actual'], 'cita')


class PasarLosQueYaExistenTests(PruebaBase):
    def test_migracion(self):
        nuevos = [Proyecto.objects.create(numero=n, nombre=t, tipo='INT') for n, t in (
            ('', 'INT26050 - Cala'), ('INT26051', 'Sin prefijo'), ('INT26052', 'INT26052 · Bien'),
            ('', 'INT26052 · Repetido'), ('', 'Casa Marí'), ('', 'INT26053'))]
        import_module('gestion.migrations.0036_numeros_en_su_campo').separar_numeros(apps, None)
        self.assertEqual([(p.numero, p.nombre) for p in Proyecto.objects.filter(pk__in=[n.pk for n in nuevos]).order_by('pk')], [
            ('INT26050', 'INT26050 · Cala'), ('INT26051', 'INT26051 · Sin prefijo'), ('INT26052', 'INT26052 · Bien'),
            ('', 'INT26052 · Repetido'), ('', 'Casa Marí'), ('INT26053', 'INT26053')])
