"""Catálogo (Oficina): materiales, familias, tipos y precios de las horas."""
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.db import transaction
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from ..forms import CampoHoraForm, CategoriaForm, MaterialForm, PuestoForm, TipoForm
from ..models import buscar_materiales, CampoHora, Categoria, Material, puesto_ingeniero, puestos_de_horas, sin_tildes, TarifaHora, Tipo
from .comun import datos_menu, proveedores_existentes
from .listas import desplegables, filtrar_lista, filtros_lista, ordenar_lista, paginar, url_cambiando
from .previa import euros, pide_previa, previa


# ---------------------------------------------------------------------------
# Catálogo de materiales (Oficina): listado con buscador, filtros y orden (listas.py), y CRUD
# ---------------------------------------------------------------------------
BOTONES_CLASE = [('PRI', 'Material principal'), ('ACC', 'Accesorios'), ('SOP', 'Soportes'), ('sin', 'Sin clase')]


@permission_required('gestion.change_material')
def lista_materiales(request):
    materiales = Material.objects.select_related('categoria', 'tipo')

    busqueda = request.GET.get('q', '').strip()
    if busqueda:
        materiales = buscar_materiales(materiales, busqueda)
    encontrados = materiales

    filtros = filtros_lista(request)
    materiales = filtrar_lista(materiales, filtros)

    # Cuántos hay de cada clase con los filtros de arriba, para los botones de clase
    conteo = {}
    for fila in materiales.values('clase').annotate(n=Count('id')).order_by():
        conteo[fila['clase'] or 'sin'] = fila['n']

    clase = request.GET.get('clase', '')
    if clase == 'sin':
        materiales, encontrados = materiales.filter(clase=''), encontrados.filter(clase='')
    elif clase in dict(Material.CLASES):
        materiales, encontrados = materiales.filter(clase=clase), encontrados.filter(clase=clase)
    else:
        clase = ''

    botones_clase = [{'texto': 'Todas', 'n': sum(conteo.values()), 'url': url_cambiando(request, clase=''), 'activa': not clase}]
    for codigo, texto in BOTONES_CLASE:
        # «Sin clase» solo sale si hay alguno (mano de obra y servicios)
        if codigo != 'sin' or conteo.get('sin'):
            botones_clase.append({'codigo': codigo, 'texto': texto, 'n': conteo.get(codigo, 0),
                                  'url': url_cambiando(request, clase=codigo), 'activa': clase == codigo})

    materiales, orden = ordenar_lista(request, materiales)
    if pide_previa(request):
        return previa(materiales, lambda m: (m.nombre, [m.categoria.nombre, m.proveedor, euros(m.precio) if m.precio else 'Sin precio'],
                                             reverse('material_editar', args=[m.pk])))

    contexto = {
        'busqueda': busqueda,
        'clase_actual': clase,
        'botones_clase': botones_clase,
        'con_filtros': bool(busqueda or clase or filtros['categoria_actual']),
        'url_sin_filtros': url_cambiando(request, categoria='', tipo='', q='', clase=''),
        # Para volver a la misma lista (con la búsqueda, los filtros y el orden) después de poner un precio
        'url_actual': request.get_full_path(),
        'nav_tipos': datos_menu(),
        'seccion': 'materiales',
    }
    contexto.update(paginar(request, materiales) | filtros | orden | desplegables(encontrados, filtros))
    return render(request, 'gestion/lista_materiales.html', contexto)


@permission_required('gestion.add_material')
def material_crear(request):
    if request.method == 'POST':
        formulario = MaterialForm(request.POST)
        if formulario.is_valid():
            material = formulario.save()
            messages.success(request, f'Material «{material.nombre}» creado en {material.categoria.nombre}.')
            # «Crear y añadir otro»: vuelve al formulario con la misma familia y tipo
            if 'otro' in request.POST:
                return redirect(reverse('material_crear') + '?' + urlencode({'categoria': material.categoria_id, 'tipo': material.tipo_id or ''}))
            return redirect(reverse('lista_materiales') + f'?categoria={material.categoria_id}')
    else:
        # Si se entra desde una familia filtrada, el formulario ya viene con ella marcada
        formulario = MaterialForm(initial={'categoria': request.GET.get('categoria', 'OTR'), 'tipo': request.GET.get('tipo') or None})

    return render(request, 'gestion/material_form.html', {
        'formulario': formulario,
        'titulo': 'Nuevo material',
        'proveedores': proveedores_existentes(),
        'nav_tipos': datos_menu(),
        'seccion': 'materiales',
    })


