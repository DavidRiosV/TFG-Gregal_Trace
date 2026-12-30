import os
import unicodedata
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from functools import lru_cache

from django.db import models
from django.db.models.signals import post_delete
from django.contrib.auth.models import AbstractUser
from django.conf import settings
from django.dispatch import receiver
from django.utils import timezone

from .tipos import cobros_de

class Usuario(AbstractUser):
    """Usuario que inicia sesión (Sesiones, diapositiva 9).
    Nombre, apellidos, email y contraseña ya vienen de AbstractUser."""
    # Roles de la empresa. Oficial y Peón tienen los mismos permisos (grupo «Operarios»);
    # se separan para saber qué es cada empleado. El 1 era «Operario» y pasa a ser Oficial.
    OFICIAL = 1
    OFICINA = 2
    PEON = 3
    ADMIN = 4
    INGENIERO = 5
    OPERARIO = OFICIAL   # nombre antiguo, para el código que aún lo usa
    ROLES = (
        (OFICIAL, 'Oficial'),
        (PEON, 'Peón'),
        (OFICINA, 'Oficina'),
        (INGENIERO, 'Ingeniero'),
        (ADMIN, 'Administrador'),
    )
    # Los que trabajan en obra: apuntan horas, notas y albaranes
    ROLES_OPERARIO = (OFICIAL, PEON)
    # Los que gestionan. El ingeniero tiene, por ahora, los mismos permisos que Oficina (grupo «Oficina»)
    ROLES_OFICINA = (OFICINA, INGENIERO)
    # Por defecto Oficial (un rol con pocos permisos)
    rol = models.PositiveSmallIntegerField(choices=ROLES, default=OFICIAL)
    # Móvil del empleado, para avisarle por WhatsApp cuando se le agenda un trabajo
    telefono = models.CharField(max_length=20, blank=True)

    def es_operario(self):
        return self.rol in self.ROLES_OPERARIO

    def save(self, *args, **kwargs):
        # El superusuario (python manage.py createsuperuser) siempre tiene el rol de administrador
        if self.is_superuser:
            self.rol = self.ADMIN
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.username} ({self.get_rol_display()})"

# Modelo de operario
class Operario(models.Model):
    usuario = models.OneToOneField(Usuario, on_delete=models.CASCADE)

    def __str__(self):
        return self.usuario.username

# Modelo de oficina
class Oficina(models.Model):
    usuario = models.OneToOneField(Usuario, on_delete=models.CASCADE)

    def __str__(self):
        return self.usuario.username

 #Los proyectos que hay en la web ya sean obras intervencones mantenimientos o urgencias
class Proyecto(models.Model):
    #Los tipos
    TIPOS = [
        ('URG', 'Urgencia'),
        ('OBR', 'Obra'),
        ('INT', 'Intervención'),
        ('MAN', 'Mantenimiento'),
        ('ING', 'Ingeniería'),
    ]
    #Estado del proyecto
    ESTADOS = [
        ('PRE', 'Presupuestado'),   # en estudio: el cliente aún no lo ha aceptado
        ('PRO', 'En proceso'),
        ('TER', 'Terminado'),
        ('REC', 'Rechazado'),       # el cliente dijo que no
    ]
    # Orden en las listas para elegir trabajo: primero los que están en marcha
    ORDEN_ESTADOS = ['PRO', 'PRE', 'TER', 'REC']
    # A qué estados se puede pasar desde cada uno con los botones de la ficha
    PASOS = {'PRE': ['PRO', 'REC'], 'PRO': ['TER'], 'TER': ['PRO'], 'REC': ['PRE']}

    nombre = models.CharField(max_length=150)
    # Número de la intervención en Notion y en la carpeta de OneDrive (INT26087). Con él n8n sabe
    # a qué trabajo va cada cosa. Vacío en los trabajos creados a mano sin número
    numero = models.CharField('Número', max_length=20, blank=True, db_index=True)
    # Cliente del trabajo. Texto libre: al escribirlo se sugieren los clientes que ya existen
    cliente = models.CharField(max_length=150, blank=True)
    tipo = models.CharField(max_length=3, choices=TIPOS, default='OBR')
    descripcion = models.TextField(blank=True)
    fecha_inicio = models.DateField(default=timezone.now)
    fecha_fin = models.DateField(blank=True, null=True)
    estado = models.CharField(max_length=3, choices=ESTADOS, default='PRO')

    # Cuando es una urgencia: en qué se convertirá cuando se termine
    tipo_destino = models.CharField(max_length=3, choices=TIPOS, blank=True)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                   null=True, blank=True, related_name='proyectos_creados')

    # Economía del trabajo (solo Oficina). Lo gastado no se guarda: sale de los apuntes de material y horas
    presupuesto = models.DecimalField('Presupuesto acordado', max_digits=10, decimal_places=2, null=True, blank=True)
    # De qué se ha avisado ya por correo: 0, nada; 80, que se acerca al presupuesto; 100, que lo ha pasado (views/margen.py)
    aviso_margen = models.PositiveSmallIntegerField(default=0, editable=False)
    # Ya no se usa: los ingresos van en su lista, con fecha (modelo Ingreso). La migración 0020 pasó allí lo que había
    ingreso = models.DecimalField('Ingreso', max_digits=10, decimal_places=2, null=True, blank=True)
    # Trabajo subcontratado a Gregal por horas: lo que se ingresa son las horas apuntadas por el precio por hora.
    # Ya no se puede marcar en la ficha; se conserva para los trabajos que lo tuvieran
    subcontratada = models.BooleanField('Subcontratada por horas', default=False)
    precio_hora_subcontrata = models.DecimalField('Precio por hora', max_digits=8, decimal_places=2, null=True, blank=True)

    def esta_terminado(self):
        return self.estado == 'TER'

    def admite_apuntes(self):
        """Horas y material: en marcha, o terminado (siempre queda algo que se olvidó apuntar)."""
        return self.estado in ('PRO', 'TER')

    def lugar_por_estado(self):
        return self.ORDEN_ESTADOS.index(self.estado)

    def es_ingenieria(self):
        """Solo lleva gastos: horas de ingeniero y subcontratas. Sin material, albaranes ni cobros."""
        return self.tipo == 'ING'

    def cobros(self):
        """Cómo se llaman aquí los cobros: certificaciones, anticipos o cuotas.
        Una urgencia usa los nombres del tipo en el que se convertirá."""
        return cobros_de(self.tipo_destino if self.tipo == 'URG' else self.tipo)

    def __str__(self):
        return f"{self.nombre} ({self.get_tipo_display()})"

