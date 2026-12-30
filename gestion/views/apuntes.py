"""Ficha del proyecto y apuntes de horas y material: apuntar, editar, borrar y repetir; notas."""
from datetime import date
from itertools import groupby

from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.db import transaction
from django.db.models import Case, Count, IntegerField, Sum, Value, When
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from .. import existencias
from ..deshacer import borrar
from ..economia import anios_de_proyecto, en_cuotas, estimado_y_real, material_por_clase, reparto_presupuesto, resumen
from ..forms import AlbaranForm, CertificacionForm, CitaForm, ConsumoForm, EconomiaForm, EstimacionForm, GastoSubcontrataForm, HorasForm, IngresoForm, NotaForm
from ..lector import lanzar_lecturas
from ..models import Albaran, Certificacion, Consumo, horas_texto, Ingreso, Material, Nota, precio_hora, Proyecto, puesto_ingeniero, Usuario
from ..tipos import CUOTAS
from .contactos import contacto_de_cliente
from .comun import datos_menu, filtros_material, slug_del_tipo, url_con_filtros, volver_a
from .listas import por_paginas
from .previa import pide_previa, previa_material
from .subcontratas import guardar_gasto
from .terminados import hay_que_avisar

# Cuántos se enseñan de una vez en cada pestaña de la ficha: una obra larga junta miles de apuntes
APUNTES_POR_PAGINA = 100
NOTAS_POR_PAGINA = 30
ALBARANES_POR_PAGINA = 25


def puesto_del_rol(usuario):
    """Puesto con el que apunta horas un oficial («Hora Oficial») o un peón («Hora Peón»).
    None para Oficina y el administrador, que sí eligen el puesto (o si ese puesto no existe)."""
    nombre = {Usuario.OFICIAL: 'Hora Oficial', Usuario.PEON: 'Hora Peón'}.get(usuario.rol)
    return Material.objects.filter(unidad='H', nombre=nombre).first() if nombre else None


def puesto_para(usuario, proyecto):
    """Puesto que se apunta en ese trabajo sin poder elegirlo: el del rol o, en Ingeniería, «Hora Ingeniero»."""
    return puesto_ingeniero() if proyecto.es_ingenieria() else puesto_del_rol(usuario)


def lineas_de_horas(post):
    """Datos de cada línea de un apunte de horas. Con JavaScript llegan varias líneas en listas
    (linea_material, linea_campo, linea_cantidad); sin líneas, se apunta lo elegido en el formulario."""
    materiales = post.getlist('linea_material')
    if not materiales:
        return [post]
    campos = post.getlist('linea_campo')
    cantidades = post.getlist('linea_cantidad')
    lineas = []
    for numero, material in enumerate(materiales):
        lineas.append({
            'material': material,
            'campo': campos[numero] if numero < len(campos) else '',
            'cantidad': cantidades[numero] if numero < len(cantidades) else '',
            'fecha': post.get('fecha'),
        })
    return lineas


def guardar_horas(formulario, proyecto, usuario):
    """Guarda un HorasForm ya validado como apunte de ese usuario en ese proyecto."""
    consumo = formulario.save(commit=False)
    consumo.proyecto = proyecto
    consumo.trabajador = usuario
    # El precio sale de la combinación puesto + campo y se congela en el apunte
    consumo.precio_unitario = precio_hora(consumo.material, consumo.campo)
    consumo.por_ver = hay_que_avisar(usuario, proyecto)
    consumo.save()
    return consumo