@permission_required('gestion.change_material')
def material_editar(request, pk):
    material = get_object_or_404(Material, pk=pk)
    if request.method == 'POST':
        formulario = MaterialForm(request.POST, instance=material)
        if formulario.is_valid():
            formulario.save()
            messages.success(request, f'Material «{material.nombre}» actualizado.')
            return redirect(reverse('lista_materiales') + f'?categoria={material.categoria_id}')
    else:
        formulario = MaterialForm(instance=material)

    return render(request, 'gestion/material_form.html', {
        'formulario': formulario,
        'material': material,
        'titulo': f'Editar «{material.nombre}»',
        'proveedores': proveedores_existentes(),
        'nav_tipos': datos_menu(),
        'seccion': 'materiales',
    })


@require_POST
@permission_required('gestion.change_material')
def material_precio(request, pk):
    """Oficina pone el precio desde la misma lista de Precios. Los apuntes ya hechos conservan el suyo."""
    material = get_object_or_404(Material, pk=pk)
    volver = request.POST.get('volver', '')
    if not volver.startswith(reverse('lista_materiales')):
        volver = reverse('lista_materiales')
    try:
        precio = Decimal(request.POST.get('precio', '').strip().replace(',', '.'))
    except InvalidOperation:
        precio = None
    if precio is None or not precio.is_finite() or precio < 0 or precio >= Decimal('1e8'):
        messages.error(request, f'Escribe el precio de «{material.nombre}» en euros (0 o más).')
        return redirect(volver)
    redondeado = precio.quantize(Decimal('0.01'))
    if precio and not redondeado:
        messages.error(request, f'El precio de «{material.nombre}» tiene que ser de al menos 0,01 €.')
        return redirect(volver)
    material.precio = redondeado
    material.save(update_fields=['precio'])
    texto = f'{redondeado:.2f} €/{material.abreviatura()}'.replace('.', ',') if redondeado else 'sin precio'
    messages.success(request, f'«{material.nombre}»: {texto}.')
    return redirect(volver)


@permission_required('gestion.delete_material')
def material_eliminar(request, pk):
    material = get_object_or_404(Material, pk=pk)
    if request.method == 'POST':
        # Un material con apuntes no se puede borrar (on_delete=PROTECT en Consumo)
        num_apuntes = material.consumos.count()
        if material.unidad == 'H':
            # Las horas son los puestos del formulario de horas (Oficial, Peón...): sin ellas no se pueden apuntar
            messages.error(request, f'«{material.nombre}» es un tipo de hora y no se puede eliminar. Puedes cambiarle el precio.')
        elif num_apuntes:
            messages.error(request, f'«{material.nombre}» no se puede eliminar porque se ha usado en {num_apuntes} apuntes. Puedes cambiarle el nombre o el precio.')
        else:
            material.delete()
            messages.success(request, f'Material «{material.nombre}» eliminado.')
    return redirect(reverse('lista_materiales') + f'?categoria={material.categoria_id}')


# ---------------------------------------------------------------------------
# Familias y tipos del catálogo (Oficina)
# ---------------------------------------------------------------------------
def codigo_categoria(nombre):
    # Código de 3 letras libre para una familia nueva: «Electricidad» -> ELE; si ya existe, ELC, EL2...
    letras = ''.join(c for c in sin_tildes(nombre).upper() if c.isalpha()) or 'FAM'
    candidatos = [letras[:3]]
    for i in range(1, len(letras) - 1):
        candidatos.append(letras[0] + letras[i:i + 2])
    for numero in range(2, 100):
        candidatos.append(letras[:2] + str(numero))
    for codigo in candidatos:
        if len(codigo) == 3 and not Categoria.objects.filter(pk=codigo).exists():
            return codigo
    return None