def dias_texto(fecha):
    """Lo que falta (o lo que ha pasado) hasta una fecha: «hoy», «mañana», «en 4 días», «hace 3 días»."""
    dias = (fecha - timezone.now().date()).days
    if dias == 0:
        return 'hoy'
    if dias == 1:
        return 'mañana'
    if dias == -1:
        return 'ayer'
    if dias > 0:
        return f'en {dias} días'
    return f'hace {-dias} días'


def horas_texto(horas):
    """Horas en decimal (2.5) a texto (2 h 30 min)."""
    minutos = int(round(horas * 60))
    h, m = divmod(minutos, 60)
    if h and m:
        return f'{h} h {m} min'
    if m:
        return f'{m} min'
    return f'{h} h'


@lru_cache(maxsize=10000)
def sin_tildes(texto):
    """«Válvula» -> «valvula». Para que el buscador encuentre igual con o sin tildes ni mayúsculas.
    Recuerda los últimos: los buscadores repasan los mismos nombres una y otra vez."""
    return ''.join(c for c in unicodedata.normalize('NFD', texto) if unicodedata.category(c) != 'Mn').lower()


def clave_nombre(nombre):
    """Para saber si dos nombres son el mismo: sin tildes, mayúsculas ni espacios de más."""
    return ' '.join(sin_tildes(nombre).split())


def buscar_texto(consulta, texto, *campos):
    """Los de la consulta que tienen todas las palabras buscadas entre esos campos, en cualquier orden y sin
    importar tildes («presion fanco» encuentra «Fancoils y grupos de presión»)."""
    palabras = sin_tildes(texto).split()
    if not palabras:
        return consulta
    encontrados = [pk for pk, *valores in consulta.values_list('pk', *campos)
                   if all(p in sin_tildes(' '.join(v or '' for v in valores)) for p in palabras)]
    return consulta.filter(pk__in=encontrados)


def buscar_materiales(materiales, texto):
    """Materiales cuyo nombre o proveedor contiene todas las palabras buscadas, sin importar tildes
    («valvula 1/2» encuentra «Válvula de esfera 1/2"»)."""
    return buscar_texto(materiales, texto, 'nombre', 'proveedor')


#Familias del catálogo (Fontanería, Climatización...): primero se elige la familia y luego el material
class Categoria(models.Model):
    # El código corto (FON, CLI...) es la clave primaria: es lo que viaja en la URL (?categoria=FON)
    codigo = models.CharField(max_length=3, primary_key=True)
    nombre = models.CharField(max_length=60, unique=True)
    orden = models.PositiveSmallIntegerField(default=50)

    class Meta:
        ordering = ['orden', 'nombre']

    def __str__(self):
        return self.nombre

#Tipos de material dentro de una familia (Tuberías, Válvulas, Bombas)
class Tipo(models.Model):
    nombre = models.CharField(max_length=60)
    categoria = models.ForeignKey(Categoria, on_delete=models.PROTECT, related_name='tipos')

    class Meta:
        ordering = ['nombre']
        # Puede haber «Bombas» en Fontanería y en Piscina, pero no dos «Bombas» en la misma familia
        unique_together = ['nombre', 'categoria']

    def __str__(self):
        return f"{self.nombre} ({self.categoria})"

# Puesto con el que antes se apuntaban las subcontratas por horas. Ya no se puede elegir (se añaden por importe
# en la ficha), pero las horas que ya estaban apuntadas se conservan y siguen contando como subcontrata
PUESTO_SUBCONTRATA = 'Hora Subcontrata'
# Puesto de las horas de los trabajos de Ingeniería. Solo se usa en ellos, y no lleva campo
PUESTO_INGENIERO = 'Hora Ingeniero'


#Modelo para los materiales
class Material(models.Model):
    #En que se mide cada material
    UNIDADES = [
        ('UD', 'Unidad'),
        ('M', 'Metro'),
        ('M2', 'Metro cuadrado'),
        ('KG', 'Kilogramo'),
        ('L', 'Litro'),
        ('H', 'Hora'),
    ]

    nombre = models.CharField(max_length=100, unique=True)
    # Familia y tipo son modelos propios para que Oficina pueda crearlos y editarlos desde la web
    # PROTECT: no se puede borrar una familia que aún tiene materiales
    categoria = models.ForeignKey('Categoria', on_delete=models.PROTECT, default='OTR', related_name='materiales')
    # SET_NULL: si se borra un tipo, sus materiales se quedan sin tipo pero no se borran
    tipo = models.ForeignKey('Tipo', on_delete=models.SET_NULL, null=True, blank=True, related_name='materiales')
    unidad = models.CharField(max_length=2, choices=UNIDADES, default='UD')
    precio = models.DecimalField(max_digits=10, decimal_places=2)
    # Proveedor habitual (texto libre con sugerencias de los que ya existen)
    proveedor = models.CharField(max_length=100, blank=True)
    # Clase: separa el material principal de los accesorios y los soportes (para las estadísticas).
    # Vacía en mano de obra y servicios.
    CLASES = [
        ('PRI', 'Material principal'),
        ('ACC', 'Accesorio'),
        ('SOP', 'Soporte'),
    ]
    clase = models.CharField(max_length=3, choices=CLASES, blank=True, default='PRI')
    # Almacén: cuántas unidades quedan en el almacén (0 = no hay). Las horas no tienen stock.
    stock = models.DecimalField('En almacén', max_digits=10, decimal_places=2, default=0)

    def nombre_puesto(self):
        """En las horas, el puesto sin la palabra «Hora»: «Hora Oficial» -> «Oficial»."""
        return self.nombre.removeprefix('Hora ').strip()

    def es_subcontrata(self):
        return self.unidad == 'H' and self.nombre.lower().startswith(PUESTO_SUBCONTRATA.lower())

    def es_ingeniero(self):
        return self.unidad == 'H' and self.nombre == PUESTO_INGENIERO

    def hay_en_almacen(self):
        return self.stock > 0

    def cantidad_texto(self, cantidad):
        # «3 ud», «12,5 m»
        return f'{cantidad.normalize():f}'.replace('.', ',') + ' ' + self.abreviatura()

    def abreviatura(self):
        # Unidad corta para mostrar junto a la cantidad: 2 h, 3 ud, 40 m
        return {'UD': 'ud', 'M': 'm', 'M2': 'm²', 'KG': 'kg', 'L': 'l', 'H': 'h'}.get(self.unidad, '')

    def __str__(self):
        return f"{self.nombre} ({self.get_unidad_display()})"

