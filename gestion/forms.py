import os
from datetime import date

from decimal import Decimal, ROUND_HALF_UP
from calendar import monthrange

from django import forms
from django.db import transaction
from django.core.validators import MaxLengthValidator
from django.contrib.auth.password_validation import validate_password

from . import existencias
from .models import clave_nombre, Contacto, Asignacion, Certificacion, GastoSubcontrata, Ingreso, Kilometraje, NotaVehiculo, RevisionVehiculo, Vehiculo, Albaran, CampoHora, Categoria, Cita, Consumo, Estimacion, Material, Nota, Proyecto, Tipo, Usuario, FORMATOS_ALBARAN, buscar_materiales, puestos_de_horas, PUESTO_SUBCONTRATA, sin_tildes, Subcontrata, Pago, SaldoBanco
from .numeros import clave_numero, con_numero, separar_numero, sin_numero
from .tipos import CERTIFICACIONES


def limpiar_texto(texto):
    # Quita espacios de sobra y pone la primera letra en mayúscula: «  hotel   son vida » -> «Hotel son vida»
    texto = ' '.join(texto.split())
    return texto[:1].upper() + texto[1:]


def limpiar_cliente(cliente):
    # Si ya existe el mismo cliente con otras mayúsculas («juan pérez» y «Juan Pérez»), se usa el que ya existe
    cliente = limpiar_texto(cliente)
    if cliente:
        existente = (Proyecto.objects.filter(cliente__iexact=cliente).values_list('cliente', flat=True).first()
                     or Contacto.objects.filter(tipo=Contacto.CLIENTE, nombre__iexact=cliente).values_list('nombre', flat=True).first())
        if existente:
            return existente
    return cliente