@permission_required('gestion.change_categoria')
def lista_categorias(request):
    # Crear una familia desde el formulario de la misma página
    if request.method == 'POST':
        formulario = CategoriaForm(request.POST)
        if formulario.is_valid():
            categoria = formulario.save(commit=False)
            categoria.codigo = codigo_categoria(categoria.nombre)
            if categoria.codigo is None:
                formulario.add_error('nombre', 'No se ha podido crear un código para esta familia. Prueba con otro nombre.')
            else:
                categoria.save()
                messages.success(request, f'Familia «{categoria.nombre}» creada.')
                return redirect('lista_categorias')
    else:
        formulario = CategoriaForm(initial={'orden': 85})

    # order_by explícito: con annotate (GROUP BY) Django no aplica el ordering del Meta
    categorias = Categoria.objects.annotate(num_materiales=Count('materiales', distinct=True),
                                            num_tipos=Count('tipos', distinct=True)).order_by('orden', 'nombre')
    return render(request, 'gestion/categorias.html', {
        'categorias': categorias,
        'formulario': formulario,
        'nav_tipos': datos_menu(),
        'seccion': 'materiales',
    })


@permission_required('gestion.change_categoria')
def categoria_editar(request, pk):
    categoria = get_object_or_404(Categoria, pk=pk)
    if request.method == 'POST':
        formulario = CategoriaForm(request.POST, instance=categoria)
        if formulario.is_valid():
            formulario.save()
            messages.success(request, f'Familia «{categoria.nombre}» actualizada.')
            return redirect('lista_categorias')
    else:
        formulario = CategoriaForm(instance=categoria)
    return render(request, 'gestion/catalogo_form.html', {
        'formulario': formulario,
        'titulo': f'Editar la familia «{categoria.nombre}»',
        'url_lista': reverse('lista_categorias'),
        'texto_lista': 'Familias',
        'nav_tipos': datos_menu(),
        'seccion': 'materiales',
    })


@permission_required('gestion.delete_categoria')
def categoria_eliminar(request, pk):
    categoria = get_object_or_404(Categoria, pk=pk)
    if request.method == 'POST':
        # PROTECT: no se puede borrar una familia que aún tiene materiales o tipos
        if categoria.materiales.exists() or categoria.tipos.exists():
            messages.error(request, f'«{categoria.nombre}» no se puede eliminar porque tiene materiales o tipos. Pásalos antes a otra familia.')
        elif categoria.estimaciones.exists():
            messages.error(request, f'«{categoria.nombre}» no se puede eliminar porque está en la pestaña «Presupuestar» de algún trabajo.')
        else:
            categoria.delete()
            messages.success(request, f'Familia «{categoria.nombre}» eliminada.')
    return redirect('lista_categorias')


@permission_required('gestion.change_tipo')
def lista_tipos(request):
    # Crear un tipo desde el formulario de la misma página
    if request.method == 'POST':
        formulario = TipoForm(request.POST)
        if formulario.is_valid():
            tipo = formulario.save()
            messages.success(request, f'Tipo «{tipo.nombre}» creado en {tipo.categoria.nombre}.')
            return redirect(reverse('lista_tipos') + f'?categoria={tipo.categoria_id}')
    else:
        formulario = TipoForm(initial={'categoria': request.GET.get('categoria') or None})

    tipos = Tipo.objects.select_related('categoria').annotate(num_materiales=Count('materiales')).order_by('categoria__orden', 'nombre')
    categoria = request.GET.get('categoria', '')
    if categoria:
        tipos = tipos.filter(categoria=categoria)
    return render(request, 'gestion/tipos.html', {
        'tipos': tipos,
        'formulario': formulario,
        'categorias': Categoria.objects.values_list('codigo', 'nombre'),
        'categoria_actual': categoria,
        'nav_tipos': datos_menu(),
        'seccion': 'materiales',
    })