#Clase para apuntar: qué material se ha gastado, en qué proyecto y quién lo apuntó.
class CampoHora(models.Model):
    """Campo o especialidad de una hora de trabajo (Electricidad, Fontanería...).
    Junto con el puesto (Oficial, Peón...) decide el precio de la hora. Lista propia
    que Oficina crea y borra desde «Precios horas»."""
    nombre = models.CharField(max_length=60, unique=True)

    class Meta:
        ordering = ['nombre']

    def __str__(self):
        return self.nombre


class TarifaHora(models.Model):
    """Precio de una hora según la combinación puesto + campo (Oficial + Electricidad = 32 €/h).
    El puesto es uno de los materiales de horas (unidad «Hora»): Hora Oficial, Hora Peón..."""
    puesto = models.ForeignKey(Material, on_delete=models.CASCADE, related_name='tarifas',
                               limit_choices_to={'unidad': 'H'})
    campo = models.ForeignKey(CampoHora, on_delete=models.CASCADE, related_name='tarifas')
    precio = models.DecimalField(max_digits=8, decimal_places=2)

    class Meta:
        # Una sola tarifa por combinación
        unique_together = ('puesto', 'campo')
        ordering = ['puesto__nombre', 'campo__nombre']

    def __str__(self):
        return f'{self.puesto.nombre} · {self.campo.nombre}: {self.precio} €/h'


def puestos_de_horas():
    """Los puestos con los que se pueden apuntar horas (Oficial, Peón...): todos menos «Subcontrata»
    y menos «Ingeniero», que solo se usa en Ingeniería."""
    return (Material.objects.filter(unidad='H').exclude(nombre__istartswith=PUESTO_SUBCONTRATA)
            .exclude(nombre=PUESTO_INGENIERO).order_by('nombre'))


def puesto_ingeniero():
    """El puesto «Hora Ingeniero». La primera vez que hace falta se crea, a 0 €: el precio lo pone Oficina."""
    familia = 'MOB' if Categoria.objects.filter(pk='MOB').exists() else 'OTR'
    puesto, _ = Material.objects.get_or_create(
        nombre=PUESTO_INGENIERO, defaults={'categoria_id': familia, 'unidad': 'H', 'precio': 0, 'clase': '',
                                           'tipo': Tipo.objects.filter(nombre='Horas', categoria_id=familia).first()})
    return puesto


def precio_hora(puesto, campo):
    """Precio de una hora de ese puesto en ese campo. Si Oficina no ha fijado esa combinación,
    se usa el precio base del puesto (el del material «Hora ...»)."""
    if campo:
        tarifa = TarifaHora.objects.filter(puesto=puesto, campo=campo).first()
        if tarifa:
            return tarifa.precio
    return puesto.precio

def con_iva(importe, iva):
    return (importe * (100 + iva) / 100).quantize(Decimal('0.01'), ROUND_HALF_UP)


class DatosFactura(models.Model):
    """Factura al cliente de un cobro (certificación, anticipo, cuota o ingreso). Va en el propio cobro para no
    apuntar el importe dos veces. Emitida: tiene número. Pagada: tiene además la fecha en que la pagaron."""
    EMITIDA, PAGADA = 'emitida', 'pagada'
    IVAS = [(21, '21 %'), (10, '10 %'), (0, 'Sin IVA (0 %)')]
    factura = models.CharField('Número de factura', max_length=30, blank=True)
    iva = models.PositiveSmallIntegerField('IVA', choices=IVAS, default=21)
    vence = models.DateField('Vencimiento', null=True, blank=True)
    pagada_el = models.DateField('Pagada el', null=True, blank=True)

    class Meta:
        abstract = True

    def estado_factura(self):
        """'emitida', 'pagada' o '' si todavía no tiene factura."""
        if not self.factura:
            return ''
        return self.PAGADA if self.pagada_el else self.EMITIDA

    def vencida(self):
        return self.estado_factura() == self.EMITIDA and self.vence is not None and self.vence < date.today()

    def total_con_iva(self):
        return con_iva(self.importe, self.iva)

    def tipo_cobro(self):
        """Cómo se llama este cobro en las direcciones de las facturas: 'certificacion' o 'ingreso'."""
        return self._meta.model_name


class Certificacion(DatosFactura):
    """Certificación de obra (en intervenciones, «anticipo»; en mantenimientos, «cuota»): lo que se le factura al cliente por el trabajo hecho en un periodo
    (normalmente cada mes). Son los ingresos del trabajo mes a mes."""
    proyecto = models.ForeignKey(Proyecto, on_delete=models.CASCADE, related_name='certificaciones')
    fecha = models.DateField('Fecha', default=timezone.now)
    concepto = models.CharField('Concepto', max_length=120, blank=True)
    importe = models.DecimalField('Importe (€)', max_digits=10, decimal_places=2)
    creada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='+')

    class Meta:
        ordering = ['-fecha', '-pk']
        verbose_name_plural = 'certificaciones'

    def __str__(self):
        return f'{self.proyecto.nombre} · {self.fecha:%d/%m/%Y} · {self.importe} €'


class Ingreso(DatosFactura):
    """Lo que se cobra de un trabajo sin certificaciones (anticipos, cuotas), con su fecha.
    Si el trabajo tiene certificaciones, cuentan ellas y estos ingresos no se suman."""
    proyecto = models.ForeignKey(Proyecto, on_delete=models.CASCADE, related_name='ingresos')
    fecha = models.DateField('Fecha', default=timezone.now)
    concepto = models.CharField('Concepto', max_length=120, blank=True)
    importe = models.DecimalField('Importe (€)', max_digits=10, decimal_places=2)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='+')

    class Meta:
        ordering = ['-fecha', '-pk']

    def __str__(self):
        return f'{self.proyecto.nombre} · {self.fecha:%d/%m/%Y} · {self.importe} €'


class Contacto(models.Model):
    """Datos de un cliente o de un proveedor. Los trabajos y los materiales guardan solo el nombre (texto libre,
    también llega de Notion): el contacto es suyo si se llama igual. Las subcontratas tienen su propia lista."""
    CLIENTE, PROVEEDOR = 'CLI', 'PRO'
    TIPOS = [(CLIENTE, 'Cliente'), (PROVEEDOR, 'Proveedor')]
    tipo = models.CharField(max_length=3, choices=TIPOS)
    nombre = models.CharField('Nombre', max_length=150)
    persona = models.CharField('Persona de contacto', max_length=120, blank=True)
    telefono = models.CharField('Teléfono', max_length=30, blank=True)
    correo = models.EmailField('Correo', blank=True)
    direccion = models.CharField('Dirección', max_length=200, blank=True)

    class Meta:
        ordering = ['nombre']
        constraints = [models.UniqueConstraint(fields=['tipo', 'nombre'], name='contacto_unico')]

    def __str__(self):
        return self.nombre


