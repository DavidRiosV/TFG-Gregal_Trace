"""Lee los albaranes que se quedaron a medias o fallaron (por ejemplo, si se reinició el servidor
mientras se leían o no había conexión con Claude).

    python manage.py leer_albaranes           # los que están «leyendo» o con error
    python manage.py leer_albaranes --id 12   # uno en concreto
"""
from django.core.management.base import BaseCommand, CommandError

from gestion.lector import leer_albaran, lectura_activada
from gestion.models import Albaran


class Command(BaseCommand):
    help = 'Lee con Claude los albaranes pendientes o con error y apunta su material.'

    def add_arguments(self, parser):
        parser.add_argument('--id', type=int, help='Leer solo el albarán con este id')

    def handle(self, *args, **opciones):
        if not lectura_activada():
            raise CommandError('Falta ANTHROPIC_API_KEY en el .env')
        albaranes = Albaran.objects.filter(tipo='ALB').select_related('proyecto', 'subido_por')
        albaranes = albaranes.filter(pk=opciones['id']) if opciones['id'] else albaranes.filter(lectura__in=['PEN', 'ERR'])
        for albaran in albaranes:
            nombre = str(albaran)
            resultado = leer_albaran(albaran)
            if not Albaran.objects.filter(pk=albaran.pk).exists():
                self.stdout.write(f'{nombre}: descartado (no es un albarán o estaba repetido)')
                continue
            albaran.refresh_from_db()
            if albaran.lectura == 'OK' and resultado:
                self.stdout.write(f'{albaran}: {resultado[0]} apuntadas, {resultado[1]} por revisar')
            else:
                self.stdout.write(self.style.WARNING(f'{albaran}: {albaran.lectura_nota}'))
