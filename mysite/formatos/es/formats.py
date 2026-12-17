# Formato de los números en español de España: punto para los miles (113.570 €) y coma para los
# decimales (1.317,35 €), igual que las gráficas (Intl "es-ES"). Django trae un espacio para los miles.
from django.conf.locale.es.formats import *  # noqa: F401,F403

THOUSAND_SEPARATOR = '.'
DECIMAL_SEPARATOR = ','
NUMBER_GROUPING = 3