class PrecioProveedor(models.Model):
    """A qué precio vende un proveedor un material. Un material puede tener varios, para compararlos. El proveedor
    va por su nombre, como en Material.proveedor. El precio de los apuntes sigue siendo Material.precio."""
    material = models.ForeignKey(Material, on_delete=models.CASCADE, related_name='precios_proveedor')
    proveedor = models.CharField('Proveedor', max_length=100)
    precio = models.DecimalField('Precio', max_digits=10, decimal_places=2)
    # Cuándo se compró a ese precio o se apuntó. Vacía si no se sabe
    fecha = models.DateField('Fecha', null=True, blank=True)

    class Meta:
        ordering = ['precio', 'proveedor']
        constraints = [models.UniqueConstraint(fields=['material', 'proveedor'], name='precio_proveedor_unico')]

    def __str__(self):
        return f'{self.material.nombre} · {self.proveedor} · {self.precio} €'


class DatosPago(models.Model):
    """Cuándo se paga una compra (Tesorería). Con plazo en días, el vencimiento se calcula desde la fecha de la factura."""
    INMEDIATO, OTRA_FECHA = '0', 'OTR'
    PLAZOS = [(INMEDIATO, 'Inmediato'), ('30', 'A 30 días'), ('60', 'A 60 días'), (OTRA_FECHA, 'A cuenta u otra fecha')]
    plazo = models.CharField('Cuándo se paga', max_length=3, choices=PLAZOS, blank=True)
    vence = models.DateField('Se paga el', null=True, blank=True)   # solo con OTRA_FECHA
    pagada_el = models.DateField('Pagado el', null=True, blank=True)

    class Meta:
        abstract = True

    def vencimiento(self):
        if self.plazo == self.OTRA_FECHA:
            return self.vence
        return self.fecha + timedelta(days=int(self.plazo)) if self.plazo else None


class Pago(DatosPago):
    """Compra o pago de la empresa (Tesorería): proveedores, Seguridad Social, Hacienda... Solo dice cuándo sale el
    dinero: no cambia el balance de los trabajos, que se hace con los apuntes. El importe es lo que se paga, con IVA."""
    PROVEEDOR = 'PRO'
    TIPOS = [(PROVEEDOR, 'Proveedor'), ('SS', 'Seguridad Social'), ('HAC', 'Hacienda e impuestos'), ('NOM', 'Nóminas'),
             ('OTR', 'Otros')]
    tipo = models.CharField('Tipo', max_length=3, choices=TIPOS, default=PROVEEDOR)
    nombre = models.CharField('A quién', max_length=120)
    numero = models.CharField('Número de factura', max_length=40, blank=True)
    fecha = models.DateField('Fecha', default=timezone.now)
    importe = models.DecimalField('Importe con IVA (€)', max_digits=10, decimal_places=2)
    concepto = models.CharField('Concepto', max_length=120, blank=True)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='+')

    class Meta:
        ordering = ['-fecha', '-pk']

    def __str__(self):
        return f'{self.nombre} · {self.fecha:%d/%m/%Y} · {self.importe} €'


class SaldoBanco(models.Model):
    """Lo que había en la cuenta del banco un día. Cuenta el último: desde él se calcula el saldo previsto."""
    fecha = models.DateField('Fecha', default=timezone.now)
    importe = models.DecimalField('Saldo (€)', max_digits=12, decimal_places=2)

    class Meta:
        ordering = ['-fecha', '-pk']
        verbose_name = 'saldo del banco'
        verbose_name_plural = 'saldos del banco'

    def __str__(self):
        return f'{self.fecha:%d/%m/%Y} · {self.importe} €'


class Subcontrata(models.Model):
    """Empresa que hace parte de un trabajo (pladur, grúa, excavación...). Se elige de esta lista al añadir el gasto."""
    nombre = models.CharField('Nombre', max_length=120, unique=True)
    oficio = models.CharField('A qué se dedica', max_length=120, blank=True)
    telefono = models.CharField('Teléfono', max_length=30, blank=True)
    correo = models.EmailField('Correo', blank=True)

    class Meta:
        ordering = ['nombre']
        verbose_name = 'subcontrata'
        verbose_name_plural = 'subcontratas'

    def __str__(self):
        return self.nombre

    @classmethod
    def buscar_nombre(cls, nombre):
        """La subcontrata con ese nombre, sin importar tildes, mayúsculas ni espacios de más; None si no está."""
        return next((s for s in cls.objects.all() if clave_nombre(s.nombre) == clave_nombre(nombre)), None)


class GastoSubcontrata(DatosPago):
    """Lo que se le paga a otra empresa por hacer parte del trabajo (pladur, albañilería, grúa...).
    Cuenta como gasto desde que se pacta el precio. Al llegar la factura, su importe sustituye al pactado."""
    PACTADO, FACTURA = 'PAC', 'FAC'
    FORMAS = [(PACTADO, 'Precio pactado'), (FACTURA, 'Factura recibida')]
    proyecto = models.ForeignKey(Proyecto, on_delete=models.CASCADE, related_name='subcontratas')
    fecha = models.DateField('Fecha', default=timezone.now)
    empresa = models.ForeignKey(Subcontrata, on_delete=models.PROTECT, related_name='gastos', verbose_name='Empresa')
    concepto = models.CharField('Concepto', max_length=120, blank=True)
    forma = models.CharField('Qué tienes', max_length=3, choices=FORMAS, default=FACTURA)
    importe = models.DecimalField('Importe (€)', max_digits=10, decimal_places=2)   # lo que cuenta como gasto
    # Lo que se pactó: se conserva al llegar la factura, para compararlos. Vacío si se apuntó ya con factura
    iva = models.PositiveSmallIntegerField('IVA', choices=DatosFactura.IVAS, default=21)   # solo para Tesorería
    pactado = models.DecimalField('Precio pactado (€)', max_digits=10, decimal_places=2, null=True, blank=True)
    # Solo si se cobra a un precio fijo por unidad (como un material): el importe es unidades x precio
    unidades = models.DecimalField('Unidades', max_digits=10, decimal_places=2, null=True, blank=True)
    precio_unidad = models.DecimalField('Precio por unidad (€)', max_digits=10, decimal_places=2, null=True, blank=True)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='+')

    class Meta:
        ordering = ['-fecha', '-pk']
        verbose_name = 'gasto de subcontrata'
        verbose_name_plural = 'gastos de subcontrata'

    def __str__(self):
        return f'{self.empresa} · {self.proyecto.nombre} · {self.importe} €'