def subir_albaranes(request, proyecto):
    """Guarda los archivos enviados (uno o varios) como albaranes o fotos del proyecto. Cada uno se valida con su
    propio AlbaranForm: los que están bien se guardan y de los demás se dice por qué no.
    Devuelve (formulario para volver a enseñar si no se ha guardado ninguno, albaranes guardados)."""
    # Los archivos llegan en request.FILES (formulario con enctype multipart/form-data)
    archivos = request.FILES.getlist('archivo')
    if len(archivos) > AlbaranForm.MAXIMO_ARCHIVOS:
        formulario = AlbaranForm(request.POST, request.FILES)
        formulario.add_error('archivo', f'Has elegido {len(archivos)} archivos. Sube como mucho {AlbaranForm.MAXIMO_ARCHIVOS} de una vez.')
        return formulario, []

    formularios = [AlbaranForm(request.POST, {'archivo': archivo}) for archivo in archivos]
    validos = [f for f in formularios if f.is_valid()]
    invalidos = [f for f in formularios if not f.is_valid()]
    if len(formularios) > 1:
        for formulario in invalidos:
            motivo = ' '.join(error for errores in formulario.errors.values() for error in errores)
            messages.error(request, f"No se ha subido «{formulario.files['archivo'].name}»: {motivo}")
    if not validos:
        return (invalidos[0] if invalidos else AlbaranForm(request.POST, request.FILES)), []

    subidos = []
    for formulario in validos:
        albaran = formulario.save(commit=False)
        albaran.proyecto = proyecto
        albaran.subido_por = request.user
        albaran.save()
        subidos.append(albaran)
    # Si está activada, Claude los lee aparte y apunta su material
    lanzar_lecturas(subidos)
    if len(subidos) == 1:
        aviso = ' Se está leyendo para apuntar su material.' if subidos[0].lectura else ''
        messages.success(request, f'{subidos[0].get_tipo_display()} «{subidos[0].descripcion or subidos[0].nombre_archivo()}» {"subida" if subidos[0].tipo == "FOT" else "subido"}.{aviso}')
    else:
        aviso = ' Se están leyendo para apuntar su material.' if subidos[0].lectura else ''
        messages.success(request, f'{len(subidos)} archivos subidos.{aviso}')
    return None, subidos


def albaranes_por_tipo(proyecto):
    """Los archivos de la ficha: primero los albaranes, luego los informes y al final las fotos; en cada
    grupo, los últimos primero."""
    orden = Case(*[When(tipo=codigo, then=Value(n)) for n, (codigo, _) in enumerate(Albaran.TIPOS)],
                 default=Value(len(Albaran.TIPOS)), output_field=IntegerField())
    return (proyecto.albaranes.select_related('subido_por').prefetch_related('lineas__material', 'lineas__propuesta')
            .order_by(orden, '-fecha', '-id'))


def grupos_de_albaranes(proyecto, pagina):
    """Los archivos de esa página separados por tipo, cada grupo con su total (el de todas las páginas)."""
    if not pagina:
        return []
    totales = dict(proyecto.albaranes.order_by().values_list('tipo').annotate(Count('pk')))
    return [{'tipo': tipo, 'titulo': Albaran.PLURALES.get(tipo, 'Otros'), 'total': totales.get(tipo, 0), 'albaranes': list(suyos)}
            for tipo, suyos in groupby(pagina, key=lambda a: a.tipo)]


