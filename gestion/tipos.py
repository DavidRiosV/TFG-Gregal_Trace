"""Cómo se llaman las cosas en cada tipo de trabajo. Todos son Proyecto y funcionan igual."""

# Lo que se va cobrando de un trabajo: es lo mismo en todos (modelo Certificacion), con otro nombre
CERTIFICACIONES = {
    'plural': 'Certificaciones', 'singular': 'Certificación', 'la': 'la certificación', 'alguna': 'alguna certificación',
    'cobrado': 'Certificado', 'pendiente': 'Pendiente de certificar',
}
ANTICIPOS = {
    'plural': 'Anticipos', 'singular': 'Anticipo', 'la': 'el anticipo', 'alguna': 'algún anticipo',
    'cobrado': 'En anticipos', 'pendiente': 'Pendiente de cobrar',
}
CUOTAS = {
    'plural': 'Cuotas', 'singular': 'Cuota', 'la': 'la cuota', 'alguna': 'alguna cuota',
    'cobrado': 'En cuotas', 'pendiente': 'Pendiente de cobrar',
}
COBROS = {'OBR': CERTIFICACIONES, 'INT': ANTICIPOS, 'MAN': CUOTAS}


def cobros_de(tipo):
    """Nombres de los cobros de un tipo de trabajo (OBR, INT, MAN)."""
    return COBROS.get(tipo, CERTIFICACIONES)