class Estimacion(models.Model):
    """Lo que Oficina cree que se va a gastar en una parte de un trabajo (pestaña «Presupuestar»): las horas de un
    campo, el material de una familia o las subcontratas. En Balance se compara con lo gastado de verdad."""
    HORAS, MATERIAL, SUBCONTRATAS = 'HOR', 'MAT', 'SUB'
    CLASES = [(HORAS, 'Mano de obra'), (MATERIAL, 'Materiales'), (SUBCONTRATAS, 'Subcontratas')]
    proyecto = models.ForeignKey(Proyecto, on_delete=models.CASCADE, related_name='estimaciones')
    clase = models.CharField(max_length=3, choices=CLASES)
    # Solo en las horas (vacío: horas sin campo, como las de ingeniero)
    campo = models.ForeignKey(CampoHora, on_delete=models.PROTECT, null=True, blank=True, related_name='estimaciones')
    # Solo en el material
    familia = models.ForeignKey(Categoria, on_delete=models.PROTECT, null=True, blank=True, related_name='estimaciones')
    importe = models.DecimalField('Importe', max_digits=10, decimal_places=2)

    def __str__(self):
        return f'{self.campo or self.familia or self.get_clase_display()}: {self.importe} €'


class Consumo(models.Model):
    proyecto = models.ForeignKey(Proyecto, on_delete=models.CASCADE, related_name='consumos')
    material = models.ForeignKey(Material, on_delete=models.PROTECT, related_name='consumos')
    trabajador = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='consumos')
    cantidad = models.DecimalField(max_digits=10, decimal_places=2)
    precio_unitario = models.DecimalField(max_digits=10, decimal_places=2)
    fecha = models.DateField(default=timezone.now)
    # Solo en las horas: campo del trabajo (Electricidad, Fontanería...). Con el puesto decide el precio.
    # PROTECT: no se puede borrar un campo que ya tiene horas apuntadas (se perderían en las estadísticas).
    campo = models.ForeignKey(CampoHora, on_delete=models.PROTECT, null=True, blank=True, related_name='consumos')
    # Material que ha salido del almacén: sus unidades ya están descontadas de Material.stock.
    # Se guarda con existencias.guardar(), que hace la cuenta.
    del_almacen = models.BooleanField('Sale del almacén', default=False)
    # Lo ha apuntado un operario con el trabajo ya terminado y Oficina aún no lo ha visto (views/terminados.py)
    por_ver = models.BooleanField('Por ver', default=False)
    # Cuándo se avisó de ello por correo (lo manda n8n)
    avisado = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        # Estadísticas suma los apuntes de un año; lo que queda por ver se busca en cada Inicio de Oficina
        indexes = [models.Index(fields=['fecha'], name='consumo_fecha'),
                   models.Index(fields=['proyecto'], name='consumo_por_ver', condition=models.Q(por_ver=True))]

    def total(self):
        return self.cantidad * self.precio_unitario

    def descripcion(self):
        """Qué se apuntó: «Tubería PPR 25 mm» o, en las horas, «Hora Oficial · Electricidad»."""
        if self.campo_id:
            return f'{self.material.nombre} · {self.campo.nombre}'
        return self.material.nombre

    def cantidad_texto(self):
        # Las horas como «2 h 30 min»; el resto como «3 ud» o «12,5 m»
        if self.material.unidad == 'H':
            return horas_texto(self.cantidad)
        return self.material.cantidad_texto(self.cantidad)

    def __str__(self):
        return f"{self.cantidad} {self.material.nombre} - {self.proyecto.nombre}"


@receiver(post_delete, sender=Consumo)
def devolver_al_almacen(sender, instance, origin=None, **kwargs):
    """Al borrar un apunte, lo que había salido del almacén vuelve. Si lo que se borra es un trabajo
    ya terminado no vuelve nada: ese material está puesto en la obra."""
    if isinstance(origin, Proyecto) and origin.esta_terminado():
        return
    if instance.del_almacen:
        Material.objects.filter(pk=instance.material_id).update(stock=models.F('stock') + instance.cantidad)


class EnvioMovil(models.Model):
    """Código de cada apunte de horas hecho sin cobertura que ya se ha recibido. El móvil lo crea al apuntar
    y, si lo envía dos veces (perdió la red antes de la respuesta), no se apunta otra vez."""
    codigo = models.UUIDField(unique=True)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    recibido = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return str(self.codigo)


# Citas de un proyecto (visita, entrega, revisión...). Un proyecto puede tener varias
# y los listados se ordenan por la próxima.
class Cita(models.Model):
    proyecto = models.ForeignKey(Proyecto, on_delete=models.CASCADE, related_name='citas')
    fecha = models.DateField()
    # La hora es opcional: hay citas de todo el día
    hora = models.TimeField(blank=True, null=True)
    motivo = models.CharField(max_length=120, blank=True)
    creada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='citas')

    class Meta:
        ordering = ['fecha', 'hora', 'id']
        indexes = [models.Index(fields=['fecha'], name='cita_fecha')]

    def dias(self):
        return dias_texto(self.fecha)

    def es_pasada(self):
        return self.fecha < timezone.now().date()

    def es_cercana(self):
        # Hoy o mañana: se marca en ámbar para que no se pase
        return 0 <= (self.fecha - timezone.now().date()).days <= 1

    def __str__(self):
        return f"Cita de {self.proyecto.nombre} el {self.fecha:%d/%m/%Y}"


# Notas de texto de un proyecto. Las escribe cualquier usuario
class Nota(models.Model):
    proyecto = models.ForeignKey(Proyecto, on_delete=models.CASCADE, related_name='notas')
    # SET_NULL: si se borra el usuario, sus notas se quedan en el proyecto
    autor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='notas')
    texto = models.TextField(max_length=2000)
    fecha = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-fecha', '-id']

    def __str__(self):
        return f"Nota de {self.proyecto.nombre}"


def ruta_albaran(albaran, nombre):
    # Cada albarán se guarda en la carpeta de su proyecto: media/albaranes/proyecto_12/factura.pdf.
    # Los que llegan de OneDrive sin saber aún de qué obra son, en media/albaranes/sin_obra/
    if not albaran.proyecto_id:
        return f'albaranes/sin_obra/{nombre}'
    return f'albaranes/proyecto_{albaran.proyecto_id}/{nombre}'


# Formatos que se aceptan como albarán: el PDF escaneado o una foto hecha con el móvil.
# Para cada extensión, el tipo que se le dice al navegador al abrirlo
FORMATOS_ALBARAN = {
    '.pdf': 'application/pdf',
    '.jpg': 'image/jpeg',
    '.jpeg': 'image/jpeg',
    '.png': 'image/png',
    '.webp': 'image/webp',
    '.heic': 'image/heic',   # fotos del iPhone
    '.heif': 'image/heif',
}