class UrgenciaForm(forms.ModelForm):
    class Meta:
        model = Proyecto
        fields = ['nombre', 'cliente', 'tipo_destino', 'descripcion']
        labels = {
            'nombre': 'Nombre o dirección del trabajo',
            'cliente': 'Cliente',
            'tipo_destino': '¿En qué se convertirá al terminarla?',
            'descripcion': 'Descripción',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Solo puede convertirse en Obra, Intervención o Mantenimiento, y es obligatorio
        self.fields['tipo_destino'].choices = [
            ('', 'Elige una opción'),
            ('OBR', 'Obra'),
            ('INT', 'Intervención'),
            ('MAN', 'Mantenimiento'),
        ]
        self.fields['tipo_destino'].required = True

    def clean_cliente(self):
        return limpiar_cliente(self.cleaned_data['cliente'])

class ProyectoForm(forms.ModelForm):
    class Meta:
        model = Proyecto
        fields = ['numero', 'nombre', 'cliente', 'tipo', 'descripcion', 'fecha_inicio', 'fecha_fin', 'estado']
        labels = {
            'numero': 'Número',
            'nombre': 'Nombre o dirección',
            'cliente': 'Cliente',
            'tipo': 'Tipo',
            'descripcion': 'Descripción',
            'fecha_inicio': 'Fecha de inicio',
            'fecha_fin': 'Fecha de fin',
            'estado': 'Estado',
        }
        help_texts = {
            'cliente': 'Elige uno de la lista o escribe uno nuevo.',
            'numero': 'El de Notion y la carpeta de OneDrive. Con él se le suben solos los albaranes.',
            'nombre': 'Sin el número: sale solo delante.',
        }
        widgets = {
            # list= une el campo con el <datalist> de clientes que ya existen (sugerencias al escribir)
            'cliente': forms.TextInput(attrs={'list': 'clientes', 'autocomplete': 'off'}),
            'descripcion': forms.Textarea(attrs={'rows': 4}),
            'fecha_inicio': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'fecha_fin': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
        }

    def __init__(self, *args, nuevo=False, tipo='', **kwargs):
        super().__init__(*args, **kwargs)
        # El nombre se guarda con el número delante, pero aquí se escriben por separado
        if self.instance.pk:
            self.initial['nombre'] = sin_numero(self.instance.numero, self.instance.nombre)
        if nuevo:
            ultimo = max(filter(clave_numero, Proyecto.objects.filter(tipo=tipo).values_list('numero', flat=True)),
                         key=clave_numero, default='')
            if ultimo:
                self.fields['numero'].help_text += f' El último es {ultimo}.'
            # Un trabajo nuevo: el tipo lo pone la vista (según el listado) y no lleva fecha de fin.
            # Empieza en proceso o, si el cliente aún no lo ha aceptado, presupuestado
            for campo in ('tipo', 'fecha_fin'):
                del self.fields[campo]
            self.fields['estado'].choices = [e for e in Proyecto.ESTADOS if e[0] in ('PRO', 'PRE')][::-1]
            self.fields['estado'].required = False
            self.fields['estado'].help_text = 'Presupuestado: el cliente aún no lo ha aceptado.'

    def clean_cliente(self):
        return limpiar_cliente(self.cleaned_data['cliente'])

    def clean_estado(self):
        return self.cleaned_data['estado'] or 'PRO'

    def clean_numero(self):
        # «int 26087» -> «INT26087». Si se ha dejado vacío pero está escrito en el nombre, se coge de ahí.
        # Dos trabajos no pueden tener el mismo número
        numero = ''.join(self.cleaned_data['numero'].split()).upper()
        if not numero:
            numero = separar_numero(self.data.get(self.add_prefix('nombre'), ''))[0]
        if numero and Proyecto.objects.filter(numero=numero).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError('Ya hay otro trabajo con este número.')
        return numero

    def clean(self):
        super().clean()

        fecha_inicio = self.cleaned_data.get('fecha_inicio')
        fecha_fin = self.cleaned_data.get('fecha_fin')
        estado = self.cleaned_data.get('estado')

        # El número, delante del nombre una sola vez
        numero, nombre = self.cleaned_data.get('numero', ''), self.cleaned_data.get('nombre')
        if nombre:
            if numero and not sin_numero(numero, nombre):
                self.add_error('nombre', 'Escribe también el nombre.')
            elif len(con_numero(numero, nombre)) > 150:
                self.add_error('nombre', f'El nombre es demasiado largo: con el número caben {150 - len(con_numero(numero, "")) - 3} letras.')
            else:
                self.cleaned_data['nombre'] = con_numero(numero, nombre)

        if fecha_inicio and fecha_fin and fecha_fin < fecha_inicio:
            self.add_error('fecha_fin', 'La fecha de fin no puede ser anterior a la de inicio.')

        if estado == 'TER' and not fecha_fin:
            self.add_error('fecha_fin', 'Un proyecto terminado necesita fecha de fin.')

        if estado == 'PRO' and fecha_fin:
            self.add_error('fecha_fin', 'Un proyecto en proceso no lleva fecha de fin. Déjala vacía o márcalo como terminado.')

        if estado in ('PRE', 'REC'):
            if fecha_fin:
                self.add_error('fecha_fin', f'Un trabajo {dict(Proyecto.ESTADOS)[estado].lower()} no lleva fecha de fin. Déjala vacía.')
            if self.cleaned_data.get('tipo') == 'URG':
                self.add_error('estado', 'Una urgencia no puede estar presupuestada ni rechazada.')

        return self.cleaned_data


# ---------------------------------------------------------------------------
# Apuntes de horas y de material
# ---------------------------------------------------------------------------
class ApunteForm(forms.ModelForm):
    """Base de los dos formularios de apuntar: mismos campos y misma validación."""
    class Meta:
        model = Consumo
        fields = ['material', 'cantidad', 'fecha']
        labels = {
            'material': 'Material',
            'cantidad': 'Cantidad',
            'fecha': 'Fecha',
        }
        widgets = {
            'cantidad': forms.NumberInput(attrs={'step': '0.01', 'min': '0.01', 'inputmode': 'decimal'}),
            'fecha': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
        }

    def clean(self):
        super().clean()
        cantidad = self.cleaned_data.get('cantidad')
        material = self.cleaned_data.get('material')
        if cantidad is not None and cantidad <= 0:
            self.add_error('cantidad', 'La cantidad tiene que ser mayor que 0.')
        elif cantidad is not None and material and material.unidad == 'H':
            # Horas: de 15 en 15 minutos y como mucho 24 h
            if cantidad > 24:
                self.add_error('cantidad', 'No se pueden apuntar más de 24 horas en un apunte.')
            elif (cantidad * 4) % 1 != 0:
                self.add_error('cantidad', 'Las horas se apuntan en tramos de 15 minutos.')
        return self.cleaned_data


class HorasForm(ApunteForm):
    """Apuntar horas de trabajo: puesto (Oficial, Pareja, Peón...), campo
    (Electricidad, Fontanería...) y cuánto tiempo. El precio sale de la combinación puesto + campo."""

    class Meta(ApunteForm.Meta):
        fields = ['material', 'campo', 'cantidad', 'fecha']
        labels = dict(ApunteForm.Meta.labels, campo='Campo')

    def __init__(self, *args, puesto_fijo=None, **kwargs):
        # puesto_fijo: los oficiales y peones no eligen puesto, se apunta el de su rol.
        # Aunque alguien cambie el formulario a mano, se pone siempre ese puesto.
        instancia = kwargs.get('instance')
        if instancia and instancia.pk and instancia.material.es_ingeniero():
            puesto_fijo = instancia.material   # las horas de ingeniero siguen siéndolo al corregirlas
        if puesto_fijo and args and args[0] is not None:
            datos = args[0].copy()
            datos['material'] = puesto_fijo.pk
            args = (datos,) + args[1:]
        super().__init__(*args, **kwargs)
        self.puesto_fijo = puesto_fijo
        horas = puestos_de_horas()
        if self.instance.pk and self.instance.material.es_subcontrata():
            # Un apunte antiguo de subcontrata por horas se puede seguir corrigiendo
            horas = Material.objects.filter(unidad='H').order_by('nombre')
        if puesto_fijo:
            horas = Material.objects.filter(pk=puesto_fijo.pk)
            self.initial['material'] = puesto_fijo.pk
        # Botones de opción en vez de desplegable, sin la opción vacía «---------»
        self.fields['material'].widget = forms.RadioSelect()
        self.fields['material'].empty_label = None
        # En los botones sale «Oficial», «Pareja» y «Peón» en vez de «Hora Oficial (Hora)»
        self.fields['material'].label_from_instance = lambda material: material.nombre_puesto()
        self.fields['material'].queryset = horas
        self.fields['material'].label = 'Puesto'
        self.fields['material'].error_messages['invalid_choice'] = (
            'Este puesto no se puede apuntar por horas. Las subcontratas se añaden en la ficha del trabajo, con su importe.')
        if puesto_fijo:
            # El puesto va oculto: la plantilla solo lo enseña como texto
            self.fields['material'].widget = forms.HiddenInput()

        # Campo del trabajo, también con botones. Obligatorio en cuanto Oficina ha creado alguno
        # (primero el widget y luego la consulta: al poner la consulta se pasan las opciones al widget)
        campos = CampoHora.objects.all()
        if puesto_fijo and puesto_fijo.es_ingeniero():
            campos = CampoHora.objects.none()   # en Ingeniería no hay campos (Electricidad, Fontanería...)
        self.fields['campo'].widget = forms.RadioSelect()
        self.fields['campo'].empty_label = None
        self.fields['campo'].queryset = campos
        self.fields['campo'].required = campos.exists()
        self.fields['campo'].error_messages['required'] = 'Elige el campo del trabajo.'

        # La cantidad la escribe el selector de horas y minutos (main.js)
        self.fields['cantidad'].widget = forms.HiddenInput()
        if not self.is_bound and not self.instance.pk:
            self.initial['cantidad'] = 1
            if horas:
                # Si la vista no ha propuesto un puesto (el del rol del empleado), el primero
                self.initial.setdefault('material', horas[0].pk)


class ConsumoForm(ApunteForm):
    """Apuntar material (Oficina). Se le pasan la familia, el tipo y lo buscado para filtrar
    la lista, igual que el formulario que recibe datos extra (Sesiones, diapositivas 26-27)."""

    # Materiales que se enseñan de una vez para elegir
    MAXIMO = 200

    class Meta(ApunteForm.Meta):
        fields = ApunteForm.Meta.fields + ['del_almacen']
        labels = dict(ApunteForm.Meta.labels, del_almacen='Sale del almacén')
        help_texts = {'del_almacen': 'Se descuenta de las unidades que quedan.'}

    def __init__(self, *args, categoria=None, tipo=None, busqueda=None, **kwargs):
        super().__init__(*args, **kwargs)
        # Lo que este apunte ya había sacado del almacén cuenta como disponible al corregirlo
        apunte = self.instance
        self.sacado = {apunte.material_id: apunte.cantidad} if apunte.pk and apunte.del_almacen else {}
        # Lo que entró por un albarán se compró para el trabajo: no sale del almacén
        if apunte.pk and hasattr(apunte, 'linea_albaran'):
            del self.fields['del_almacen']
        materiales = Material.objects.exclude(unidad='H').select_related('tipo').order_by('tipo__nombre', 'nombre')
        if busqueda:
            # El buscador mira en todo el catálogo, sin importar la familia
            materiales = buscar_materiales(materiales, busqueda)
        elif categoria:
            materiales = materiales.filter(categoria=categoria)
            if tipo:
                materiales = materiales.filter(tipo=tipo)
        else:
            # Sin familia ni búsqueda todavía no se ofrece nada
            materiales = materiales.none()
        self.fields['material'].queryset = materiales

        # Para la plantilla: los materiales agrupados por tipo (Tuberías, Válvulas...)
        # Como mucho MAXIMO: con una familia de miles, la página pesaba demasiado. El que esté elegido sale siempre
        self.agrupados = {}
        ofrecidos = list(materiales[:self.MAXIMO])
        self.sin_ensenar = max(materiales.count() - self.MAXIMO, 0) if len(ofrecidos) == self.MAXIMO else 0
        elegido = str(self['material'].value() or '')
        if self.sin_ensenar and elegido.isdecimal() and all(str(m.pk) != elegido for m in ofrecidos):
            ofrecidos = [*materiales.filter(pk=elegido), *ofrecidos]
        for material in ofrecidos:
            nombre_tipo = material.tipo.nombre if material.tipo else 'Otros'
            self.agrupados.setdefault(nombre_tipo, []).append(material)
            disponible = self.disponible(material)
            material.disponible = material.cantidad_texto(disponible) if disponible > 0 else ''
        # Si solo hay un material posible, se deja marcado
        if len(ofrecidos) == 1 and not self.is_bound and not self.instance.pk:
            self.initial['material'] = ofrecidos[0].pk

    def disponible(self, material):
        return material.stock + self.sacado.get(material.pk, 0)

    def clean(self):
        super().clean()
        material, cantidad = self.cleaned_data.get('material'), self.cleaned_data.get('cantidad')
        if self.cleaned_data.get('del_almacen') and material and cantidad and cantidad > self.disponible(material):
            self.add_error('cantidad', existencias.aviso(material, self.disponible(material)))
        return self.cleaned_data


# ---------------------------------------------------------------------------
# Notas, albaranes y citas del proyecto
# ---------------------------------------------------------------------------
class NotaForm(forms.ModelForm):
    class Meta:
        model = Nota
        fields = ['texto']
        labels = {'texto': 'Nueva observación'}
        error_messages = {'texto': {'required': 'La observación está vacía.'}}
        widgets = {
            'texto': forms.Textarea(attrs={'rows': 3, 'maxlength': 2000,
                                           'placeholder': 'Algo que deba saber el resto: acceso, llaves, lo que falta...'}),
        }


def cabecera_valida(extension, cabecera):
    # ¿Los primeros bytes del archivo son los de su formato? Así no vale cambiarle la extensión a cualquier archivo
    if extension == '.pdf':
        return cabecera.startswith(b'%PDF-')
    if extension in ('.jpg', '.jpeg'):
        return cabecera.startswith(b'\xff\xd8\xff')
    if extension == '.png':
        return cabecera.startswith(b'\x89PNG\r\n\x1a\n')
    if extension == '.webp':
        return cabecera[:4] == b'RIFF' and cabecera[8:12] == b'WEBP'
    if extension in ('.heic', '.heif'):
        return cabecera[4:8] == b'ftyp'
    return False


class VariosArchivos(forms.FileInput):
    # Deja elegir varios archivos a la vez. La vista valida cada uno con su propio AlbaranForm
    allow_multiple_selected = True

    def value_from_datadict(self, data, files, name):
        # Un archivo, no la lista: al formulario siempre le llega de uno en uno
        return files.get(name)


class AlbaranForm(forms.ModelForm):
    # Subir un albarán a un proyecto (todos los usuarios): el PDF o una foto hecha con el móvil
    TAMANO_MAXIMO = 10 * 1024 * 1024   # 10 MB
    # Cuántos archivos se pueden subir de una vez (entre todos, 95 MB: lo comprueba main.js antes de enviarlos)
    MAXIMO_ARCHIVOS = 20

    class Meta:
        model = Albaran
        fields = ['tipo', 'archivo', 'descripcion']
        labels = {
            'tipo': 'Qué es',
            'archivo': 'Archivo (PDF o foto)',
            'descripcion': 'Descripción',
        }
        widgets = {
            # accept: solo se ofrecen PDF e imágenes; en el móvil sale también la opción de hacer una foto
            'archivo': VariosArchivos(attrs={'accept': 'application/pdf,.pdf,image/*,.heic,.heif'}),
            'tipo': forms.RadioSelect(),
        }
        error_messages = {'archivo': {'required': 'Elige el PDF o la foto.'}}

    def clean_archivo(self):
        archivo = self.cleaned_data['archivo']
        # Se comprueba la extensión, el tamaño y que el contenido sea de verdad de ese tipo
        extension = os.path.splitext(archivo.name)[1].lower()
        if extension not in FORMATOS_ALBARAN:
            raise forms.ValidationError('Solo se pueden subir PDF o fotos (JPG, PNG, WEBP o HEIC).')
        if archivo.size > self.TAMANO_MAXIMO:
            raise forms.ValidationError('El archivo ocupa más de 10 MB. Prueba con una foto o un escaneo de menos calidad.')
        cabecera = archivo.read(16)
        archivo.seek(0)
        if not cabecera_valida(extension, cabecera):
            raise forms.ValidationError('El archivo no es un PDF ni una foto válida.')
        # «tipo» va antes en fields: aquí ya está comprobado
        if self.cleaned_data.get('tipo') == 'INF' and extension != '.pdf':
            raise forms.ValidationError('Los informes tienen que ser PDF.')
        return archivo

    def clean_descripcion(self):
        return ' '.join(self.cleaned_data['descripcion'].split())


class CitaForm(forms.ModelForm):
    class Meta:
        model = Cita
        fields = ['fecha', 'hora', 'motivo']
        labels = {
            'fecha': 'Fecha',
            'hora': 'Hora',
            'motivo': 'Motivo',
        }
        widgets = {
            'fecha': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'hora': forms.TimeInput(attrs={'type': 'time'}, format='%H:%M'),
            'motivo': forms.TextInput(attrs={'placeholder': 'Visita, entrega, revisión...', 'maxlength': 120}),
        }
        error_messages = {'fecha': {'required': 'Elige el día de la cita.'}}

    def clean_motivo(self):
        return limpiar_texto(self.cleaned_data['motivo'])


PLURALES = [('OBR', 'Obras'), ('INT', 'Intervenciones'), ('MAN', 'Mantenimientos'), ('URG', 'Urgencias'), ('ING', 'Ingeniería')]


def agrupar_por_tipo(trabajos):
    """[('Obras', [trabajos]), ...] sin los tipos vacíos. Dentro de cada tipo se conserva el orden que traían."""
    trabajos = list(trabajos)
    grupos = [(plural, [t for t in trabajos if t.tipo == tipo]) for tipo, plural in PLURALES]
    return [(plural, suyos) for plural, suyos in grupos if suyos]


def trabajos_agrupados(trabajos):
    """Opciones del desplegable de trabajos, agrupadas por tipo y con el cliente al lado."""
    return [('', 'Elige el trabajo…')] + [
        (plural, [(t.pk, t.nombre + (f' · {t.cliente}' if t.cliente else '')) for t in suyos])
        for plural, suyos in agrupar_por_tipo(trabajos)]


class CitaGestionForm(CitaForm):
    # Cita desde el apartado Citas (Oficina): además del día, la hora y el motivo, se elige el trabajo

    class Meta(CitaForm.Meta):
        fields = ['proyecto', 'fecha', 'hora', 'motivo']
        labels = dict(CitaForm.Meta.labels, proyecto='Trabajo')
        error_messages = dict(CitaForm.Meta.error_messages, proyecto={'required': 'Elige a qué trabajo va la cita.'})

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Se ofrecen los trabajos en proceso y los presupuestados (y el de la cita, si se está editando y ya está terminado)
        trabajos = Proyecto.objects.filter(estado__in=['PRO', 'PRE'])
        if self.instance.pk:
            trabajos = trabajos | Proyecto.objects.filter(pk=self.instance.proyecto_id)
        trabajos = trabajos.order_by('nombre')
        self.fields['proyecto'].queryset = trabajos
        self.fields['proyecto'].widget.choices = trabajos_agrupados(trabajos)


# ---------------------------------------------------------------------------
# Catálogo (Oficina): materiales, familias y tipos
# ---------------------------------------------------------------------------
class MaterialForm(forms.ModelForm):
    class Meta:
        model = Material
        fields = ['nombre', 'categoria', 'tipo', 'clase', 'unidad', 'precio', 'stock', 'proveedor']
        labels = {
            'nombre': 'Nombre',
            'categoria': 'Familia',
            'tipo': 'Tipo',
            'clase': 'Clase',
            'unidad': 'Unidad',
            'precio': 'Precio por unidad (€)',
            'stock': 'En almacén',
            'proveedor': 'Proveedor',
        }
        help_texts = {
            'precio': 'Cambiar el precio no modifica los apuntes ya hechos: cada apunte guarda el precio de su día.',
            'proveedor': 'Elige uno de la lista o escribe uno nuevo.',
            'stock': 'Cuántas unidades hay ahora en el almacén (0 si no queda).',
        }
        error_messages = {'nombre': {'unique': 'Ya hay un material con ese nombre.'}}
        widgets = {
            'clase': forms.RadioSelect(),
            'precio': forms.NumberInput(attrs={'step': '0.01', 'min': '0', 'inputmode': 'decimal'}),
            'stock': forms.NumberInput(attrs={'step': 'any', 'min': '0', 'inputmode': 'decimal'}),
            'proveedor': forms.TextInput(attrs={'list': 'proveedores', 'autocomplete': 'off'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Familia obligatoria y sin la opción vacía «---------»
        self.fields['categoria'].empty_label = None
        self.fields['tipo'].empty_label = 'Sin tipo'
        self.fields['tipo'].queryset = Tipo.objects.select_related('categoria').order_by('categoria__orden', 'nombre')
        # Familia de cada tipo, para que main.js solo enseñe los tipos de la familia elegida
        self.familia_de_tipo = {str(tipo.pk): tipo.categoria_id for tipo in self.fields['tipo'].queryset}
        # Las tres clases y, al final, «Sin clase» para mano de obra y servicios
        self.fields['clase'].choices = Material.CLASES + [('', 'Sin clase (mano de obra)')]
        # Las unidades en almacén se pueden dejar vacías (= 0)
        self.fields['stock'].required = False

    def clean(self):
        super().clean()
        categoria = self.cleaned_data.get('categoria')
        tipo = self.cleaned_data.get('tipo')
        if categoria and tipo and tipo.categoria != categoria:
            self.add_error('tipo', f'El tipo «{tipo.nombre}» es de {tipo.categoria.nombre}, no de {categoria.nombre}.')
        precio = self.cleaned_data.get('precio')
        if precio is not None and precio < 0:
            self.add_error('precio', 'El precio no puede ser negativo.')
        # Almacén: vacío cuenta como 0 (no hay); no puede ser negativo
        stock = self.cleaned_data.get('stock')
        if stock is None and 'stock' not in self.errors:
            self.cleaned_data['stock'] = 0
        elif stock is not None and stock < 0:
            self.add_error('stock', 'Las unidades en almacén no pueden ser negativas.')
        # Proveedor: si ya existe escrito con otras mayúsculas, se usa el que ya hay
        proveedor = limpiar_texto(self.cleaned_data.get('proveedor', ''))
        if proveedor:
            existente = (Material.objects.filter(proveedor__iexact=proveedor).values_list('proveedor', flat=True).first()
                         or Contacto.objects.filter(tipo=Contacto.PROVEEDOR, nombre__iexact=proveedor)
                         .values_list('nombre', flat=True).first())
            proveedor = existente or proveedor
        self.cleaned_data['proveedor'] = proveedor
        return self.cleaned_data


class MaterialAlbaranForm(forms.ModelForm):
    """Guardar en Materiales una línea de un albarán: solo nombre, familia y precio por unidad.
    Lo demás (tipo, unidad, proveedor...) se completa después en Materiales si hace falta."""
    class Meta:
        model = Material
        fields = ['nombre', 'categoria', 'precio']
        error_messages = {
            'nombre': {'required': 'Escribe el nombre.', 'unique': 'Ya hay un material con ese nombre.'},
            'categoria': {'required': 'Elige la familia.'},
            'precio': {'required': 'Escribe el precio por unidad.'},
        }

    def clean_nombre(self):
        return limpiar_texto(self.cleaned_data['nombre'])

    def clean_precio(self):
        precio = self.cleaned_data['precio']
        if precio < 0:
            raise forms.ValidationError('El precio no puede ser negativo.')
        return precio


class CategoriaForm(forms.ModelForm):
    """Familias del catálogo. El código de 3 letras lo pone la vista al crearla."""
    class Meta:
        model = Categoria
        fields = ['nombre', 'orden']
        labels = {
            'nombre': 'Nombre de la familia',
            'orden': 'Posición',
        }
        help_texts = {'orden': 'Las familias salen ordenadas de menor a mayor.'}
        error_messages = {'nombre': {'unique': 'Ya hay una familia con ese nombre.'}}
        widgets = {'orden': forms.NumberInput(attrs={'min': '0', 'step': '1'})}

    def clean_nombre(self):
        return limpiar_texto(self.cleaned_data['nombre'])


class TipoForm(forms.ModelForm):
    class Meta:
        model = Tipo
        fields = ['nombre', 'categoria']
        labels = {
            'nombre': 'Nombre del tipo',
            'categoria': 'Familia',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['categoria'].empty_label = None

    def clean(self):
        super().clean()
        nombre = self.cleaned_data.get('nombre')
        categoria = self.cleaned_data.get('categoria')
        if nombre:
            nombre = limpiar_texto(nombre)
            self.cleaned_data['nombre'] = nombre
            # unique_together: no puede haber dos tipos con el mismo nombre en la misma familia
            repetido = Tipo.objects.filter(nombre__iexact=nombre, categoria=categoria).exclude(pk=self.instance.pk)
            if categoria and repetido.exists():
                self.add_error('nombre', f'Ya hay un tipo «{nombre}» en {categoria.nombre}.')
        return self.cleaned_data


# ---------------------------------------------------------------------------
# Precios horas (Oficina): puestos, campos y el precio de cada combinación
# ---------------------------------------------------------------------------
def nombre_limpio(nombre):
    """Quita espacios de más y pone la primera letra en mayúscula: «  peón   ayudante» -> «Peón ayudante»."""
    nombre = ' '.join(nombre.split())
    return nombre[:1].upper() + nombre[1:]


class PuestoForm(forms.Form):
    """Nuevo puesto (Encargado, Aprendiz...). Se guarda como un material de horas «Hora ...»
    para que se apunte igual que los demás. El precio base se usa si no hay precio para un campo."""
    nombre = forms.CharField(label='Nombre del puesto', max_length=60)
    precio = forms.DecimalField(label='Precio base por hora (€)', max_digits=8, decimal_places=2, min_value=0,
                                help_text='Se usa en los campos que aún no tengan un precio fijado.')

    def clean_nombre(self):
        nombre = nombre_limpio(self.cleaned_data['nombre']).removeprefix('Hora ').strip()
        if not nombre:
            raise forms.ValidationError('Escribe el nombre del puesto.')
        if f'Hora {nombre}'.lower().startswith(PUESTO_SUBCONTRATA.lower()):
            raise forms.ValidationError('Las subcontratas no van por horas: se añaden en la ficha del trabajo, con su importe.')
        if Material.objects.filter(nombre__iexact=f'Hora {nombre}').exists():
            raise forms.ValidationError('Ya existe ese puesto.')
        return nombre


class CampoHoraForm(forms.ModelForm):
    """Nuevo campo de trabajo para las horas (Electricidad, Fontanería...)."""
    class Meta:
        model = CampoHora
        fields = ['nombre']
        labels = {'nombre': 'Nombre del campo'}

    def clean_nombre(self):
        nombre = nombre_limpio(self.cleaned_data['nombre'])
        if CampoHora.objects.filter(nombre__iexact=nombre).exists():
            raise forms.ValidationError('Ya existe ese campo.')
        return nombre


# ---------------------------------------------------------------------------
# Empleados (Oficina): alta, edición y baja de oficiales y peones
# ---------------------------------------------------------------------------
class EmpleadoForm(forms.ModelForm):
    """Datos de un empleado (oficial, peón, oficina o ingeniero). Las cuentas solo las crea Oficina:
    ya no hay registro público. La contraseña es obligatoria al crearlo;
    al editarlo solo se cambia si se escribe una nueva."""
    rol = forms.TypedChoiceField(
        label='Rol', coerce=int, widget=forms.RadioSelect(),
        choices=[(Usuario.OFICIAL, 'Oficial'), (Usuario.PEON, 'Peón'), (Usuario.OFICINA, 'Oficina'),
                 (Usuario.INGENIERO, 'Ingeniero')],
    )
    password1 = forms.CharField(label='Contraseña', required=False, strip=False, widget=forms.PasswordInput())
    password2 = forms.CharField(label='Repite la contraseña', required=False, strip=False, widget=forms.PasswordInput())

    class Meta:
        model = Usuario
        fields = ['first_name', 'last_name', 'username', 'email', 'telefono', 'rol', 'is_active']
        labels = {
            'first_name': 'Nombre',
            'last_name': 'Apellidos',
            'username': 'Usuario',
            'email': 'Correo electrónico',
            'telefono': 'Móvil',
            'is_active': 'Puede entrar en la aplicación',
        }
        help_texts = {
            'username': 'Con él inicia sesión. Sin espacios.',
            'telefono': 'Para avisarle por WhatsApp cuando se le agende un trabajo.',
            'is_active': 'Si lo desmarcas no podrá entrar, pero se conservan sus apuntes.',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # El nombre aparece en cada apunte, así que es obligatorio
        self.fields['first_name'].required = True
        if self.instance.pk:
            self.fields['password1'].label = 'Nueva contraseña'
            self.fields['password1'].help_text = 'Déjala en blanco para no cambiarla.'
        else:
            self.fields['password1'].required = True
            self.fields['password2'].required = True
            # Un empleado nuevo empieza pudiendo entrar
            self.initial.setdefault('is_active', True)

    def clean(self):
        super().clean()
        clave1 = self.cleaned_data.get('password1')
        clave2 = self.cleaned_data.get('password2')
        if clave1 or clave2:
            if clave1 != clave2:
                self.add_error('password2', 'Las dos contraseñas no coinciden.')
            else:
                # Las reglas de contraseña de Django (largo mínimo, no demasiado común...)
                try:
                    validate_password(clave1, self.instance)
                except forms.ValidationError as error:
                    self.add_error('password1', error)
        return self.cleaned_data

    def save(self, commit=True):
        empleado = super().save(commit=False)
        if self.cleaned_data.get('password1'):
            empleado.set_password(self.cleaned_data['password1'])
        if commit:
            empleado.save()
        return empleado


def elegir_trabajo(texto, trabajos, si_no_hay):
    """El trabajo que corresponde a lo escrito en un campo con sugerencias; ValidationError si no es uno solo."""
    texto = ' '.join(texto.split())
    buscado = sin_tildes(texto)
    # 1) El nombre exacto (lo que pone la sugerencia al elegirla)
    exactos = [t for t in trabajos if sin_tildes(t.nombre) == buscado]
    if len(exactos) == 1:
        return exactos[0]
    # 2) Si no, lo escrito tiene que estar en un solo trabajo (código, nombre o cliente)
    palabras = buscado.split()
    coinciden = [t for t in trabajos if all(p in sin_tildes(f'{t.nombre} {t.cliente}') for p in palabras)]
    if not coinciden:
        raise forms.ValidationError(si_no_hay)
    if len(coinciden) > 1:
        raise forms.ValidationError(f'Hay {len(coinciden)} trabajos que coinciden con «{texto}». '
                                    'Elige el que es de la lista de sugerencias.')
    return coinciden[0]


# ---------------------------------------------------------------------------
# Agenda de empleados (Oficina): a qué trabajo va cada oficial o peón cada día
# ---------------------------------------------------------------------------
class AsignacionForm(forms.ModelForm):
    # El trabajo se busca escribiendo (código, nombre o cliente) y se elige de las sugerencias (<datalist>).
    # Lo escrito tiene que corresponder a un solo trabajo abierto: si no, no se guarda y se avisa
    trabajo = forms.CharField(label='Trabajo', max_length=200, error_messages={'required': 'Escribe y elige el trabajo.'},
                              widget=forms.TextInput(attrs={'list': 'trabajos-abiertos', 'autocomplete': 'off',
                                                            'placeholder': 'Escribe la obra, el código o el cliente…'}))

    class Meta:
        model = Asignacion
        fields = ['fecha', 'franja', 'trabajo', 'nota']
        labels = {
            'fecha': 'Día',
            'franja': 'Cuándo',
            'nota': 'Nota para el empleado',
        }
        widgets = {
            'fecha': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'franja': forms.RadioSelect(),
            'nota': forms.TextInput(attrs={'placeholder': 'Ej.: llevar la escalera grande', 'maxlength': 120}),
        }
        error_messages = {'fecha': {'required': 'Elige el día.'}}

    def __init__(self, *args, empleado=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.empleado = empleado
        # Solo los trabajos abiertos (en proceso): obras, intervenciones, mantenimientos y urgencias.
        # Los de Ingeniería no: allí no van oficiales ni peones
        self.trabajos = list(Proyecto.objects.filter(estado='PRO').exclude(tipo='ING').order_by('tipo', 'nombre'))
        self.grupos_trabajos = agrupar_por_tipo(self.trabajos)

    def clean_trabajo(self):
        proyecto = elegir_trabajo(self.cleaned_data['trabajo'], self.trabajos,
                                  'No hay ningún trabajo abierto con ese nombre. Elige uno de la lista.')
        self.instance.proyecto = proyecto
        return proyecto.nombre

    def clean_nota(self):
        return limpiar_texto(self.cleaned_data['nota'])

    def clean(self):
        super().clean()
        fecha = self.cleaned_data.get('fecha')
        franja = self.cleaned_data.get('franja')
        if fecha and franja and self.empleado:
            # Lo que ya tiene ese día. Todo el día choca con todo; mañana y tarde, con lo mismo o con todo el día
            ese_dia = Asignacion.objects.filter(empleado=self.empleado, fecha=fecha).exclude(pk=self.instance.pk)
            if franja == 'DIA':
                choca = ese_dia.exists()
            else:
                choca = ese_dia.filter(franja__in=[franja, 'DIA']).exists()
            if choca:
                self.add_error('franja', 'Ese día ya tiene trabajo a esa hora. Quita antes lo que tiene o elige otra franja.')
        return self.cleaned_data


# ---------------------------------------------------------------------------
# Presupuesto acordado de un trabajo (Oficina). Los ingresos y las subcontratas van en su lista, con fecha
# ---------------------------------------------------------------------------
class EconomiaForm(forms.ModelForm):
    class Meta:
        model = Proyecto
        fields = ['presupuesto']
        labels = {'presupuesto': 'Presupuesto acordado (€)'}
        widgets = {
            'presupuesto': forms.NumberInput(attrs={'step': '0.01', 'min': '0', 'inputmode': 'decimal'}),
        }

    def clean_presupuesto(self):
        presupuesto = self.cleaned_data['presupuesto']
        if presupuesto is not None and presupuesto < 0:
            raise forms.ValidationError('No puede ser negativo.')
        return presupuesto


class EstimacionForm(forms.Form):
    """Pestaña «Presupuestar»: una casilla por cada campo de horas, familia de material y las subcontratas.
    Vacía o a 0 = no se piensa gastar nada en eso."""
    def __init__(self, *args, proyecto, **kwargs):
        super().__init__(*args, **kwargs)
        self.proyecto = proyecto
        if proyecto.es_ingenieria():
            horas = [('horas_0', 'Ingeniero', None)]
            familias = []
        else:
            horas = [(f'horas_{c.pk}', c.nombre, c) for c in CampoHora.objects.all()]
            familias = Categoria.objects.exclude(pk='MOB')   # «Mano de obra» son las horas
        self.partes = {nombre: {'clase': Estimacion.HORAS, 'campo': campo} for nombre, _, campo in horas}
        self.partes.update({f'material_{f.pk}': {'clase': Estimacion.MATERIAL, 'familia': f} for f in familias})
        self.partes['subcontratas'] = {'clase': Estimacion.SUBCONTRATAS}
        textos = {nombre: texto for nombre, texto, _ in horas}
        textos.update({f'material_{f.pk}': f.nombre for f in familias}, subcontratas='Subcontratas')
        guardado = {(e.clase, e.campo_id, e.familia_id): e.importe for e in proyecto.estimaciones.all()}
        for nombre, parte in self.partes.items():
            clave = (parte['clase'], getattr(parte.get('campo'), 'pk', None), getattr(parte.get('familia'), 'pk', None))
            self.fields[nombre] = forms.DecimalField(
                label=textos[nombre], required=False, min_value=0, max_digits=10, decimal_places=2, initial=guardado.get(clave),
                error_messages={'min_value': 'No puede ser negativo.'},
                widget=forms.NumberInput(attrs={'step': '0.01', 'min': '0', 'inputmode': 'decimal', 'placeholder': '0'}))

    def grupos(self):
        """Las casillas separadas en mano de obra, materiales y subcontratas, para la plantilla."""
        grupos = [(titulo, [self[n] for n, parte in self.partes.items() if parte['clase'] == clase])
                  for clase, titulo in Estimacion.CLASES]
        return [{'nombre': titulo, 'campos': campos} for titulo, campos in grupos if campos]

    @transaction.atomic
    def save(self):
        self.proyecto.estimaciones.all().delete()
        Estimacion.objects.bulk_create([
            Estimacion(proyecto=self.proyecto, importe=self.cleaned_data[nombre], **parte)
            for nombre, parte in self.partes.items() if self.cleaned_data[nombre]])


# ---------------------------------------------------------------------------
# Vehículos: alta (Oficina), kilometraje, revisiones (taller e ITV) y anotaciones
# ---------------------------------------------------------------------------
class VehiculoForm(forms.ModelForm):
    class Meta:
        model = Vehiculo
        fields = ['tipo', 'matricula', 'modelo', 'responsable', 'aceite_cada_km', 'aceite_ultimo_km',
                  'itv_hasta', 'seguro_hasta', 'activo']
        labels = {
            'tipo': 'Tipo',
            'matricula': 'Matrícula',
            'modelo': 'Marca y modelo',
            'responsable': 'Trabajador responsable',
            'activo': 'En uso',
            'aceite_cada_km': 'Cambiar el aceite cada (km)',
            'aceite_ultimo_km': 'Último cambio de aceite a los (km)',
            'itv_hasta': 'ITV válida hasta',
            'seguro_hasta': 'Seguro válido hasta',
        }
        help_texts = {
            'responsable': 'Lo verá en la web: sus revisiones, su kilometraje y las anotaciones.',
            'aceite_cada_km': 'Lo que indica el fabricante o el taller (por ejemplo, 15000).',
            'aceite_ultimo_km': 'Los km que tenía el vehículo en el último cambio. Déjalo vacío si no se sabe.',
            'activo': 'Desmárcalo si se vende o deja de usarse; se conserva su historial.',
            'itv_hasta': 'Se avisa un mes antes de que caduque.',
            'seguro_hasta': 'Fecha de vencimiento de la póliza. Se avisa un mes antes.',
        }
        widgets = {
            'tipo': forms.RadioSelect(),
            'itv_hasta': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'seguro_hasta': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'matricula': forms.TextInput(attrs={'placeholder': '1234 ABC', 'autocomplete': 'off'}),
            'modelo': forms.TextInput(attrs={'placeholder': 'Toyota Proace'}),
        }
        error_messages = {'matricula': {'unique': 'Ya hay un vehículo con esa matrícula.'}}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Responsable: cualquier empleado en activo (oficial, peón u Oficina)
        self.fields['responsable'].queryset = Usuario.objects.filter(
            rol__in=(*Usuario.ROLES_OPERARIO, *Usuario.ROLES_OFICINA), is_active=True).order_by('first_name', 'last_name')
        self.fields['responsable'].label_from_instance = lambda u: u.get_full_name() or u.username
        self.fields['responsable'].empty_label = 'Sin responsable'

    def clean_matricula(self):
        # «1234abc» y «1234 ABC» son la misma: mayúsculas y un solo espacio
        return ' '.join(self.cleaned_data['matricula'].upper().split())

    def clean_modelo(self):
        return limpiar_texto(self.cleaned_data['modelo'])


class KilometrajeForm(forms.ModelForm):
    class Meta:
        model = Kilometraje
        fields = ['fecha', 'km']
        labels = {'fecha': 'Fecha', 'km': 'Kilómetros del cuentakilómetros'}
        widgets = {
            'fecha': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'km': forms.NumberInput(attrs={'min': '0', 'step': '1', 'inputmode': 'numeric', 'placeholder': 'Ej.: 125430'}),
        }
        error_messages = {'km': {'required': 'Escribe los kilómetros.'}}

    def __init__(self, *args, vehiculo=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.vehiculo = vehiculo

    def clean(self):
        super().clean()
        fecha = self.cleaned_data.get('fecha')
        km = self.cleaned_data.get('km')
        if fecha and km is not None and self.vehiculo:
            # El cuentakilómetros no va hacia atrás: no puede tener menos que una lectura anterior
            # ni más que una posterior
            # (al editar una lectura, sin contarse a sí misma)
            otras = self.vehiculo.kilometrajes.exclude(pk=self.instance.pk)
            anterior = otras.filter(fecha__lte=fecha).order_by('-fecha', '-km').first()
            posterior = otras.filter(fecha__gt=fecha).order_by('fecha', 'km').first()
            if anterior and km < anterior.km:
                self.add_error('km', f'El {anterior.fecha:%d/%m/%Y} ya tenía {anterior.km} km: no puede tener menos.')
            elif posterior and km > posterior.km:
                self.add_error('km', f'El {posterior.fecha:%d/%m/%Y} tenía {posterior.km} km: no puede tener más antes.')
        return self.cleaned_data


class RevisionVehiculoForm(forms.ModelForm):
    class Meta:
        model = RevisionVehiculo
        fields = ['tipo', 'fecha', 'hora', 'motivo']
        labels = {'tipo': 'Revisión', 'fecha': 'Día', 'hora': 'Hora', 'motivo': 'Dónde y qué'}
        widgets = {
            'tipo': forms.RadioSelect(),
            'fecha': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'hora': forms.TimeInput(attrs={'type': 'time'}, format='%H:%M'),
            'motivo': forms.TextInput(attrs={'placeholder': 'Taller Can Toni, cambio de aceite', 'maxlength': 120}),
        }
        error_messages = {'fecha': {'required': 'Elige el día.'}}

    def clean_motivo(self):
        return limpiar_texto(self.cleaned_data['motivo'])


class NotaVehiculoForm(forms.ModelForm):
    class Meta:
        model = NotaVehiculo
        fields = ['texto']
        labels = {'texto': 'Anotación'}
        widgets = {'texto': forms.Textarea(attrs={'rows': 3, 'maxlength': 1000,
                                                   'placeholder': 'Un golpe, un ruido, las ruedas, la próxima revisión...'})}
        error_messages = {'texto': {'required': 'Escribe la anotación.'}}

    def clean_texto(self):
        texto = self.cleaned_data['texto'].strip()
        if not texto:
            raise forms.ValidationError('Escribe la anotación.')
        return texto


class CambioAceiteForm(forms.Form):
    """Registrar un cambio de aceite: a cuántos km se ha hecho (por defecto, los últimos apuntados)."""
    km = forms.IntegerField(label='Km del cambio de aceite', min_value=0,
                            widget=forms.NumberInput(attrs={'inputmode': 'numeric', 'step': '1'}),
                            error_messages={'required': 'Escribe a cuántos km se ha cambiado el aceite.'})


class CertificacionForm(forms.ModelForm):
    class Meta:
        model = Certificacion
        fields = ['fecha', 'importe', 'concepto']
        widgets = {
            'fecha': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'importe': forms.NumberInput(attrs={'step': '0.01', 'min': '0', 'inputmode': 'decimal'}),
        }

    def __init__(self, *args, cobros=CERTIFICACIONES, **kwargs):
        # cobros: cómo se llaman en este trabajo (certificación, anticipo o cuota)
        super().__init__(*args, **kwargs)
        self.fields['concepto'].widget.attrs['placeholder'] = f"Ej.: {cobros['singular']} nº 3"

    def clean_importe(self):
        importe = self.cleaned_data['importe']
        if importe is not None and importe <= 0:
            raise forms.ValidationError('El importe tiene que ser mayor que 0.')
        return importe


class IngresoForm(forms.ModelForm):
    class Meta:
        model = Ingreso
        fields = ['fecha', 'importe', 'concepto']
        widgets = {
            'fecha': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'importe': forms.NumberInput(attrs={'step': '0.01', 'min': '0', 'inputmode': 'decimal'}),
            'concepto': forms.TextInput(attrs={'placeholder': 'Ej.: Factura final'}),
        }

    def clean_importe(self):
        importe = self.cleaned_data['importe']
        if importe is not None and importe <= 0:
            raise forms.ValidationError('El importe tiene que ser mayor que 0.')
        return importe


class FacturaForm(forms.ModelForm):
    """Factura a un cliente (Oficina): sus datos se guardan en la certificación o el ingreso del trabajo.
    El trabajo solo se pregunta al crearla."""
    trabajo = forms.CharField(label='Trabajo', max_length=200, error_messages={'required': 'Escribe y elige el trabajo.'},
                              widget=forms.TextInput(attrs={'list': 'trabajos', 'autocomplete': 'off',
                                                            'placeholder': 'Escribe el nombre, el código o el cliente'}))
    field_order = ['trabajo', 'factura', 'fecha', 'importe', 'iva', 'vence', 'pagada_el', 'concepto']

    class Meta:
        model = Certificacion   # Ingreso tiene los mismos campos
        fields = ['factura', 'fecha', 'importe', 'iva', 'vence', 'pagada_el', 'concepto']
        labels = {'importe': 'Importe sin IVA (€)', 'vence': 'Vence el', 'fecha': 'Fecha de la factura'}
        help_texts = {'pagada_el': 'Vacío mientras no la hayan pagado.', 'vence': 'Opcional.'}
        widgets = {
            'factura': forms.TextInput(attrs={'autocomplete': 'off', 'placeholder': 'Ej.: FO26-15'}),
            'fecha': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'vence': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'pagada_el': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'importe': forms.NumberInput(attrs={'step': '0.01', 'min': '0', 'inputmode': 'decimal'}),
            'concepto': forms.TextInput(attrs={'placeholder': 'Ej.: Trabajos de noviembre'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['factura'].required = True
        self.fields['factura'].error_messages['required'] = 'Pon el número de la factura.'
        self.proyecto = None
        if self.instance.pk:
            del self.fields['trabajo']
        else:
            # También los terminados: se facturan al acabar. En Ingeniería solo se apuntan gastos
            self.trabajos = sorted(Proyecto.objects.exclude(tipo='ING').order_by('tipo', 'nombre'), key=Proyecto.lugar_por_estado)
            self.grupos_trabajos = agrupar_por_tipo(self.trabajos)

    def clean_trabajo(self):
        self.proyecto = elegir_trabajo(self.cleaned_data['trabajo'], self.trabajos,
                                       'No hay ningún trabajo con ese nombre. Elige uno de la lista.')
        return self.proyecto.nombre

    def clean_factura(self):
        numero = ' '.join(self.cleaned_data['factura'].split()).upper()
        for clase in (Certificacion, Ingreso):
            repetidas = clase.objects.filter(factura__iexact=numero).select_related('proyecto')
            if isinstance(self.instance, clase) and self.instance.pk:
                repetidas = repetidas.exclude(pk=self.instance.pk)
            if repetidas:
                raise forms.ValidationError(f'Ya hay una factura con ese número, en «{repetidas[0].proyecto.nombre}».')
        return numero

    def clean_importe(self):
        importe = self.cleaned_data['importe']
        if importe is not None and importe <= 0:
            raise forms.ValidationError('El importe tiene que ser mayor que 0.')
        return importe

    def clean_pagada_el(self):
        pagada_el = self.cleaned_data['pagada_el']
        if pagada_el and pagada_el > date.today():
            raise forms.ValidationError('Esa fecha no ha llegado. Si todavía no la han pagado, déjalo vacío.')
        return pagada_el

    def clean(self):
        datos = super().clean()
        if datos.get('vence') and datos.get('fecha') and datos['vence'] < datos['fecha']:
            self.add_error('vence', 'No puede vencer antes de la fecha de la factura.')
        return datos


def fecha_no_futura(fecha):
    if fecha and fecha > date.today():
        raise forms.ValidationError('Esa fecha no ha llegado. Si todavía no está pagado, déjalo vacío.')
    return fecha


FECHA = {'attrs': {'type': 'date'}, 'format': '%Y-%m-%d'}


class PlazoForm(forms.ModelForm):
    """Lo común a todas las compras de Tesorería: cuándo se pagan y si ya están pagadas."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['plazo'].required = True
        self.fields['plazo'].error_messages['required'] = 'Elige cuándo se paga.'
        self.fields['vence'].help_text = 'Solo si es a cuenta u otra fecha. Con los demás plazos se calcula solo.'
        self.fields['pagada_el'].help_text = 'Vacío mientras no esté pagado.'

    def clean_pagada_el(self):
        return fecha_no_futura(self.cleaned_data['pagada_el'])

    def clean(self):
        datos = super().clean()
        if datos.get('plazo') == Pago.OTRA_FECHA:
            if not datos.get('vence') and 'vence' not in self.errors:
                self.add_error('vence', 'Pon el día en que se paga.')
        else:
            datos['vence'] = None
        # Lo inmediato ya está pagado: el día de la factura
        fecha = datos.get('fecha') or self.instance.fecha
        if datos.get('plazo') == Pago.INMEDIATO and not datos.get('pagada_el') and 'pagada_el' not in self.errors and fecha <= date.today():
            datos['pagada_el'] = fecha
        return datos


class PagoForm(PlazoForm):
    """Compra o pago (Oficina). Al crearlo se puede repetir varios meses (Seguridad Social, alquiler, cuotas)."""
    veces = forms.IntegerField(label='Repetir cada mes', min_value=1, max_value=24, initial=1,
                               help_text='Cuántos meses seguidos se paga. 1 = solo esta vez.')

    class Meta:
        model = Pago
        fields = ['tipo', 'nombre', 'numero', 'fecha', 'importe', 'plazo', 'vence', 'pagada_el', 'concepto']
        widgets = {
            'nombre': forms.TextInput(attrs={'list': 'proveedores', 'autocomplete': 'off', 'placeholder': 'Escribe o elige de la lista'}),
            'numero': forms.TextInput(attrs={'autocomplete': 'off', 'placeholder': 'Opcional'}),
            'fecha': forms.DateInput(**FECHA), 'vence': forms.DateInput(**FECHA), 'pagada_el': forms.DateInput(**FECHA),
            'importe': forms.NumberInput(attrs={'step': '0.01', 'min': '0', 'inputmode': 'decimal'}),
            'concepto': forms.TextInput(attrs={'placeholder': 'Ej.: Material de octubre'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.proveedores = sorted(set(Contacto.objects.filter(tipo=Contacto.PROVEEDOR).values_list('nombre', flat=True))
                                  | set(Material.objects.exclude(proveedor='').values_list('proveedor', flat=True))
                                  | set(Pago.objects.values_list('nombre', flat=True)), key=sin_tildes)
        if self.instance.pk:
            del self.fields['veces']

    def clean_nombre(self):
        return limpiar_texto(self.cleaned_data['nombre'])

    def clean_importe(self):
        importe = self.cleaned_data['importe']
        if importe is not None and importe <= 0:
            raise forms.ValidationError('El importe tiene que ser mayor que 0.')
        return importe

    def crear(self, usuario):
        """Guarda el pago y, si se repite, uno igual en cada mes siguiente (sin pagar los que aún no han llegado)."""
        datos = {campo: self.cleaned_data[campo] for campo in self.Meta.fields}
        pagos = []
        for n in range(self.cleaned_data['veces']):
            pago = Pago(**datos, creado_por=usuario)
            if n:
                pago.fecha = sumar_meses(pago.fecha, n)
                pago.vence = sumar_meses(pago.vence, n) if pago.vence else None
                pagado = sumar_meses(pago.pagada_el, n) if pago.pagada_el else None
                pago.pagada_el = pagado if pagado and pagado <= date.today() else None
            pagos.append(pago)
        return Pago.objects.bulk_create(pagos)


def sumar_meses(fecha, meses):
    """El mismo día, unos meses después; si ese mes es más corto, su último día (31/01 -> 28/02)."""
    total = fecha.year * 12 + fecha.month - 1 + meses
    anio, mes = divmod(total, 12)
    return date(anio, mes + 1, min(fecha.day, monthrange(anio, mes + 1)[1]))


class PagoSubcontrataForm(PlazoForm):
    """Cuándo se le paga a una subcontrata. El importe se cambia en su gasto, en la ficha del trabajo."""
    class Meta:
        model = GastoSubcontrata
        fields = ['iva', 'plazo', 'vence', 'pagada_el']
        widgets = {'vence': forms.DateInput(**FECHA), 'pagada_el': forms.DateInput(**FECHA)}


class SaldoBancoForm(forms.ModelForm):
    class Meta:
        model = SaldoBanco
        fields = ['importe', 'fecha']
        widgets = {'fecha': forms.DateInput(**FECHA), 'importe': forms.NumberInput(attrs={'step': '0.01'})}

    def clean_fecha(self):
        fecha = self.cleaned_data['fecha']
        if fecha > date.today():
            raise forms.ValidationError('La fecha no puede ser futura.')
        return fecha


class ContactoForm(forms.ModelForm):
    """Cliente o proveedor (Oficina). El tipo lo pone la vista en la instancia."""
    class Meta:
        model = Contacto
        fields = ['nombre', 'persona', 'telefono', 'correo', 'direccion']
        widgets = {'telefono': forms.TextInput(attrs={'type': 'tel', 'inputmode': 'tel'})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.tipo == Contacto.PROVEEDOR:
            self.fields['nombre'].max_length = 100   # lo que cabe en el proveedor de un material
            self.fields['nombre'].validators.append(MaxLengthValidator(100))
            self.fields['nombre'].widget.attrs['maxlength'] = 100

    def clean_nombre(self):
        nombre = limpiar_texto(self.cleaned_data['nombre'])
        otros = Contacto.objects.filter(tipo=self.instance.tipo).exclude(pk=self.instance.pk)
        repetido = next((o for o in otros if clave_nombre(o.nombre) == clave_nombre(nombre)), None)
        if repetido:
            raise forms.ValidationError(f'«{repetido.nombre}» ya está en Contactos.')
        return nombre


class SubcontrataForm(forms.ModelForm):
    """Empresa de la lista de subcontratas (Oficina)."""
    class Meta:
        model = Subcontrata
        fields = ['nombre', 'oficio', 'telefono', 'correo']
        widgets = {
            'nombre': forms.TextInput(attrs={'placeholder': 'Ej.: Pladur Manacor SL'}),
            'oficio': forms.TextInput(attrs={'placeholder': 'Ej.: Pladur y falsos techos'}),
            'telefono': forms.TextInput(attrs={'type': 'tel', 'inputmode': 'tel'}),
        }

    def clean_nombre(self):
        nombre = limpiar_texto(self.cleaned_data['nombre'])
        existente = Subcontrata.buscar_nombre(nombre)
        if existente and existente.pk != self.instance.pk:
            raise forms.ValidationError(f'«{existente.nombre}» ya está en la lista.')
        return nombre


class GastoSubcontrataForm(forms.ModelForm):
    """Gasto de una subcontrata: se añade en la ficha del trabajo o en Contactos → Subcontratas → Gastos por trabajo."""
    # Trabajo y empresa se escriben y se eligen de las sugerencias (<datalist>).
    # Si la empresa no está en la lista, se añade al guardar
    trabajo = forms.CharField(label='Trabajo', max_length=200, error_messages={'required': 'Escribe y elige el trabajo.'},
                              widget=forms.TextInput(attrs={'list': 'trabajos', 'autocomplete': 'off',
                                                            'placeholder': 'Escribe el nombre, el código o el cliente'}))
    empresa = forms.CharField(label='Empresa', max_length=120, widget=forms.TextInput(
        attrs={'list': 'subcontratas', 'autocomplete': 'off', 'placeholder': 'Escribe o elige de la lista'}))
    por_unidades = forms.BooleanField(label='Precio por unidad', required=False,
                                      help_text='Pones las unidades y el precio de cada una y el importe se calcula solo.')
    field_order = ['trabajo', 'empresa', 'forma', 'por_unidades', 'unidades', 'precio_unidad', 'importe', 'fecha', 'concepto']

    class Meta:
        model = GastoSubcontrata
        fields = ['forma', 'unidades', 'precio_unidad', 'importe', 'fecha', 'concepto']
        widgets = {
            'forma': forms.RadioSelect(),
            'unidades': forms.NumberInput(attrs={'step': '0.01', 'min': '0', 'inputmode': 'decimal'}),
            'precio_unidad': forms.NumberInput(attrs={'step': '0.01', 'min': '0', 'inputmode': 'decimal'}),
            'fecha': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'importe': forms.NumberInput(attrs={'step': '0.01', 'min': '0', 'inputmode': 'decimal'}),
            'concepto': forms.TextInput(attrs={'placeholder': 'Ej.: Falso techo planta baja'}),
        }
        error_messages = {'forma': {'required': 'Elige si es el precio pactado o la factura recibida.'}}

    def __init__(self, *args, proyecto=None, con_trabajo=True, **kwargs):
        """proyecto: el trabajo que sale ya puesto. En su ficha no se pregunta (con_trabajo=False)."""
        super().__init__(*args, **kwargs)
        self.empresa_nueva = False
        # También los terminados: la factura puede llegar después
        self.trabajos = sorted(Proyecto.objects.order_by('tipo', 'nombre'), key=Proyecto.lugar_por_estado)
        self.grupos_trabajos = agrupar_por_tipo(self.trabajos)
        self.subcontratas = Subcontrata.objects.all()
        self.fields['importe'].required = False   # por unidades no se escribe: lo comprueba clean()
        self.initial.setdefault('por_unidades', self.instance.precio_unidad is not None)
        self.proyecto = self.instance.proyecto if self.instance.pk else proyecto
        if self.proyecto:
            self.initial['trabajo'] = self.proyecto.nombre
        if self.instance.pk:
            self.initial['empresa'] = self.instance.empresa.nombre
        else:
            self.initial['forma'] = None   # hay que elegirla: no se da ninguna por buena
        if not con_trabajo:
            del self.fields['trabajo']

    def clean_trabajo(self):
        texto = self.cleaned_data['trabajo']
        if not (self.proyecto and texto == self.proyecto.nombre):
            self.proyecto = elegir_trabajo(texto, self.trabajos, 'No hay ningún trabajo con ese nombre. Elige uno de la lista.')
        return self.proyecto.nombre

    def clean_empresa(self):
        return limpiar_texto(self.cleaned_data['empresa'])

    def save(self, commit=True):
        nombre = self.cleaned_data['empresa']
        empresa = Subcontrata.buscar_nombre(nombre)
        if empresa is None:
            empresa = Subcontrata.objects.create(nombre=nombre)
            self.empresa_nueva = True
        self.instance.empresa = empresa
        self.instance.proyecto = self.proyecto
        if self.instance.forma == GastoSubcontrata.PACTADO:
            self.instance.pactado = self.instance.importe
        return super().save(commit)

    def clean(self):
        datos = super().clean()
        if datos.get('por_unidades'):
            self._errors.pop('importe', None)   # no se ve: lo que hubiera escrito no cuenta
            for campo, falta in (('unidades', 'Pon cuántas unidades son.'), ('precio_unidad', 'Pon el precio de cada unidad.')):
                if campo not in self.errors and (datos.get(campo) is None or datos[campo] <= 0):
                    self.add_error(campo, falta)
            if 'unidades' not in self.errors and 'precio_unidad' not in self.errors:
                importe = (datos['unidades'] * datos['precio_unidad']).quantize(Decimal('0.01'), ROUND_HALF_UP)
                if not 0 < importe < 10 ** 8:
                    self.add_error('unidades', 'Revisa las unidades y el precio: el importe no es válido.')
                datos['importe'] = importe
        else:
            for campo in ('unidades', 'precio_unidad'):
                self._errors.pop(campo, None)
                datos[campo] = None
            if 'importe' not in self.errors:
                if datos.get('importe') is None:
                    self.add_error('importe', 'Pon el importe.')
                elif datos['importe'] <= 0:
                    self.add_error('importe', 'El importe tiene que ser mayor que 0.')
        return datos