@permission_required('gestion.view_proyecto')
def detalle_proyecto(request, pk):
    proyecto = get_object_or_404(Proyecto.objects.select_related('creado_por'), pk=pk)
    # Recuerda el último proyecto abierto para ofrecerlo en la portada
    request.session['ultimo_proyecto'] = proyecto.pk
    request.session['ultimo_nombre'] = proyecto.nombre

    # Quién puede hacer qué: los operarios apuntan horas, notas y albaranes; el material lo apunta Oficina.
    # Se apunta en los trabajos en proceso y en los terminados (notas, albaranes y citas, en todos)
    es_oficina = request.user.has_perm('gestion.change_proyecto')
    puede_apuntar = request.user.has_perm('gestion.add_consumo') and proyecto.admite_apuntes()
    # En Ingeniería solo hay gastos (horas de ingeniero y subcontratas) y los apunta Oficina o un ingeniero
    ingenieria = proyecto.es_ingenieria()
    if ingenieria:
        puede_apuntar = puede_apuntar and es_oficina
    puede_apuntar_material = puede_apuntar and es_oficina and not ingenieria

    if pide_previa(request) and puede_apuntar_material:
        return previa_material(request, '#apuntar')

    filtros = filtros_material(request)
    opciones = {'categoria': filtros['categoria_actual'], 'tipo': filtros['tipo_actual'], 'busqueda': filtros['busqueda_material']}

    formulario = ConsumoForm(**opciones)
    # Oficiales y peones no eligen puesto: se apunta el de su rol
    puesto_fijo = puesto_para(request.user, proyecto)
    formulario_horas = HorasForm(puesto_fijo=puesto_fijo)
    formulario_nota = NotaForm()
    formulario_albaran = AlbaranForm()
    formulario_cita = CitaForm()
    formulario_economia = EconomiaForm(instance=proyecto)
    cobros = proyecto.cobros()   # certificaciones, anticipos o cuotas, según el tipo
    formulario_certificacion = CertificacionForm(cobros=cobros)
    formulario_ingreso = IngresoForm()
    # auto_id: la página tiene varios formularios con «fecha» e «importe»
    opciones_subcontrata = {'proyecto': proyecto, 'con_trabajo': False, 'auto_id': 'subcontrata_%s'}
    formulario_subcontrata = GastoSubcontrataForm(**opciones_subcontrata)
    opciones_estimacion = {'proyecto': proyecto, 'auto_id': 'estimar_%s'}
    formulario_estimacion = None   # se crea abajo: solo lo ve Oficina
    # Pestaña que se abre al cargar: Balance en Oficina; los operarios, Horas si está en proceso o Apuntes.
    # Si un formulario vuelve con errores, se abre su pestaña
    if request.user.has_perm('gestion.change_material'):
        pestana = 'economia'
    else:
        pestana = 'horas' if puede_apuntar and not proyecto.esta_terminado() else 'apuntes'

    if request.method == 'POST':
        # La página tiene varios formularios: un campo oculto «apunte» dice cuál se ha enviado
        enviado = request.POST.get('apunte')
        if ingenieria and enviado in ('material', 'albaran', 'certificacion', 'ingreso', 'economia'):
            messages.error(request, 'En Ingeniería solo se apuntan horas de ingeniero y subcontratas.')
            return redirect('detalle_proyecto', pk=proyecto.pk)

        if enviado == 'cita' and request.user.has_perm('gestion.add_cita'):
            pestana = 'citas'
            formulario_cita = CitaForm(request.POST)
            if formulario_cita.is_valid():
                cita = formulario_cita.save(commit=False)
                cita.proyecto = proyecto
                cita.creada_por = request.user
                cita.save()
                messages.success(request, f'Cita añadida para el {cita.fecha:%d/%m/%Y} ({cita.dias()}).')
                return redirect(reverse('detalle_proyecto', args=[proyecto.pk]) + '#citas')

        elif enviado == 'economia' and request.user.has_perm('gestion.change_material'):
            # Presupuesto acordado (Oficina)
            pestana = 'economia'
            formulario_economia = EconomiaForm(request.POST, instance=proyecto)
            if formulario_economia.is_valid():
                formulario_economia.save()
                messages.success(request, 'Presupuesto guardado.')
                return redirect(reverse('detalle_proyecto', args=[proyecto.pk]) + '#economia')

        elif enviado in ('certificacion', 'ingreso') and request.user.has_perm('gestion.change_material'):
            # Certificación, anticipo o cuota, u otro ingreso (Oficina)
            pestana = 'economia'
            if enviado == 'certificacion':
                formulario = formulario_certificacion = CertificacionForm(request.POST, cobros=cobros)
            else:
                formulario = formulario_ingreso = IngresoForm(request.POST)
            if formulario.is_valid():
                dato = formulario.save(commit=False)
                dato.proyecto = proyecto
                if enviado == 'certificacion':
                    dato.creada_por = request.user
                    texto = cobros['singular']
                else:
                    dato.creado_por = request.user
                    texto = 'Ingreso'
                dato.save()
                importe = f'{dato.importe:.2f}'.replace('.', ',')
                messages.success(request, f'{texto} de {importe} € apuntado.')
                return redirect(reverse('detalle_proyecto', args=[proyecto.pk]) + '#economia')

        elif enviado == 'subcontrata' and request.user.has_perm('gestion.change_material'):
            # Precio pactado o factura de una subcontrata. La empresa se elige de la lista o se añade a ella (Oficina)
            pestana = 'economia'
            formulario_subcontrata = GastoSubcontrataForm(request.POST, **opciones_subcontrata)
            if formulario_subcontrata.is_valid():
                guardar_gasto(request, formulario_subcontrata)
                return redirect(reverse('detalle_proyecto', args=[proyecto.pk]) + '#economia')

        elif enviado == 'estimacion' and request.user.has_perm('gestion.change_material'):
            # Pestaña «Presupuestar»: lo que se piensa gastar en cada campo (Oficina)
            pestana = 'presupuestar'
            formulario_estimacion = EstimacionForm(request.POST, **opciones_estimacion)
            if formulario_estimacion.is_valid():
                formulario_estimacion.save()
                messages.success(request, 'Presupuesto de gastos guardado. Abajo, en «Estimado y real», lo tienes comparado con lo gastado.'
                                 if proyecto.estimaciones.exists() else 'Presupuesto de gastos vacío: no hay nada que comparar.')
                return redirect(reverse('detalle_proyecto', args=[proyecto.pk]) + '#economia')

        elif enviado == 'nota' and request.user.has_perm('gestion.add_nota'):
            pestana = 'notas'
            formulario_nota = NotaForm(request.POST)
            if formulario_nota.is_valid():
                nota = formulario_nota.save(commit=False)
                nota.proyecto = proyecto
                nota.autor = request.user
                nota.save()
                messages.success(request, 'Observación añadida al proyecto.')
                return redirect(reverse('detalle_proyecto', args=[proyecto.pk]) + '#notas')

        elif enviado == 'albaran' and request.user.has_perm('gestion.add_albaran'):
            pestana = 'albaranes'
            formulario_albaran, subidos = subir_albaranes(request, proyecto)
            if subidos:
                return redirect(reverse('detalle_proyecto', args=[proyecto.pk]) + '#albaranes')

        elif enviado == 'horas' and puede_apuntar:
            pestana = 'horas'
            # Un apunte de horas puede llevar varias líneas (Oficial · Electricidad 4 h + Oficial · Fontanería 2 h).
            # Cada línea se valida con su propio HorasForm; si alguna falla no se guarda ninguna.
            formularios = [HorasForm(datos, puesto_fijo=puesto_fijo) for datos in lineas_de_horas(request.POST)]
            invalidos = [f for f in formularios if not f.is_valid()]
            if formularios and not invalidos:
                textos = []
                for formulario_linea in formularios:
                    consumo = guardar_horas(formulario_linea, proyecto, request.user)
                    textos.append(f'{consumo.cantidad_texto()} de {consumo.descripcion()}')
                messages.success(request, 'Apuntado: ' + '; '.join(textos) + '.')
                return redirect(reverse('detalle_proyecto', args=[proyecto.pk]) + '#horas')
            formulario_horas = invalidos[0] if invalidos else HorasForm(request.POST, puesto_fijo=puesto_fijo)
            if len(formularios) > 1:
                messages.error(request, 'Alguna línea no es válida y no se ha apuntado ninguna. Revísalas y vuelve a intentarlo.')

        elif enviado == 'material' and puede_apuntar_material:
            pestana = 'apuntar'
            formulario = ConsumoForm(request.POST, **opciones)
            if formulario.is_valid():
                consumo = formulario.save(commit=False)
                consumo.proyecto = proyecto
                consumo.trabajador = request.user
                # El precio se congela: si mañana cambia el catálogo, este apunte no cambia
                consumo.precio_unitario = consumo.material.precio
                try:
                    existencias.guardar(consumo)
                except existencias.NoHaySuficiente as error:
                    # Otra persona lo ha sacado mientras tanto
                    formulario.add_error('cantidad', error.mensaje)
                else:
                    texto = f'Apuntado: {consumo.cantidad_texto()} de {consumo.material.nombre}.'
                    if consumo.del_almacen:
                        texto += ' ' + existencias.lo_que_queda(consumo.material)
                    messages.success(request, texto)
                    # Vuelve con la misma familia y tipo abiertos, para seguir apuntando de ellos
                    return redirect(url_con_filtros(proyecto.pk, filtros, '#apuntar'))

        elif enviado == 'material':
            # Un operario no puede apuntar material aunque envíe el formulario a mano
            messages.error(request, 'El material lo apunta Oficina. Tú puedes apuntar horas, observaciones y albaranes.')
            return redirect('detalle_proyecto', pk=proyecto.pk)

    consumos = proyecto.consumos.select_related('material', 'trabajador', 'campo').order_by('-fecha', '-id')
    # Total de horas: suma de las cantidades de los apuntes cuya unidad es Hora
    horas = consumos.filter(material__unidad='H').aggregate(Sum('cantidad'))['cantidad__sum'] or 0

    # Apartado al que pertenece el proyecto, para el botón de volver y el menú
    slug_volver = slug_del_tipo(proyecto)

    apuntes = por_paginas(request, consumos, 'apuntes', APUNTES_POR_PAGINA, '#apuntes')
    notas = por_paginas(request, proyecto.notas.select_related('autor'), 'notas', NOTAS_POR_PAGINA, '#notas')
    albaranes = por_paginas(request, albaranes_por_tipo(proyecto), 'albaranes', ALBARANES_POR_PAGINA, '#albaranes')
    # El catálogo para las líneas por revisar (Oficina), solo si hay alguna: son miles de materiales
    por_revisar = request.user.has_perm('gestion.change_albaran') and any(a.lineas_por_revisar() for a in albaranes['pagina'])

    contexto = {
        'proyecto': proyecto,
        'cobros': cobros,
        'apuntes': apuntes,
        'consumos': apuntes['pagina'].object_list,
        'horas': horas,
        'horas_texto': horas_texto(horas),
        'es_oficina': es_oficina,
        'ingenieria': ingenieria,
        'puesto_sin_precio': puesto_fijo if ingenieria and puede_apuntar and not puesto_fijo.precio else None,
        'puede_apuntar': puede_apuntar,
        'puede_apuntar_material': puede_apuntar_material,
        'formulario': formulario,
        'formulario_horas': formulario_horas,
        'formulario_nota': formulario_nota,
        'formulario_albaran': formulario_albaran,
        'formulario_cita': formulario_cita,
        'pestana': pestana,
        'paginas_notas': notas,
        'notas': notas['pagina'].object_list,
        'paginas_albaranes': albaranes,
        'albaranes': albaranes['pagina'].object_list,
        'grupos_albaranes': grupos_de_albaranes(proyecto, albaranes['pagina'].object_list),
        'materiales_albaran': (Material.objects.exclude(unidad='H').order_by('categoria__orden', 'categoria__nombre', 'nombre')
                               .values('pk', 'nombre', 'categoria__nombre') if por_revisar else []),
        # Citas: primero las que quedan; luego las pasadas, de la más reciente a la más antigua
        'citas_proximas': proyecto.citas.filter(fecha__gte=date.today()),
        'citas_pasadas': proyecto.citas.filter(fecha__lt=date.today()).order_by('-fecha', '-hora'),
        'slug_volver': slug_volver,
        'nav_tipos': datos_menu(),
        'seccion': slug_volver or 'urgencias',
    }
    contexto.update(filtros)
    # Mantenimientos: a quién llamar. Solo Oficina, como el apartado Contactos
    if proyecto.tipo == 'MAN' and request.user.has_perm('gestion.change_material'):
        contexto['contacto_cliente'] = contacto_de_cliente(proyecto)
    # Pestaña Balance y «Coste total» de arriba: gastado (material, trabajadores y subcontratas), ingreso,
    # presupuesto y beneficio. Solo Oficina (los operarios no ven precios)
    if request.user.has_perm('gestion.change_material'):
        contexto['economia'] = resumen(proyecto)
        # Cuánto se lleva gastado del presupuesto inicial (barra encima del gráfico)
        economia = contexto['economia']
        if proyecto.presupuesto:
            porcentaje = round(economia.gastado * 100 / proyecto.presupuesto)
            contexto['uso_presupuesto'] = {'porcentaje': porcentaje, 'ancho': min(porcentaje, 100),
                                           'pasado': economia.gastado > proyecto.presupuesto,
                                           'diferencia': abs(proyecto.presupuesto - economia.gastado)}
        # Gráficos de la pestaña: mes a mes y el material por grupos
        contexto['grafico_meses'] = anios_de_proyecto(proyecto)
        if contexto['grafico_meses']:
            contexto['grafico_meses']['nombre_cobrado'] = cobros['cobrado']
        materiales = material_por_clase(proyecto)
        contexto['material_grupos'] = materiales
        contexto['grafico_material'] = {'nombres': [g['nombre'] for g in materiales['grupos']],
                                        'importes': [float(g['importe']) for g in materiales['grupos']],
                                        'porcentajes': [float(g['porcentaje']) for g in materiales['grupos']]}
        contexto['formulario_estimacion'] = formulario_estimacion or EstimacionForm(**opciones_estimacion)
        contexto['estimado'] = estimado_y_real(proyecto)
        contexto['formulario_economia'] = formulario_economia
        # Mantenimientos: cuánto sería cada mes si el importe se paga en 12 cuotas
        if cobros is CUOTAS and proyecto.presupuesto:
            contexto['cuotas_mensuales'] = en_cuotas(proyecto.presupuesto)
        contexto['reparto'] = reparto_presupuesto(economia)
        # Estructura de gastos (queso) y avance de la obra (barras), en la página «Presupuesto»
        partes = [('Materiales', economia.material), ('Trabajadores', economia.mano_obra), ('Subcontratas', economia.en_subcontratas)]
        if economia.gastado:
            contexto['estructura_gastos'] = {
                'filas': [{'nombre': n, 'importe': i, 'porcentaje': round(i * 100 / economia.gastado, 1)} for n, i in partes if i],
                'total': economia.gastado,
            }
            contexto['grafico_estructura'] = {'nombres': [f['nombre'] for f in contexto['estructura_gastos']['filas']],
                                              'importes': [float(f['importe']) for f in contexto['estructura_gastos']['filas']],
                                              'porcentajes': [float(f['porcentaje']) for f in contexto['estructura_gastos']['filas']]}
        if proyecto.presupuesto:
            def barra(nombre, valor, ayuda=''):
                porcentaje = round(valor * 100 / proyecto.presupuesto) if valor is not None else None
                return {'nombre': nombre, 'valor': valor, 'porcentaje': porcentaje,
                        'ancho': max(0, min(porcentaje or 0, 100)), 'ayuda': ayuda}
            ingreso = economia.ingreso_real
            contexto['avance'] = [
                barra('Presupuesto ejecutado (gastado)', economia.gastado),
                barra(cobros['cobrado'] if economia.certificado else 'Ingresado', ingreso, 'Aún sin ingresos' if ingreso is None else ''),
                barra(cobros['pendiente'] if economia.certificado else 'Pendiente de cobrar',
                      max(proyecto.presupuesto - (ingreso or 0), 0)),
                barra('Beneficio hasta ahora', economia.beneficio, 'Cuando haya ingresos' if economia.beneficio is None else ''),
            ]
        contexto['certificaciones'] = proyecto.certificaciones.all()
        contexto['ingresos'] = proyecto.ingresos.all()
        contexto['gastos_subcontrata'] = proyecto.subcontratas.select_related('empresa')
        contexto['formulario_certificacion'] = formulario_certificacion
        contexto['formulario_ingreso'] = formulario_ingreso
        contexto['formulario_subcontrata'] = formulario_subcontrata
    return render(request, 'gestion/detalle_proyecto.html', contexto)


