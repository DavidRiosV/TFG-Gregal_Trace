import os
from decimal import Decimal

from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.password_validation import validate_password

from .models import Certificacion, GastoSubcontrata, Albaran, CampoHora, Categoria, Cita, Consumo, Material, Nota, Proyecto, Tipo, Usuario, FORMATOS_ALBARAN, buscar_materiales, sin_tildes


class RegistroForm(UserCreationForm):
    # Solo se ofrecen los roles de obra: las cuentas de Oficina las crea la empresa desde el admin
    roles = (
        (Usuario.OFICIAL, 'Oficial'),
        (Usuario.PEON, 'Peón'),
    )
    rol = forms.ChoiceField(choices=roles, label='Rol')

    class Meta:
        model = Usuario
        fields = ('username', 'first_name', 'last_name', 'email', 'password1', 'password2', 'rol')
        labels = {
            'username': 'Usuario',
            'first_name': 'Nombre',
            'last_name': 'Apellidos',
            'email': 'Correo electrónico',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # El nombre sale en cada apunte, así que es obligatorio
        self.fields['first_name'].required = True

def limpiar_texto(texto):
    # Quita espacios de sobra y pone la primera letra en mayúscula: «  hotel   son vida » -> «Hotel son vida»
    texto = ' '.join(texto.split())
    return texto[:1].upper() + texto[1:]


def limpiar_cliente(cliente):
    # Si ya existe el mismo cliente con otras mayúsculas («juan pérez» y «Juan Pérez»), se usa el que ya existe
    cliente = limpiar_texto(cliente)
    if cliente:
        existente = Proyecto.objects.filter(cliente__iexact=cliente).values_list('cliente', flat=True).first()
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
            'tipo_destino': '¿Qué es?',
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
        fields = ['nombre', 'cliente', 'tipo', 'descripcion', 'fecha_inicio', 'fecha_fin', 'estado']
        labels = {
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
        }
        widgets = {
            # list= une el campo con el <datalist> de clientes que ya existen (sugerencias al escribir)
            'cliente': forms.TextInput(attrs={'list': 'clientes', 'autocomplete': 'off'}),
            'descripcion': forms.Textarea(attrs={'rows': 4}),
            'fecha_inicio': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'fecha_fin': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
        }

    def clean_cliente(self):
        return limpiar_cliente(self.cleaned_data['cliente'])

    def clean(self):
        super().clean()

        fecha_inicio = self.cleaned_data.get('fecha_inicio')
        fecha_fin = self.cleaned_data.get('fecha_fin')
        estado = self.cleaned_data.get('estado')

        if fecha_inicio and fecha_fin and fecha_fin < fecha_inicio:
            self.add_error('fecha_fin', 'La fecha de fin no puede ser anterior a la de inicio.')

        if estado == 'TER' and not fecha_fin:
            self.add_error('fecha_fin', 'Un proyecto terminado necesita fecha de fin.')

        if estado == 'PRO' and fecha_fin:
            self.add_error('fecha_fin', 'Un proyecto en proceso no lleva fecha de fin. Déjala vacía o márcalo como terminado.')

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


def texto_tiempo(cuartos):
    """Texto de un tiempo en cuartos de hora: 6 -> «1 h 30 min»."""
    horas, minutos = divmod(cuartos * 15, 60)
    if horas and minutos:
        return f'{horas} h {minutos} min'
    return f'{horas} h' if horas else f'{minutos} min'


# Opciones del desplegable de tiempo: ('0.25', '15 min'), ('0.50', '30 min')... hasta 12 h
OPCIONES_TIEMPO = [(f'{cuartos / 4:.2f}', texto_tiempo(cuartos)) for cuartos in range(1, 49)]


class HorasForm(ApunteForm):
    """Apuntar horas de trabajo: puesto (Oficial, Pareja, Peón, Subcontrata...), campo
    (Electricidad, Fontanería...) y cuánto tiempo. El precio sale de la combinación puesto + campo."""

    class Meta(ApunteForm.Meta):
        fields = ['material', 'campo', 'cantidad', 'fecha']
        labels = dict(ApunteForm.Meta.labels, campo='Campo')

    def __init__(self, *args, puesto_fijo=None, **kwargs):
        # puesto_fijo: los oficiales y peones no eligen puesto, se apunta el de su rol.
        # Aunque alguien cambie el formulario a mano, se pone siempre ese puesto.
        if puesto_fijo and args and args[0] is not None:
            datos = args[0].copy()
            datos['material'] = puesto_fijo.pk
            args = (datos,) + args[1:]
        super().__init__(*args, **kwargs)
        self.puesto_fijo = puesto_fijo
        horas = Material.objects.filter(unidad='H').order_by('nombre')
        if puesto_fijo:
            horas = horas.filter(pk=puesto_fijo.pk)
            self.initial['material'] = puesto_fijo.pk
        # Botones de opción en vez de desplegable, sin la opción vacía «---------»
        self.fields['material'].widget = forms.RadioSelect()
        self.fields['material'].empty_label = None
        # En los botones sale «Oficial», «Pareja», «Peón» y «Subcontrata» en vez de «Hora Oficial (Hora)»
        self.fields['material'].label_from_instance = lambda material: material.nombre_puesto()
        self.fields['material'].queryset = horas
        self.fields['material'].label = 'Puesto'
        if puesto_fijo:
            # El puesto va oculto: la plantilla solo lo enseña como texto
            self.fields['material'].widget = forms.HiddenInput()

        # Campo del trabajo, también con botones. Obligatorio en cuanto Oficina ha creado alguno
        # (primero el widget y luego la consulta: al poner la consulta se pasan las opciones al widget)
        campos = CampoHora.objects.all()
        self.fields['campo'].widget = forms.RadioSelect()
        self.fields['campo'].empty_label = None
        self.fields['campo'].queryset = campos
        self.fields['campo'].required = campos.exists()
        self.fields['campo'].error_messages['required'] = 'Elige el campo del trabajo.'

        # Tiempo: desplegable de 15 en 15 minutos, de 15 min a 12 h (valor en horas: 1 h 30 min = 1.50).
        # TypedChoiceField solo acepta una de las opciones y la convierte en Decimal para guardarla
        self.fields['cantidad'] = forms.TypedChoiceField(choices=OPCIONES_TIEMPO, coerce=Decimal, label='Tiempo')
        if not self.is_bound and not self.instance.pk:
            self.initial['cantidad'] = '1.00'
            if horas:
                # Si la vista no ha propuesto un puesto (el del rol del empleado), el primero
                self.initial.setdefault('material', horas[0].pk)


class ConsumoForm(ApunteForm):
    """Apuntar material (Oficina). Se le pasan la familia, el tipo y lo buscado para filtrar
    la lista, igual que el formulario que recibe datos extra (Sesiones, diapositivas 26-27)."""

    def __init__(self, *args, categoria=None, tipo=None, busqueda=None, **kwargs):
        super().__init__(*args, **kwargs)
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
        self.agrupados = {}
        for material in materiales:
            nombre_tipo = material.tipo.nombre if material.tipo else 'Otros'
            self.agrupados.setdefault(nombre_tipo, []).append(material)
        # Si solo hay un material posible, se deja marcado
        if len(materiales) == 1 and not self.is_bound and not self.instance.pk:
            self.initial['material'] = materiales[0].pk


# ---------------------------------------------------------------------------
# Notas, albaranes y citas del proyecto
# ---------------------------------------------------------------------------
class NotaForm(forms.ModelForm):
    class Meta:
        model = Nota
        fields = ['texto']
        labels = {'texto': 'Nueva nota'}
        error_messages = {'texto': {'required': 'La nota está vacía.'}}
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


class AlbaranForm(forms.ModelForm):
    # Subir un albarán a un proyecto (todos los usuarios): el PDF o una foto hecha con el móvil
    TAMANO_MAXIMO = 10 * 1024 * 1024   # 10 MB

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
            'archivo': forms.FileInput(attrs={'accept': 'application/pdf,.pdf,image/*,.heic,.heif'}),
            'tipo': forms.RadioSelect(),
        }
        error_messages = {'archivo': {'required': 'Elige el PDF o la foto del albarán.'}}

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