# Albaranes (PDF o foto) y fotos de la obra de un proyecto. Los sube cualquiera; los borra Oficina
class Albaran(models.Model):
    # Vacío solo en los que sube n8n desde OneDrive cuando Claude no ha sabido de qué obra son:
    # esperan en Albaranes > «Sin obra» a que Oficina les asigne el trabajo
    proyecto = models.ForeignKey(Proyecto, on_delete=models.CASCADE, related_name='albaranes', null=True, blank=True)
    archivo = models.FileField(upload_to=ruta_albaran)
    # Proveedor o número de albarán, para reconocerlo sin abrirlo
    descripcion = models.CharField(max_length=120, blank=True)
    # Albarán de un proveedor, informe en PDF o foto de la obra (antes, durante o después del trabajo).
    # En la ficha salen separados y en este orden. Solo los albaranes se leen con Claude
    TIPOS = [
        ('ALB', 'Albarán'),
        ('INF', 'Informe'),
        ('FOT', 'Foto de la obra'),
    ]
    PLURALES = {'ALB': 'Albaranes', 'INF': 'Informes', 'FOT': 'Fotos de la obra'}
    tipo = models.CharField(max_length=3, choices=TIPOS, default='ALB')
    subido_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='albaranes')
    fecha = models.DateTimeField(auto_now_add=True)
    # Id del archivo en OneDrive cuando lo sube n8n: así el mismo archivo no se sube dos veces
    origen = models.CharField(max_length=200, blank=True, db_index=True)
    # Lectura automática de los albaranes (lector.py): Claude saca las líneas y se apuntan solas
    LECTURAS = [
        ('', 'Sin leer'),
        ('PEN', 'Leyendo'),
        ('OK', 'Leído'),
        ('ERR', 'No se ha podido leer'),
    ]
    lectura = models.CharField(max_length=3, choices=LECTURAS, blank=True, default='')
    # Por qué no se ha podido leer (para Oficina)
    lectura_nota = models.CharField(max_length=300, blank=True)
    # Proveedor y número del albarán leídos («SALTOKI 4512»): para no apuntar dos veces el mismo albarán
    # si lo sube un operario y también llega desde OneDrive
    referencia = models.CharField(max_length=120, blank=True, db_index=True)

    class Meta:
        ordering = ['-fecha', '-id']

    def nombre_archivo(self):
        # «albaranes/proyecto_12/factura.pdf» -> «factura.pdf»
        return os.path.basename(self.archivo.name)

    def extension(self):
        # «.pdf», «.jpg»... en minúsculas
        return os.path.splitext(self.archivo.name)[1].lower()

    def es_imagen(self):
        return self.extension() != '.pdf'

    def se_ve_en_navegador(self):
        # Los navegadores no saben enseñar las fotos HEIC del iPhone: esas se descargan
        return self.extension() not in ('.heic', '.heif')

    def tipo_mime(self):
        return FORMATOS_ALBARAN.get(self.extension(), 'application/octet-stream')

    def etiqueta(self):
        # Texto del icono de la lista: PDF o FOTO
        return 'FOTO' if self.es_imagen() else 'PDF'

    def tamano_texto(self):
        # Tamaño del PDF para mostrarlo: «240 KB», «1,3 MB». Vacío si el archivo ya no está
        try:
            tamano = self.archivo.size
        except (OSError, ValueError):
            return ''
        if tamano < 1024 * 1024:
            return f'{max(1, round(tamano / 1024))} KB'
        return f'{tamano / (1024 * 1024):.1f} MB'.replace('.', ',')

    def lineas_por_revisar(self):
        return [linea for linea in self.lineas.all() if linea.estado == 'REV']

    def __str__(self):
        return f"Albarán de {self.proyecto.nombre}" if self.proyecto_id else f"Albarán sin obra ({self.nombre_archivo()})"


# Cada línea que se ha leído de un albarán. Si se reconoce el material del catálogo se apunta sola
# (consumo); si no, se queda «por revisar» hasta que Oficina elige el material o la descarta
class LineaAlbaran(models.Model):
    ESTADOS = [
        ('APU', 'Apuntada'),
        ('REV', 'Por revisar'),
        ('DES', 'Descartada'),
    ]
    albaran = models.ForeignKey(Albaran, on_delete=models.CASCADE, related_name='lineas')
    # Lo que pone el albarán, tal cual («TUBO MULTICAPA 20X2 PEX-AL-PEX»)
    texto = models.CharField(max_length=200)
    referencia = models.CharField(max_length=60, blank=True)
    cantidad = models.DecimalField(max_digits=10, decimal_places=2)
    # Precio por unidad del albarán (sin IVA). Vacío si no lo trae
    precio = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    material = models.ForeignKey(Material, on_delete=models.SET_NULL, null=True, blank=True, related_name='lineas_albaran')
    consumo = models.OneToOneField(Consumo, on_delete=models.SET_NULL, null=True, blank=True, related_name='linea_albaran')
    estado = models.CharField(max_length=3, choices=ESTADOS, default='REV')
    # Si no está en el catálogo: la ficha que ha preparado Claude (apartado «Materiales por revisar»)
    propuesta = models.ForeignKey('PropuestaMaterial', on_delete=models.SET_NULL, null=True, blank=True, related_name='lineas')

    class Meta:
        ordering = ['id']
        # Solo las que están por revisar: el menú las cuenta en cada página y son muy pocas del total
        indexes = [models.Index(fields=['propuesta'], condition=models.Q(estado='REV'), name='linea_por_revisar')]

    def importe(self):
        return self.cantidad * (self.precio or (self.material.precio if self.material else 0))

    def __str__(self):
        return f'{self.cantidad} × {self.texto}'


def clave_albaran(texto, referencia=''):
    """Para comparar líneas de albarán sin que importen mayúsculas, tildes ni espacios de más."""
    return f"{' '.join(sin_tildes(texto).split())}|{' '.join(sin_tildes(referencia).split())}"


