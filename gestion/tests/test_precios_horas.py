"""Material/Precios > Horas: todos los precios en una tabla (puestos en filas, campos en columnas) que se guarda de una vez."""
from decimal import Decimal

from django.urls import reverse

from gestion.models import CampoHora, Material, precio_hora, puesto_ingeniero, TarifaHora

from .base import PruebaBase


class TablaDePreciosDeHoras(PruebaBase):
    def setUp(self):
        self.client.force_login(self.oficina)
        self.url = reverse('precios_horas')
        self.fontaneria = CampoHora.objects.get(nombre='Fontanería')
        self.ingeniero = puesto_ingeniero()
        TarifaHora.objects.create(puesto=self.hora_oficial, campo=self.electricidad, precio=Decimal('35'))

    def casilla(self, puesto, campo):
        return f'precio_{puesto.pk}_{campo.pk}'

    def guardar(self, **cambios):
        """Envía la tabla entera, como el navegador, con esos cambios."""
        datos = {'accion': 'precios'}
        for fila in self.client.get(self.url).context['filas']:
            datos[fila['base']['nombre']] = fila['base']['valor']
            datos |= {c['nombre']: c['valor'] for c in fila['casillas']}
        self.assertFalse(set(cambios) - set(datos))
        return self.client.post(self.url, datos | cambios, follow=True)

    def test_cada_puesto_es_una_fila_con_todos_los_campos(self):
        respuesta = self.client.get(self.url)
        filas = {f['puesto'].nombre_puesto(): f for f in respuesta.context['filas']}
        self.assertEqual(list(filas), ['Oficial', 'Peón', 'Ingeniero'])
        self.assertEqual(len(filas['Oficial']['casillas']), CampoHora.objects.count())
        valores = {c['campo'].nombre: c['valor'] for c in filas['Oficial']['casillas']}
        self.assertEqual((filas['Oficial']['base']['valor'], valores['Electricidad'], valores['Fontanería']), ('32,00', '35,00', ''))
        # El ingeniero no va por campos
        self.assertEqual(filas['Ingeniero']['casillas'], [])

    def test_se_guardan_todos_los_cambios_a_la_vez(self):
        respuesta = self.guardar(**{
            f'base_{self.hora_peon.pk}': '26', f'base_{self.ingeniero.pk}': '45.5',
            self.casilla(self.hora_oficial, self.electricidad): '36',
            self.casilla(self.hora_oficial, self.fontaneria): '34,50'})
        self.assertRedirects(respuesta, self.url)
        self.assertContains(respuesta, '4 precios cambiados')
        self.hora_peon.refresh_from_db()
        self.assertEqual(self.hora_peon.precio, Decimal('26'))
        self.assertEqual(puesto_ingeniero().precio, Decimal('45.5'))
        self.assertEqual(precio_hora(self.hora_oficial, self.electricidad), Decimal('36'))
        self.assertEqual(precio_hora(self.hora_oficial, self.fontaneria), Decimal('34.5'))

    def test_vaciar_una_casilla_vuelve_al_precio_base(self):
        self.guardar(**{self.casilla(self.hora_oficial, self.electricidad): ''})
        self.assertFalse(TarifaHora.objects.exists())
        self.assertEqual(precio_hora(self.hora_oficial, self.electricidad), Decimal('32'))

    def test_sin_cambios_lo_dice(self):
        self.assertContains(self.guardar(), 'No había ningún precio cambiado')

    def test_un_precio_mal_escrito_no_guarda_nada_y_se_ve_cual_es(self):
        casilla = self.casilla(self.hora_oficial, self.electricidad)
        for mal in ('-1', 'caro', '9999999', '1.234', 'NaN'):
            with self.subTest(mal):
                respuesta = self.guardar(**{casilla: mal, f'base_{self.hora_peon.pk}': '99'})
                self.assertEqual(respuesta.status_code, 200)
                malas = [c for f in respuesta.context['filas'] for c in [f['base'], *f['casillas']] if c['mal']]
                self.assertEqual([(c['nombre'], c['valor']) for c in malas], [(casilla, mal)])
                self.assertEqual(precio_hora(self.hora_oficial, self.electricidad), Decimal('35'))
                self.hora_peon.refresh_from_db()
                self.assertEqual(self.hora_peon.precio, Decimal('25'))
        # El precio base no puede quedarse vacío
        self.assertTrue(self.guardar(**{f'base_{self.hora_peon.pk}': ''}).context['filas'][1]['base']['mal'])

    def test_crear_y_quitar_puestos_y_campos(self):
        self.client.post(self.url, {'accion': 'puesto', 'nombre': 'Encargado', 'precio': '40'})
        self.client.post(self.url, {'accion': 'campo', 'nombre': 'Domótica'})
        respuesta = self.client.get(self.url)
        self.assertEqual([f['puesto'].nombre_puesto() for f in respuesta.context['filas']], ['Encargado', 'Oficial', 'Peón', 'Ingeniero'])
        self.assertContains(respuesta, 'Domótica')
        self.client.post(reverse('puesto_eliminar', args=[Material.objects.get(nombre='Hora Encargado').pk]))
        self.client.post(reverse('campo_hora_eliminar', args=[CampoHora.objects.get(nombre='Domótica').pk]))
        self.assertNotIn('Domótica', [c.nombre for c in self.client.get(self.url).context['campos']])
        self.assertFalse(Material.objects.filter(nombre='Hora Encargado').exists())
        # Repetido: se queda abierto con el aviso
        respuesta = self.client.post(self.url, {'accion': 'puesto', 'nombre': 'Oficial', 'precio': '40'})
        self.assertContains(respuesta, 'Ya existe ese puesto')
        self.assertEqual(respuesta.context['abierto'], 'puesto')

    def test_un_trabajador_no_puede(self):
        self.client.force_login(self.oficial)
        self.client.post(self.url, {'accion': 'precios', f'base_{self.hora_peon.pk}': '1'})
        self.hora_peon.refresh_from_db()
        self.assertEqual(self.hora_peon.precio, Decimal('25'))