def trabajos_agrupados(trabajos):
    """Opciones del desplegable de trabajos, agrupadas por tipo (Obras, Intervenciones, Mantenimientos,
    Urgencias) y con el cliente al lado, para encontrarlos antes cuando hay muchos."""
    grupos = {}
    for trabajo in trabajos:
        texto = trabajo.nombre + (f' · {trabajo.cliente}' if trabajo.cliente else '')
        grupos.setdefault(trabajo.get_tipo_display(), []).append((trabajo.pk, texto))
    orden = ['Obra', 'Intervención', 'Mantenimiento', 'Urgencia']
    plurales = {'Obra': 'Obras', 'Intervención': 'Intervenciones', 'Mantenimiento': 'Mantenimientos', 'Urgencia': 'Urgencias'}
    return [('', 'Elige el trabajo…')] + [(plurales[tipo], grupos[tipo]) for tipo in orden if tipo in grupos]


class CitaGestionForm(CitaForm):
    # Cita desde el apartado Citas (Oficina): además del día, la hora y el motivo, se elige el trabajo

    class Meta(CitaForm.Meta):
        fields = ['proyecto', 'fecha', 'hora', 'motivo']
        labels = dict(CitaForm.Meta.labels, proyecto='Trabajo')
        error_messages = dict(CitaForm.Meta.error_messages, proyecto={'required': 'Elige a qué trabajo va la cita.'})

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Se ofrecen los trabajos en proceso (y el de la cita, si se está editando y ya está terminado)
        trabajos = Proyecto.objects.exclude(estado='TER')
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
        fields = ['nombre', 'categoria', 'tipo', 'clase', 'unidad', 'precio', 'proveedor']
        labels = {
            'nombre': 'Nombre',
            'categoria': 'Familia',
            'tipo': 'Tipo',
            'clase': 'Clase',
            'unidad': 'Unidad',
            'precio': 'Precio por unidad (€)',
            'proveedor': 'Proveedor',
        }
        help_texts = {
            'precio': 'Cambiar el precio no modifica los apuntes ya hechos: cada apunte guarda el precio de su día.',
            'proveedor': 'Elige uno de la lista o escribe uno nuevo.',
        }
        error_messages = {'nombre': {'unique': 'Ya hay un material con ese nombre.'}}
        widgets = {
            'clase': forms.RadioSelect(),
            'precio': forms.NumberInput(attrs={'step': '0.01', 'min': '0', 'inputmode': 'decimal'}),
            'proveedor': forms.TextInput(attrs={'list': 'proveedores', 'autocomplete': 'off'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Familia obligatoria y sin la opción vacía «---------»
        self.fields['categoria'].empty_label = None
        self.fields['tipo'].empty_label = 'Sin tipo'
        self.fields['tipo'].queryset = Tipo.objects.select_related('categoria').order_by('categoria__orden', 'nombre')
        # Las tres clases y, al final, «Sin clase» para mano de obra y servicios
        self.fields['clase'].choices = Material.CLASES + [('', 'Sin clase (mano de obra)')]

    def clean(self):
        super().clean()
        categoria = self.cleaned_data.get('categoria')
        tipo = self.cleaned_data.get('tipo')
        if categoria and tipo and tipo.categoria != categoria:
            self.add_error('tipo', f'El tipo «{tipo.nombre}» es de {tipo.categoria.nombre}, no de {categoria.nombre}.')
        precio = self.cleaned_data.get('precio')
        if precio is not None and precio < 0:
            self.add_error('precio', 'El precio no puede ser negativo.')
        # Proveedor: si ya existe escrito con otras mayúsculas, se usa el que ya hay
        proveedor = limpiar_texto(self.cleaned_data.get('proveedor', ''))
        if proveedor:
            existente = Material.objects.filter(proveedor__iexact=proveedor).values_list('proveedor', flat=True).first()
            proveedor = existente or proveedor
        self.cleaned_data['proveedor'] = proveedor
        return self.cleaned_data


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


class TarifaForm(forms.Form):
    """Precio de una hora para la combinación puesto + campo elegida."""
    puesto = forms.ModelChoiceField(queryset=Material.objects.filter(unidad='H'), widget=forms.HiddenInput())
    campo = forms.ModelChoiceField(queryset=CampoHora.objects.all(), widget=forms.HiddenInput())
    precio = forms.DecimalField(label='Precio por hora (€)', max_digits=8, decimal_places=2, min_value=0,
                                widget=forms.NumberInput(attrs={'step': '0.01', 'min': '0', 'inputmode': 'decimal'}))


# ---------------------------------------------------------------------------
# Empleados (Oficina): alta, edición y baja de oficiales y peones
# ---------------------------------------------------------------------------
class EmpleadoForm(forms.ModelForm):
    """Datos de un oficial o un peón. La contraseña es obligatoria al crearlo;
    al editarlo solo se cambia si se escribe una nueva."""
    rol = forms.TypedChoiceField(
        label='Rol', coerce=int, widget=forms.RadioSelect(),
        choices=[(Usuario.OFICIAL, 'Oficial'), (Usuario.PEON, 'Peón')],
    )
    password1 = forms.CharField(label='Contraseña', required=False, strip=False, widget=forms.PasswordInput())
    password2 = forms.CharField(label='Repite la contraseña', required=False, strip=False, widget=forms.PasswordInput())

    class Meta:
        model = Usuario
        fields = ['first_name', 'last_name', 'username', 'email', 'rol', 'is_active']
        labels = {
            'first_name': 'Nombre',
            'last_name': 'Apellidos',
            'username': 'Usuario',
            'email': 'Correo electrónico',
            'is_active': 'Puede entrar en la aplicación',
        }
        help_texts = {
            'username': 'Con él inicia sesión. Sin espacios.',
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
                # Las mismas reglas que el registro (largo mínimo, no demasiado común...)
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


# ---------------------------------------------------------------------------
# Economía de un trabajo (Oficina): presupuesto acordado e ingreso
# ---------------------------------------------------------------------------
class EconomiaForm(forms.ModelForm):
    class Meta:
        model = Proyecto
        fields = ['presupuesto', 'ingreso']
        labels = {
            'presupuesto': 'Presupuesto acordado (€)',
            'ingreso': 'Ingreso (€)',
        }
        help_texts = {
            'ingreso': 'Lo cobrado, en los trabajos sin certificaciones (precio cerrado).',
        }
        widgets = {
            'presupuesto': forms.NumberInput(attrs={'step': '0.01', 'min': '0', 'inputmode': 'decimal'}),
            'ingreso': forms.NumberInput(attrs={'step': '0.01', 'min': '0', 'inputmode': 'decimal'}),
        }

    def clean(self):
        super().clean()
        for campo in ('presupuesto', 'ingreso'):
            valor = self.cleaned_data.get(campo)
            if valor is not None and valor < 0:
                self.add_error(campo, 'No puede ser negativo.')
        return self.cleaned_data


class CertificacionForm(forms.ModelForm):
    class Meta:
        model = Certificacion
        fields = ['fecha', 'importe', 'concepto']
        widgets = {
            'fecha': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'importe': forms.NumberInput(attrs={'step': '0.01', 'min': '0', 'inputmode': 'decimal'}),
            'concepto': forms.TextInput(attrs={'placeholder': 'Ej.: Certificación nº 3'}),
        }

    def clean_importe(self):
        importe = self.cleaned_data['importe']
        if importe is not None and importe <= 0:
            raise forms.ValidationError('El importe tiene que ser mayor que 0.')
        return importe


class GastoSubcontrataForm(forms.ModelForm):
    class Meta:
        model = GastoSubcontrata
        fields = ['fecha', 'empresa', 'importe', 'concepto']
        widgets = {
            'fecha': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'empresa': forms.TextInput(attrs={'placeholder': 'Ej.: Pladur Manacor SL'}),
            'importe': forms.NumberInput(attrs={'step': '0.01', 'min': '0', 'inputmode': 'decimal'}),
            'concepto': forms.TextInput(attrs={'placeholder': 'Ej.: Falso techo planta baja'}),
        }

    def clean_importe(self):
        importe = self.cleaned_data['importe']
        if importe is not None and importe <= 0:
            raise forms.ValidationError('El importe tiene que ser mayor que 0.')
        return importe
