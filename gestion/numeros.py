"""Número de los trabajos: OB26004, INT26034.02, MAN26024... Se guarda en Proyecto.numero y va delante
del nombre («OB26004 · Casa Pons»), así sale igual en todas las páginas, avisos y PDF."""
import re

SEPARADOR = ' · '
# Las letras del tipo, cuatro o cinco cifras y, si es una parte de otro, sus decimales
NUMERO = re.compile(r'(OBR?|INT|MAN|ING|URG)\s?(\d{4,5}(?:\.\d{1,2})?)(?![^\W_]|\.\d)', re.IGNORECASE)
SOBRA = ' \t·-–—_:,.'


def separar_numero(texto):
    """«INT 26087 - Casa Pons» -> («INT26087», «Casa Pons»). Si no empieza por un número, («», texto)."""
    encontrado = NUMERO.match(texto.strip())
    if not encontrado:
        return '', texto.strip()
    return ''.join(encontrado.groups()).upper(), texto.strip()[encontrado.end():].strip(SOBRA)


def sin_numero(numero, nombre):
    """El nombre sin su número delante."""
    if numero and nombre.upper().startswith(numero.upper()):
        resto = nombre[len(numero):]
        if not re.match(r'[^\W_]|\.\d', resto):   # «INT26034.02 · Cala» no es el INT26034
            return resto.strip(SOBRA)
    del_nombre, resto = separar_numero(nombre)
    return resto if numero and del_nombre == numero.upper() else nombre


def con_numero(numero, nombre):
    """El nombre completo, con el número delante una sola vez."""
    return SEPARADOR.join(filter(None, [numero, sin_numero(numero, nombre)]))


def clave_numero(numero):
    """Para ordenar de menor a mayor: INT9, INT26034, INT26034.02, INT26100. None si no tiene número."""
    cifras = [int(n) for n in re.findall(r'\d+', numero)]
    return (cifras, numero) if cifras else None