class PropuestaMaterial(models.Model):
    """Un material que sale en albaranes y no está en el catálogo, con la ficha que ha rellenado Claude.
    Las líneas iguales de todas las obras comparten propuesta: se decide una sola vez. Deja de estar pendiente
    cuando ninguna de sus líneas está sin material."""
    DECISIONES = [
        ('NUE', 'Nuevo'),
        ('DUD', 'Dudoso'),
    ]
    clave = models.CharField(max_length=300, unique=True)
    texto = models.CharField(max_length=200)
    referencia = models.CharField(max_length=60, blank=True)
    decision = models.CharField(max_length=3, choices=DECISIONES)
    # La ficha: lo que se guardará en Materiales si Oficina la aprueba
    nombre = models.CharField(max_length=100)
    categoria = models.ForeignKey(Categoria, on_delete=models.CASCADE, related_name='+')
    tipo = models.ForeignKey(Tipo, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    unidad = models.CharField(max_length=2, choices=Material.UNIDADES, default='UD')
    clase = models.CharField(max_length=3, choices=Material.CLASES, blank=True)
    precio = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    proveedor = models.CharField(max_length=100, blank=True)
    # Por qué lo ha decidido así y, si duda, los del catálogo que se le parecen
    motivo = models.CharField(max_length=300, blank=True)
    candidatos = models.ManyToManyField(Material, blank=True, related_name='+')
    creada = models.DateTimeField(auto_now_add=True)
    # Cuándo se avisó por correo (solo los dudosos). Vacío: aún no
    avisada = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['categoria__orden', 'nombre']

    def pk_texto(self):
        # Sin el punto de los miles, para los nombres de los campos del formulario
        return str(self.pk)

    def __str__(self):
        return f'{self.nombre} ({self.get_decision_display()})'


class NombreAlbaran(models.Model):
    """Otro nombre de un material: cómo lo llama un proveedor en sus albaranes. Se guarda cuando Oficina dice
    qué material es una línea, para reconocerla sola la próxima vez."""
    clave = models.CharField(max_length=300, unique=True)
    solo_texto = models.CharField(max_length=300, db_index=True)
    texto = models.CharField(max_length=200)
    material = models.ForeignKey(Material, on_delete=models.CASCADE, related_name='nombres_albaran')

    def __str__(self):
        return f'{self.texto} → {self.material.nombre}'


class ParRepetido(models.Model):
    """Dos materiales del catálogo que a Claude le parecen el mismo. Oficina los une o dice que son distintos."""
    uno = models.ForeignKey(Material, on_delete=models.CASCADE, related_name='+')
    otro = models.ForeignKey(Material, on_delete=models.CASCADE, related_name='+')
    motivo = models.CharField(max_length=300, blank=True)
    descartado = models.BooleanField(default=False)

    class Meta:
        unique_together = ('uno', 'otro')
        ordering = ['uno__nombre']

    def __str__(self):
        return f'{self.uno.nombre} = {self.otro.nombre}'


class TrabajoClaude(models.Model):
    """Cada vez que se le pide algo a Claude desde «Materiales por revisar»: cómo ha ido y cuánto ha costado."""
    TIPOS = [
        ('PRE', 'Preparar materiales'),
        ('REP', 'Buscar repetidos'),
    ]
    ESTADOS = [
        ('PEN', 'En marcha'),
        ('OK', 'Terminado'),
        ('ERR', 'No se ha podido terminar'),
    ]
    tipo = models.CharField(max_length=3, choices=TIPOS)
    estado = models.CharField(max_length=3, choices=ESTADOS, default='PEN')
    inicio = models.DateTimeField(default=timezone.now)
    fin = models.DateTimeField(null=True, blank=True)
    # Líneas de albarán miradas (o materiales, al buscar repetidos) y dólares gastados
    lineas = models.PositiveIntegerField(default=0)
    coste = models.DecimalField(max_digits=8, decimal_places=4, default=0)

    class Meta:
        ordering = ['-inicio', '-pk']

    def __str__(self):
        return f'{self.get_tipo_display()} ({self.get_estado_display()})'


class UsoClaude(models.Model):
    """Cada pregunta que la aplicación le hace a Claude, para saber en qué se va el gasto (gestion/uso_claude.py)."""
    FUNCIONES = [
        ('LEE', 'Leer albaranes'),
        ('PRE', 'Preparar materiales'),
        ('REP', 'Buscar repetidos'),
    ]
    fecha = models.DateTimeField(default=timezone.now, db_index=True)
    funcion = models.CharField(max_length=3, choices=FUNCIONES)
    modelo = models.CharField(max_length=60)
    tokens_entrada = models.PositiveIntegerField(default=0)
    tokens_salida = models.PositiveIntegerField(default=0)
    # Dólares. Vacío: no se sabe el precio de ese modelo
    coste = models.DecimalField(max_digits=8, decimal_places=4, null=True, blank=True)

    class Meta:
        ordering = ['-fecha', '-pk']

    def __str__(self):
        return f'{self.get_funcion_display()} ({self.fecha:%d/%m/%Y})'


class Asignacion(models.Model):
    """Agenda de empleados: dónde trabaja un oficial o un peón un día (todo el día, por la mañana
    o por la tarde). La pone Oficina y el empleado la ve en su inicio («Mi semana»)."""
    FRANJAS = [
        ('DIA', 'Todo el día'),
        ('MAN', 'Mañana'),
        ('TAR', 'Tarde'),
    ]
    empleado = models.ForeignKey(Usuario, on_delete=models.CASCADE, related_name='asignaciones')
    proyecto = models.ForeignKey(Proyecto, on_delete=models.CASCADE, related_name='asignaciones')
    fecha = models.DateField()
    franja = models.CharField(max_length=3, choices=FRANJAS, default='DIA')
    nota = models.CharField(max_length=120, blank=True)
    creada_por = models.ForeignKey(Usuario, on_delete=models.SET_NULL, null=True, related_name='asignaciones_creadas')
    # Cuándo se le avisó por WhatsApp (vacío: todavía no se ha avisado)
    avisada = models.DateTimeField(null=True, blank=True)

    class Meta:
        # DIA, MAN y TAR quedan en ese orden también alfabéticamente
        ordering = ['fecha', 'franja', 'id']
        indexes = [models.Index(fields=['fecha'], name='asignacion_fecha')]

    def __str__(self):
        return f"{self.empleado.username} · {self.fecha:%d/%m/%Y} ({self.get_franja_display()}) en {self.proyecto.nombre}"


# ---------------------------------------------------------------------------
# Vehículos de la empresa: kilometraje, revisiones (taller e ITV) y anotaciones
# ---------------------------------------------------------------------------
class Vehiculo(models.Model):
    """Furgoneta o coche de la empresa. Oficina lo da de alta y le asigna un trabajador responsable,
    que lo ve en la web, apunta sus kilómetros y escribe anotaciones."""
    TIPOS = [
        ('FUR', 'Furgoneta'),
        ('COC', 'Coche'),
    ]
    tipo = models.CharField(max_length=3, choices=TIPOS, default='FUR')
    matricula = models.CharField(max_length=15, unique=True)
    modelo = models.CharField(max_length=80)
    # SET_NULL: si se borra al trabajador, el vehículo se queda sin responsable
    responsable = models.ForeignKey(Usuario, on_delete=models.SET_NULL, null=True, blank=True, related_name='vehiculos')
    activo = models.BooleanField(default=True)
    # Cambio de aceite: cada cuántos km toca y a cuántos km se hizo el último (vacío: no se sabe todavía)
    aceite_cada_km = models.PositiveIntegerField(default=15000)
    aceite_ultimo_km = models.PositiveIntegerField(null=True, blank=True)
    # Hasta cuándo valen la ITV y el seguro (vacío: no se sabe todavía)
    itv_hasta = models.DateField(null=True, blank=True)
    seguro_hasta = models.DateField(null=True, blank=True)

    # A partir de cuántos km antes se avisa de que se acerca el cambio de aceite
    AVISO_ACEITE_KM = 1000
    # Cuántos días antes se avisa de que caduca la ITV o el seguro
    AVISO_PAPELES_DIAS = 30

    class Meta:
        ordering = ['-activo', 'matricula']

    def ultimo_kilometraje(self):
        return self.kilometrajes.first()

    def estado_aceite(self, km_actual=None):
        """Cómo va el cambio de aceite: {'estado': 'sin_datos' | 'ok' | 'pronto' | 'pasado', 'proximo': km en que toca,
        'restante': km que faltan (negativo si ya se ha pasado)}."""
        if km_actual is None:
            ultimo = self.ultimo_kilometraje()
            km_actual = ultimo.km if ultimo else None
        if self.aceite_ultimo_km is None or km_actual is None:
            return {'estado': 'sin_datos', 'proximo': None, 'restante': None}
        proximo = self.aceite_ultimo_km + self.aceite_cada_km
        restante = proximo - km_actual
        if restante < 0:
            estado = 'pasado'
        elif restante <= self.AVISO_ACEITE_KM:
            estado = 'pronto'
        else:
            estado = 'ok'
        return {'estado': estado, 'proximo': proximo, 'restante': restante, 'pasado_por': -restante}

    def estado_fecha(self, fecha, nombre):
        """Cómo va una fecha de caducidad (ITV o seguro): {'nombre', 'fecha', 'estado': 'sin_datos' | 'ok' |
        'pronto' (faltan AVISO_PAPELES_DIAS días o menos) | 'pasado', 'dias': días que faltan (negativo si caducó)}."""
        if fecha is None:
            return {'nombre': nombre, 'fecha': None, 'estado': 'sin_datos', 'dias': None}
        dias = (fecha - timezone.now().date()).days
        if dias < 0:
            estado = 'pasado'
        elif dias <= self.AVISO_PAPELES_DIAS:
            estado = 'pronto'
        else:
            estado = 'ok'
        return {'nombre': nombre, 'fecha': fecha, 'estado': estado, 'dias': dias, 'hace': -dias}

    def estado_itv(self):
        return self.estado_fecha(self.itv_hasta, 'ITV')

    def estado_seguro(self):
        return self.estado_fecha(self.seguro_hasta, 'Seguro')

    def avisos_papeles(self):
        """La ITV y el seguro que han caducado o caducan pronto."""
        return [p for p in (self.estado_itv(), self.estado_seguro()) if p['estado'] in ('pasado', 'pronto')]

    def proxima_revision(self):
        return self.revisiones.filter(fecha__gte=timezone.now().date()).order_by('fecha', 'hora').first()

    def __str__(self):
        return f"{self.modelo} ({self.matricula})"


class Kilometraje(models.Model):
    """Lectura del cuentakilómetros en una fecha. Queda guardado quién la apuntó y a qué hora."""
    vehiculo = models.ForeignKey(Vehiculo, on_delete=models.CASCADE, related_name='kilometrajes')
    fecha = models.DateField(default=timezone.now)
    km = models.PositiveIntegerField()
    registrado_por = models.ForeignKey(Usuario, on_delete=models.SET_NULL, null=True, related_name='kilometrajes')
    registrado = models.DateTimeField(auto_now_add=True)

    class Meta:
        # La más reciente primero
        ordering = ['-fecha', '-km', '-id']
        # La última lectura de cada vehículo, para los avisos del cambio de aceite
        indexes = [models.Index(fields=['vehiculo', '-fecha', '-km', '-id'], name='km_ultima_lectura')]

    def __str__(self):
        return f"{self.vehiculo.matricula}: {self.km} km el {self.fecha:%d/%m/%Y}"


class RevisionVehiculo(models.Model):
    """Cita especial de un vehículo: taller o ITV. Sale en el calendario (apartado Vehículos)."""
    TIPOS = [
        ('TAL', 'Taller'),
        ('ITV', 'ITV'),
    ]
    vehiculo = models.ForeignKey(Vehiculo, on_delete=models.CASCADE, related_name='revisiones')
    tipo = models.CharField(max_length=3, choices=TIPOS, default='TAL')
    fecha = models.DateField()
    hora = models.TimeField(blank=True, null=True)
    # Dónde y qué se hace: «Taller Can Toni, cambio de aceite»
    motivo = models.CharField(max_length=120, blank=True)
    creada_por = models.ForeignKey(Usuario, on_delete=models.SET_NULL, null=True, related_name='revisiones_creadas')

    class Meta:
        ordering = ['fecha', 'hora', 'id']

    def dias(self):
        return dias_texto(self.fecha)

    def es_pasada(self):
        return self.fecha < timezone.now().date()

    def es_cercana(self):
        return 0 <= (self.fecha - timezone.now().date()).days <= 1

    def __str__(self):
        return f"{self.get_tipo_display()} de {self.vehiculo.matricula} el {self.fecha:%d/%m/%Y}"


class NotaVehiculo(models.Model):
    """Anotación sobre un vehículo (un golpe, ruidos, ruedas...). La escribe Oficina o su responsable."""
    vehiculo = models.ForeignKey(Vehiculo, on_delete=models.CASCADE, related_name='notas')
    autor = models.ForeignKey(Usuario, on_delete=models.SET_NULL, null=True, related_name='notas_vehiculo')
    texto = models.TextField(max_length=1000)
    fecha = models.DateTimeField(auto_now_add=True)
    # La escribe la aplicación (p. ej. «Responsable: Toni → Joan»). Forma parte del historial: no se borra
    automatica = models.BooleanField(default=False)

    class Meta:
        ordering = ['-fecha', '-id']

    def __str__(self):
        return f"Nota de {self.vehiculo.matricula} ({self.fecha:%d/%m/%Y})"