@permission_required('gestion.change_tipo')
def tipo_editar(request, pk):
    tipo = get_object_or_404(Tipo, pk=pk)
    if request.method == 'POST':
        formulario = TipoForm(request.POST, instance=tipo)
        if formulario.is_valid():
            tipo = formulario.save()
            # Si el tipo cambia de familia, sus materiales cambian con él (update: una sola consulta)
            tipo.materiales.exclude(categoria=tipo.categoria).update(categoria=tipo.categoria)
            messages.success(request, f'Tipo «{tipo.nombre}» actualizado.')
            return redirect(reverse('lista_tipos') + f'?categoria={tipo.categoria_id}')
    else:
        formulario = TipoForm(instance=tipo)
    return render(request, 'gestion/catalogo_form.html', {
        'formulario': formulario,
        'titulo': f'Editar el tipo «{tipo.nombre}»',
        'url_lista': reverse('lista_tipos'),
        'texto_lista': 'Tipos',
        'ayuda': 'Si cambias la familia, todos los materiales de este tipo pasan a la nueva.',
        'nav_tipos': datos_menu(),
        'seccion': 'materiales',
    })


@permission_required('gestion.delete_tipo')
def tipo_eliminar(request, pk):
    tipo = get_object_or_404(Tipo, pk=pk)
    if request.method == 'POST':
        # SET_NULL: sus materiales no se borran, se quedan sin tipo
        num = tipo.materiales.count()
        tipo.delete()
        if num:
            messages.success(request, f'Tipo «{tipo.nombre}» eliminado. {num} materiales se han quedado sin tipo.')
        else:
            messages.success(request, f'Tipo «{tipo.nombre}» eliminado.')
    return redirect('lista_tipos')


# ---------------------------------------------------------------------------
# Precios de las horas (Oficina): el precio de una hora depende del puesto (Oficial, Peón...) y del campo
# (Electricidad, Fontanería...). Se ven y se cambian todos en una tabla: puestos en filas, campos en columnas.
# ---------------------------------------------------------------------------
def tabla_de_horas(puestos, campos, enviado=None):
    """Una fila por puesto con su precio base y una casilla por campo. Con el formulario enviado, cada casilla
    lleva lo que se ha escrito, el precio leído («nuevo») y si está mal."""
    tarifas = {(t.puesto_id, t.campo_id): t.precio for t in TarifaHora.objects.all()}
    lector = forms.DecimalField(max_digits=8, decimal_places=2, min_value=0, required=False)

    def casilla(nombre, precio, obligatoria=False, **mas):
        datos = {'nombre': nombre, 'antes': precio, 'nuevo': precio, 'mal': False, 'valor': '' if precio is None else f'{precio:.2f}'.replace('.', ',')}
        if enviado is not None and nombre in enviado:
            datos['valor'] = enviado[nombre]
            try:
                datos['nuevo'] = lector.clean(enviado[nombre].strip().replace(',', '.'))
                datos['mal'] = obligatoria and datos['nuevo'] is None
            except forms.ValidationError:
                datos['mal'] = True
        return datos | mas

    # El ingeniero no va por campos: un solo precio, el de los trabajos de Ingeniería
    return [{'puesto': puesto, 'base': casilla(f'base_{puesto.pk}', puesto.precio, obligatoria=True),
             'casillas': [casilla(f'precio_{puesto.pk}_{campo.pk}', tarifas.get((puesto.pk, campo.pk)), campo=campo)
                          for campo in campos if not puesto.es_ingeniero()]}
            for puesto in [*puestos, puesto_ingeniero()]]


def guardar_precios_horas(filas):
    """Guarda las casillas que han cambiado y devuelve cuántas son. Vacía: ese campo usa el precio base del puesto."""
    cambiados = 0
    with transaction.atomic():
        for fila in filas:
            puesto, base = fila['puesto'], fila['base']
            if base['nuevo'] != base['antes']:
                puesto.precio = base['nuevo']
                puesto.save(update_fields=['precio'])
                cambiados += 1
            for casilla in fila['casillas']:
                if casilla['nuevo'] == casilla['antes']:
                    continue
                cambiados += 1
                if casilla['nuevo'] is None:
                    TarifaHora.objects.filter(puesto=puesto, campo=casilla['campo']).delete()
                else:
                    TarifaHora.objects.update_or_create(puesto=puesto, campo=casilla['campo'], defaults={'precio': casilla['nuevo']})
    return cambiados


