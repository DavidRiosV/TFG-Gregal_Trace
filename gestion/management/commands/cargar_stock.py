"""python manage.py cargar_stock: pone las unidades del almacén a los materiales que ya existen.
Lee gestion/fixtures/stock_almacen.json (sacado del Excel «Stock Material Almacén»): una lista de
{"nombre": ..., "unidades": ...}. Busca cada material por su nombre y le cambia solo el stock;
no crea ni borra materiales ni toca precios. Se puede pasar otro archivo: cargar_stock otro.json"""
import json
from decimal import Decimal
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from gestion.models import Material

ARCHIVO = Path(__file__).resolve().parents[2] / 'fixtures' / 'stock_almacen.json'


class Command(BaseCommand):
    help = 'Carga las unidades del almacén (stock_almacen.json) en los materiales que ya existen.'

    def add_arguments(self, parser):
        parser.add_argument('archivo', nargs='?', default=str(ARCHIVO))

    def handle(self, *args, **opciones):
        ruta = Path(opciones['archivo'])
        if not ruta.exists():
            raise CommandError(f'No encuentro {ruta}.')
        filas = json.loads(ruta.read_text(encoding='utf-8'))
        cambiados, sin_encontrar = 0, []
        with transaction.atomic():
            for fila in filas:
                unidades = Decimal(str(fila['unidades']))
                if unidades < 0:
                    raise CommandError(f'«{fila["nombre"]}» tiene unidades negativas.')
                if Material.objects.filter(nombre=fila['nombre']).exclude(unidad='H').update(stock=unidades):
                    cambiados += 1
                else:
                    sin_encontrar.append(fila['nombre'])
        self.stdout.write(self.style.SUCCESS(f'Unidades cargadas en {cambiados} materiales.'))
        if sin_encontrar:
            self.stdout.write(self.style.WARNING(f'{len(sin_encontrar)} sin encontrar en el catálogo:'))
            for nombre in sin_encontrar:
                self.stdout.write(f'  - {nombre}')