# ---------------------------------------------------------------------------
# Editar, eliminar y repetir apuntes. El operario solo los suyos de horas; Oficina, todos.
# Con el trabajo terminado, el operario solo corrige lo que ha añadido después, y mientras Oficina no lo haya visto.
# ---------------------------------------------------------------------------
def puede_tocar_apunte(usuario, consumo):
    if not consumo.proyecto.admite_apuntes():
        return False
    if usuario.has_perm('gestion.change_proyecto'):
        return True
    return (consumo.trabajador == usuario and consumo.material.unidad == 'H'
            and (consumo.por_ver or not consumo.proyecto.esta_terminado()))


@permission_required('gestion.change_consumo')
def consumo_editar(request, pk):
    consumo = get_object_or_404(Consumo.objects.select_related('proyecto', 'material'), pk=pk)
    if not puede_tocar_apunte(request.user, consumo):
        messages.error(request, 'Solo puedes cambiar tus apuntes de horas, y en proyectos que sigan en proceso.')
        return redirect('detalle_proyecto', pk=consumo.proyecto.pk)

    material_antes = consumo.material
    campo_antes = consumo.campo
    # Un apunte de horas se edita con el selector de horas; uno de material, con la lista
    es_horas = material_antes.unidad == 'H'
    # Un oficial o un peón no cambia el puesto del apunte (solo campo, tiempo y fecha)
    puesto_fijo = material_antes if es_horas and request.user.es_operario() else None
    if pide_previa(request) and not es_horas:
        return previa_material(request)
    # Por defecto se abre la familia del material que ya tiene el apunte
    filtros = filtros_material(request, consumo.material.categoria_id)
    opciones = {'categoria': filtros['categoria_actual'], 'tipo': filtros['tipo_actual'], 'busqueda': filtros['busqueda_material']}

    if request.method == 'POST':
        if es_horas:
            formulario = HorasForm(request.POST, instance=consumo, puesto_fijo=puesto_fijo)
        else:
            formulario = ConsumoForm(request.POST, instance=consumo, **opciones)
        if formulario.is_valid():
            consumo = formulario.save(commit=False)
            # Si cambia el material (o en las horas el puesto o el campo) se toma el precio de hoy;
            # si no, se mantiene el que se guardó al apuntar
            if es_horas and (consumo.material != material_antes or consumo.campo != campo_antes):
                consumo.precio_unitario = precio_hora(consumo.material, consumo.campo)
            elif consumo.material != material_antes:
                consumo.precio_unitario = consumo.material.precio
            if hay_que_avisar(request.user, consumo.proyecto):
                consumo.por_ver, consumo.avisado = True, None   # ha cambiado: Oficina recibe el aviso con lo corregido
            try:
                existencias.guardar(consumo)
            except existencias.NoHaySuficiente as error:
                formulario.add_error('cantidad', error.mensaje)
            else:
                texto = f'Apunte de {consumo.descripcion()} actualizado.'
                if consumo.del_almacen:
                    texto += ' ' + existencias.lo_que_queda(consumo.material)
                messages.success(request, texto)
                return volver_a(request, reverse('detalle_proyecto', args=[consumo.proyecto.pk]))
    else:
        if es_horas:
            formulario = HorasForm(instance=consumo, puesto_fijo=puesto_fijo)
        else:
            formulario = ConsumoForm(instance=consumo, **opciones)

    slug = slug_del_tipo(consumo.proyecto)
    contexto = {
        'formulario': formulario,
        'es_horas': es_horas,
        'consumo': consumo,
        'proyecto': consumo.proyecto,
        'nav_tipos': datos_menu(),
        'seccion': slug or 'urgencias',
    }
    contexto.update(filtros)
    return render(request, 'gestion/consumo_form.html', contexto)