@permission_required('gestion.change_material')
def precios_horas(request):
    puestos = puestos_de_horas().annotate(num_apuntes=Count('consumos'))
    campos = CampoHora.objects.annotate(num_apuntes=Count('consumos'))
    formulario_puesto = PuestoForm()
    formulario_campo = CampoHoraForm()
    filas = None
    # Qué formulario abrir al volver con errores
    abierto = ''

    if request.method == 'POST':
        accion = request.POST.get('accion')
        if accion == 'puesto':
            formulario_puesto = PuestoForm(request.POST)
            if formulario_puesto.is_valid():
                # Mano de obra si existe esa familia; si no, Otros
                familia = 'MOB' if Categoria.objects.filter(pk='MOB').exists() else 'OTR'
                tipo_horas, _ = Tipo.objects.get_or_create(nombre='Horas', categoria_id=familia)
                nuevo = Material.objects.create(
                    nombre=f"Hora {formulario_puesto.cleaned_data['nombre']}",
                    categoria_id=familia,
                    tipo=tipo_horas,
                    unidad='H',
                    clase='',
                    precio=formulario_puesto.cleaned_data['precio'],
                )
                messages.success(request, f'Puesto «{nuevo.nombre_puesto()}» creado.')
                return redirect('precios_horas')
            abierto = 'puesto'
        elif accion == 'campo':
            formulario_campo = CampoHoraForm(request.POST)
            if formulario_campo.is_valid():
                nuevo = formulario_campo.save()
                messages.success(request, f'Campo «{nuevo.nombre}» creado. Pon sus precios en la tabla.')
                return redirect('precios_horas')
            abierto = 'campo'
        elif accion == 'precios':
            filas = tabla_de_horas(puestos, campos, request.POST)
            if any(casilla['mal'] for fila in filas for casilla in [fila['base'], *fila['casillas']]):
                messages.error(request, 'No se ha guardado nada: revisa las casillas en rojo. '
                                        'Cada precio va en euros, con dos decimales como mucho, y el precio base no puede faltar.')
            else:
                n = guardar_precios_horas(filas)
                if n:
                    messages.success(request, '1 precio cambiado.' if n == 1 else f'{n} precios cambiados.')
                else:
                    messages.info(request, 'No había ningún precio cambiado.')
                return redirect('precios_horas')

    return render(request, 'gestion/precios_horas.html', {
        'filas': filas or tabla_de_horas(puestos, campos),
        'puestos': puestos,
        'campos': campos,
        'formulario_puesto': formulario_puesto,
        'formulario_campo': formulario_campo,
        'abierto': abierto,
        'seccion': 'precios_horas',
        'nav_tipos': datos_menu(),
    })


@permission_required('gestion.change_material')
def puesto_eliminar(request, pk):
    puesto = get_object_or_404(Material, pk=pk, unidad='H')
    if request.method == 'POST':
        # Un puesto con horas apuntadas no se borra: se perderían esas horas (on_delete=PROTECT en Consumo)
        num_apuntes = puesto.consumos.count()
        if num_apuntes:
            messages.error(request, f'«{puesto.nombre_puesto()}» no se puede eliminar porque tiene {num_apuntes} apuntes de horas.')
        else:
            nombre = puesto.nombre_puesto()
            puesto.delete()   # sus precios por campo se borran con él (CASCADE)
            messages.success(request, f'Puesto «{nombre}» eliminado.')
    return redirect('precios_horas')


@permission_required('gestion.change_material')
def campo_hora_eliminar(request, pk):
    campo = get_object_or_404(CampoHora, pk=pk)
    if request.method == 'POST':
        num_apuntes = campo.consumos.count()
        if campo.estimaciones.exists():
            messages.error(request, f'«{campo.nombre}» no se puede eliminar porque está en la pestaña «Presupuestar» de algún trabajo.')
        elif num_apuntes:
            messages.error(request, f'«{campo.nombre}» no se puede eliminar porque tiene {num_apuntes} apuntes de horas.')
        else:
            nombre = campo.nombre
            campo.delete()
            messages.success(request, f'Campo «{nombre}» eliminado.')
    return redirect('precios_horas')
