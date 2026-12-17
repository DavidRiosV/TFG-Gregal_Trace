"""python manage.py cargar_ejemplo: carga los datos de ejemplo (grupos y datos_ejemplo) y copia
los PDF de los albaranes de ejemplo a media/, donde la web los busca.
Los PDF van en gestion/fixtures/albaranes_ejemplo/ porque la carpeta media/ no se sube a GitHub."""
import shutil
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand

from gestion.models import Albaran

CARPETA = Path(__file__).resolve().parents[2] / 'fixtures' / 'albaranes_ejemplo'


class Command(BaseCommand):
    help = 'Carga los datos de ejemplo y copia sus albaranes a media/.'

    def handle(self, *args, **opciones):
        call_command('loaddata', 'grupos', 'datos_ejemplo')
        copiados = 0
        for albaran in Albaran.objects.all():
            origen = CARPETA / Path(albaran.archivo.name).name
            if origen.exists():
                destino = Path(settings.MEDIA_ROOT) / albaran.archivo.name
                destino.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(origen, destino)
                copiados += 1
        self.stdout.write(self.style.SUCCESS(f'Datos de ejemplo cargados y {copiados} albaranes copiados a media/.'))