@permission_required('gestion.delete_consumo')
@transaction.atomic
def consumo_eliminar(request, pk):
    # Bloqueado hasta borrarlo: con dos clics seguidos, el almacén no lo recupera dos veces
    consumo = get_object_or_404(Consumo.objects.select_for_update(), pk=pk)
    if request.method == 'POST':
        if puede_tocar_apunte(request.user, consumo):
            vuelve = f' Vuelve al almacén: {consumo.cantidad_texto()}.' if consumo.del_almacen else ''
            borrar(request, consumo, f'Apunte de {consumo.descripcion()} eliminado.{vuelve}')
        else:
            messages.error(request, 'Solo puedes eliminar tus apuntes de horas, y en proyectos que sigan en proceso.')
    # Vuelve a la misma página de la lista
    pagina = request.POST.get('apuntes', '')
    return redirect(reverse('detalle_proyecto', args=[consumo.proyecto.pk]) + (f'?apuntes={pagina}' if pagina.isdecimal() else '') + '#apuntes')


@permission_required('gestion.add_consumo')
def consumo_repetir(request, pk):
    # Apunta otra vez lo mismo, con fecha de hoy y a nombre de quien lo pulsa
    original = get_object_or_404(Consumo.objects.select_related('proyecto', 'material'), pk=pk)
    proyecto = original.proyecto
    if request.method == 'POST':
        if not proyecto.admite_apuntes():
            messages.error(request, f'Este trabajo está {proyecto.get_estado_display().lower()} y no admite apuntes.')
        elif original.material.es_subcontrata():
            messages.error(request, 'Las subcontratas ya no se apuntan por horas: añádelas en la ficha del trabajo, con su importe.')
        elif original.material.unidad != 'H' and not request.user.has_perm('gestion.change_proyecto'):
            messages.error(request, 'El material lo apunta Oficina. Tú puedes repetir apuntes de horas.')
        else:
            # Precio de hoy, como cualquier apunte nuevo (en las horas, el del puesto + campo)
            precio = (precio_hora(original.material, original.campo) if original.material.unidad == 'H'
                      else original.material.precio)
            nuevo = Consumo(proyecto=proyecto, material=original.material, campo=original.campo,
                            cantidad=original.cantidad, precio_unitario=precio, del_almacen=original.del_almacen,
                            trabajador=request.user, fecha=date.today(), por_ver=hay_que_avisar(request.user, proyecto))
            try:
                existencias.guardar(nuevo)
            except existencias.NoHaySuficiente as error:
                messages.error(request, f'No se ha repetido. {error.mensaje}')
            else:
                texto = f'Repetido: {nuevo.cantidad_texto()} de {nuevo.descripcion()}, con fecha de hoy.'
                if nuevo.del_almacen:
                    texto += ' ' + existencias.lo_que_queda(nuevo.material)
                messages.success(request, texto)
    return redirect(reverse('detalle_proyecto', args=[proyecto.pk]) + '#apuntes')


# ---------------------------------------------------------------------------
# Notas, citas y albaranes de un proyecto
# ---------------------------------------------------------------------------
@permission_required('gestion.delete_nota')
def nota_eliminar(request, pk):
    nota = get_object_or_404(Nota.objects.select_related('proyecto'), pk=pk)
    if request.method == 'POST':
        # Cada uno borra sus notas; Oficina, todas
        if nota.autor == request.user or request.user.has_perm('gestion.change_proyecto'):
            borrar(request, nota, 'Observación eliminada.')
        else:
            messages.error(request, 'Solo puedes eliminar tus propias observaciones.')
    return volver_a(request, reverse('detalle_proyecto', args=[nota.proyecto.pk]) + '#notas')


@permission_required('gestion.change_material')
def economia_eliminar(request, modelo, pk):
    """Borra una certificación (anticipo, cuota), o un ingreso (Oficina). Solo por POST."""
    clase = {'certificacion': Certificacion, 'ingreso': Ingreso}.get(modelo)
    if clase is None:
        return redirect('index')
    dato = get_object_or_404(clase, pk=pk)
    if request.method == 'POST':
        borrar(request, dato, 'Apunte económico borrado.')
    return volver_a(request, reverse('detalle_proyecto', args=[dato.proyecto_id]) + '#economia')


@permission_required('gestion.view_proyecto')
def parte_pdf(request, pk):
    """Descarga el parte de trabajo en PDF con la plantilla de Gregal.
    Con ?importes=1 y permiso de Oficina, la versión interna con precios y resumen económico."""
    from django.http import HttpResponse
    from django.utils.text import slugify
    from ..documentos import parte_de_trabajo

    proyecto = get_object_or_404(Proyecto, pk=pk)
    con_importes = request.GET.get('importes') == '1' and request.user.has_perm('gestion.change_material')
    pdf = parte_de_trabajo(proyecto, con_importes=con_importes)
    nombre = f"parte-{slugify(proyecto.nombre)[:60]}{'-interno' if con_importes else ''}.pdf"
    respuesta = HttpResponse(pdf, content_type='application/pdf')
    # «inline»: el navegador lo abre (y desde ahí se descarga o imprime)
    respuesta['Content-Disposition'] = f'inline; filename="{nombre}"'
    return respuesta
