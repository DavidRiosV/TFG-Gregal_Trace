"""Contactos (Oficina): clientes, proveedores y subcontratas en un mismo sitio, con su teléfono y su correo.
Salen también los clientes y proveedores ya escritos en trabajos y materiales, aunque aún no tengan datos."""
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.db.models import Count, Sum
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.template.defaultfilters import floatformat
from django.urls import reverse

from ..deshacer import borrar
from ..forms import ContactoForm, SubcontrataForm
from ..models import clave_nombre, Contacto, Material, PrecioProveedor, Proyecto, sin_tildes, Subcontrata
from .comun import datos_menu, volver_a
from .listas import por_paginas
from .previa import pide_previa, previa
from .proveedores import precios_por_material

__all__ = ['contactos', 'cliente_ver', 'subcontrata_ver', 'contacto_crear', 'contacto_editar', 'contacto_eliminar']

APARTADOS = {'clientes': Contacto.CLIENTE, 'proveedores': Contacto.PROVEEDOR}
# Dónde está escrito el nombre de cada tipo: modelo, campo y cómo se cuentan
USOS = {
    Contacto.CLIENTE: (Proyecto, 'cliente', 'trabajo', 'trabajos'),
    Contacto.PROVEEDOR: (Material, 'proveedor', 'material', 'materiales'),
}


# Los trabajos de un cliente o una subcontrata se enseñan separados por tipo, en este orden
GRUPOS = [('OBR', 'Obras'), ('INT', 'Intervenciones'), ('MAN', 'Mantenimientos'), ('ING', 'Ingeniería'), ('URG', 'Urgencias')]


def slug_de(tipo):
    return next(slug for slug, codigo in APARTADOS.items() if codigo == tipo)


def usos_de(tipo):
    """{clave del nombre: (nombre escrito, cuántas veces)} de los trabajos o materiales."""
    usos = {}
    if tipo == Contacto.PROVEEDOR:
        # Cada material cuenta una vez por proveedor, sea el habitual o uno de los que tienen precio apuntado
        for precios in precios_por_material().values():
            for p in precios:
                nombre, n = usos.get(p['clave'], (p['proveedor'], 0))
                usos[p['clave']] = (nombre, n + 1)
        return usos
    modelo, campo, _, _ = USOS[tipo]
    for fila in modelo.objects.exclude(**{campo: ''}).values(campo).annotate(n=Count('pk')).order_by('-n'):
        clave = clave_nombre(fila[campo])
        nombre, n = usos.get(clave, (fila[campo], 0))
        usos[clave] = (nombre, n + fila['n'])
    return usos


def url_cliente(nombre):
    # Por el nombre y no por el pk: así también se abren los que aún no tienen datos en Contactos
    return reverse('cliente_ver') + '?' + urlencode({'nombre': nombre})


def contacto_de_cliente(proyecto):
    """Contacto del cliente de un trabajo, para su ficha: sus datos y dónde ponerlos o cambiarlos."""
    if not proyecto.cliente:
        # Sin cliente no hay de quién guardar el teléfono: primero se escribe en los datos del trabajo
        return {'datos': None, 'url': reverse('proyecto_editar', args=[proyecto.pk])}
    clave = clave_nombre(proyecto.cliente)
    datos = next((c for c in Contacto.objects.filter(tipo=Contacto.CLIENTE) if clave_nombre(c.nombre) == clave), None)
    if datos:
        url = reverse('contacto_editar', args=[datos.pk]) + '?' + urlencode({'ficha': proyecto.pk})
    else:
        url = reverse('contacto_crear', args=['clientes']) + '?' + urlencode({'nombre': proyecto.cliente, 'ficha': proyecto.pk})
    return {'datos': datos, 'url': url}


def url_de_ficha(request):
    """?ficha=<id del trabajo>: se ha llegado desde su ficha, y al guardar se vuelve a ella."""
    pk = request.GET.get('ficha', '')
    if pk.isdecimal() and Proyecto.objects.filter(pk=pk).exists():
        return reverse('detalle_proyecto', args=[pk])
    return ''


def filas_de_contactos(tipo):
    _, _, uno, varios = USOS[tipo]
    usos = usos_de(tipo)
    filas = []
    for contacto in Contacto.objects.filter(tipo=tipo):
        _, n = usos.pop(clave_nombre(contacto.nombre), ('', 0))
        filas.append({'nombre': contacto.nombre, 'detalle': contacto.persona, 'telefono': contacto.telefono,
                      'correo': contacto.correo, 'direccion': contacto.direccion, 'n': n,
                      'url_editar': reverse('contacto_editar', args=[contacto.pk]),
                      'url_eliminar': '' if n else reverse('contacto_eliminar', args=[contacto.pk])})
    # Los que están escritos en trabajos o materiales y aún no tienen datos
    for nombre, n in usos.values():
        filas.append({'nombre': nombre, 'n': n, 'sin_datos': True,
                      'url_editar': reverse('contacto_crear', args=[slug_de(tipo)]) + '?' + urlencode({'nombre': nombre})})
    for fila in filas:
        if tipo == Contacto.CLIENTE:
            fila['url_ver'] = url_cliente(fila['nombre'])
        elif fila['n']:
            # Sus materiales, con su precio
            fila['url_ver'] = reverse('almacen') + '?' + urlencode({'proveedor': fila['nombre']})
        fila['uso'] = f"{fila['n']} {uno if fila['n'] == 1 else varios}" if fila['n'] else ''
    return filas


def filas_de_subcontratas():
    filas = []
    for s in Subcontrata.objects.annotate(n=Count('gastos__proyecto', distinct=True), total=Sum('gastos__importe')):
        filas.append({'nombre': s.nombre, 'detalle': s.oficio, 'telefono': s.telefono, 'correo': s.correo,
                      'uso': f"{s.n} {'trabajo' if s.n == 1 else 'trabajos'} · {floatformat(s.total, '2g')} €" if s.n else '',
                      'url_ver': reverse('subcontrata_ver', args=[s.pk]),
                      'url_editar': reverse('subcontrata_editar', args=[s.pk]),
                      'url_eliminar': '' if s.n else reverse('subcontrata_eliminar', args=[s.pk])})
    return filas


@permission_required('gestion.change_material')
def contactos(request, apartado='clientes'):
    if apartado == 'subcontratas':
        filas = filas_de_subcontratas()
        texto_nuevo = 'Nueva subcontrata'
    elif apartado in APARTADOS:
        filas = filas_de_contactos(APARTADOS[apartado])
        texto_nuevo = 'Nuevo cliente' if apartado == 'clientes' else 'Nuevo proveedor'
    else:
        raise Http404('Apartado no encontrado')
    busqueda = request.GET.get('q', '').strip()
    palabras = sin_tildes(busqueda).split()
    campos = ('nombre', 'detalle', 'telefono', 'correo', 'direccion')
    filas = [f for f in filas if all(p in sin_tildes(' '.join(f.get(c, '') for c in campos)) for p in palabras)]
    filas.sort(key=lambda f: clave_nombre(f['nombre']))
    if pide_previa(request):
        return previa(filas, lambda f: (f['nombre'], [f.get('detalle'), f.get('telefono')], f.get('url_ver') or f['url_editar']))
    paginas = por_paginas(request, filas)
    return render(request, 'gestion/contactos.html', {
        'filas': paginas['pagina'].object_list,
        'apartado': apartado,
        'url_gastos': reverse('subcontratas') if apartado == 'subcontratas' else '',
        'url_nuevo': reverse('contacto_crear', args=[apartado]),
        'texto_nuevo': texto_nuevo,
        'busqueda': busqueda,
        'nav_tipos': datos_menu(),
        'seccion': 'contactos',
    } | paginas)


def pagina_de_trabajos(request, trabajos, **datos):
    """Página de un cliente o una subcontrata: sus datos y sus trabajos, primero los que están en proceso."""
    trabajos = sorted(trabajos, key=lambda p: (-p.lugar_por_estado(), p.fecha_inicio, p.pk), reverse=True)
    grupos = [{'titulo': titulo, 'trabajos': [p for p in trabajos if p.tipo == tipo]} for tipo, titulo in GRUPOS]
    return render(request, 'gestion/contacto_trabajos.html', {
        'grupos': [g for g in grupos if g['trabajos']],
        'nav_tipos': datos_menu(),
        'seccion': 'contactos',
        **datos,
    })


@permission_required('gestion.change_material')
def cliente_ver(request):
    clave = clave_nombre(request.GET.get('nombre', ''))
    contacto = next((c for c in Contacto.objects.filter(tipo=Contacto.CLIENTE) if clave_nombre(c.nombre) == clave), None)
    trabajos = [p for p in Proyecto.objects.exclude(cliente='') if clave_nombre(p.cliente) == clave]
    if not clave or not (contacto or trabajos):
        raise Http404('Cliente no encontrado')
    if contacto:
        nombre, url_editar = contacto.nombre, reverse('contacto_editar', args=[contacto.pk]) + '?ver=1'
    else:
        nombre = usos_de(Contacto.CLIENTE)[clave][0]
        url_editar = reverse('contacto_crear', args=['clientes']) + '?' + urlencode({'nombre': nombre, 'ver': 1})
    return pagina_de_trabajos(request, trabajos, nombre=nombre, contacto=contacto, persona=contacto and contacto.persona,
                              url_editar=url_editar, apartado='clientes')


@permission_required('gestion.change_material')
def subcontrata_ver(request, pk):
    subcontrata = get_object_or_404(Subcontrata, pk=pk)
    trabajos = Proyecto.objects.filter(subcontratas__empresa=subcontrata).annotate(importe=Sum('subcontratas__importe'))
    return pagina_de_trabajos(request, trabajos, nombre=subcontrata.nombre, contacto=subcontrata, persona=subcontrata.oficio,
                              url_editar=reverse('subcontrata_editar', args=[pk]) + '?ver=1', apartado='subcontratas')


def pagina_formulario(request, formulario, titulo, apartado, url_volver=''):
    return render(request, 'gestion/catalogo_form.html', {
        'formulario': formulario,
        'titulo': titulo,
        'url_lista': url_volver or reverse('contactos', args=[apartado]),
        'texto_lista': 'Contactos',
        'nav_tipos': datos_menu(),
        'seccion': 'contactos',
    })


def cambiar_nombre(tipo, antes, ahora):
    """Pone el nombre nuevo en los trabajos o materiales que tenían el anterior. Devuelve cuántos cambia."""
    if tipo == Contacto.PROVEEDOR and ahora != antes:
        for fila in PrecioProveedor.objects.exclude(proveedor=ahora):
            if clave_nombre(fila.proveedor) == clave_nombre(antes):
                if PrecioProveedor.objects.filter(material=fila.material_id, proveedor=ahora).exists():
                    fila.delete()   # ese material ya tiene precio con el nombre nuevo
                else:
                    fila.proveedor = ahora
                    fila.save(update_fields=['proveedor'])
    modelo, campo, _, _ = USOS[tipo]
    pks = [pk for pk, nombre in modelo.objects.exclude(**{campo: ''}).exclude(**{campo: ahora}).values_list('pk', campo)
           if clave_nombre(nombre) == clave_nombre(antes)]
    return modelo.objects.filter(pk__in=pks).update(**{campo: ahora})


def subcontrata_crear(request):
    formulario = SubcontrataForm(request.POST or None)
    if request.method == 'POST' and formulario.is_valid():
        subcontrata = formulario.save()
        messages.success(request, f'«{subcontrata.nombre}» guardada en Contactos.')
        return redirect('contactos', 'subcontratas')
    return pagina_formulario(request, formulario, 'Nueva subcontrata', 'subcontratas')


@permission_required('gestion.change_material')
def contacto_crear(request, apartado):
    if apartado == 'subcontratas':
        return subcontrata_crear(request)
    if apartado not in APARTADOS:
        raise Http404('Apartado no encontrado')
    tipo = APARTADOS[apartado]
    # ?nombre=: el de un cliente o proveedor que ya está en uso y aún no tiene datos
    nombre = request.GET.get('nombre', '')
    # ?ver=1: se ha llegado desde la página del cliente, y se vuelve a ella
    ver = tipo == Contacto.CLIENTE and nombre and request.GET.get('ver') == '1'
    ficha = url_de_ficha(request)
    formulario = ContactoForm(request.POST or None, instance=Contacto(tipo=tipo), initial={'nombre': nombre})
    if request.method == 'POST' and formulario.is_valid():
        contacto = formulario.save()
        if nombre:
            cambiar_nombre(tipo, nombre, contacto.nombre)
        messages.success(request, f'«{contacto.nombre}» guardado en Contactos.')
        if ficha:
            return redirect(ficha)
        return redirect(url_cliente(contacto.nombre)) if ver else redirect('contactos', apartado)
    titulo = f'Datos de «{nombre}»' if nombre else f'Nuevo {Contacto(tipo=tipo).get_tipo_display().lower()}'
    return pagina_formulario(request, formulario, titulo, apartado, ficha or (url_cliente(nombre) if ver else ''))


@permission_required('gestion.change_material')
def contacto_editar(request, pk):
    contacto = get_object_or_404(Contacto, pk=pk)
    apartado, antes = slug_de(contacto.tipo), contacto.nombre
    ver = contacto.tipo == Contacto.CLIENTE and request.GET.get('ver') == '1'
    ficha = url_de_ficha(request)
    formulario = ContactoForm(request.POST or None, instance=contacto)
    if request.method == 'POST' and formulario.is_valid():
        formulario.save()
        # Si no, los trabajos o materiales seguirían con el nombre anterior
        cambiar_nombre(contacto.tipo, antes, contacto.nombre)
        messages.success(request, f'«{contacto.nombre}» actualizado.')
        if ficha:
            return redirect(ficha)
        return redirect(url_cliente(contacto.nombre)) if ver else volver_a(request, reverse('contactos', args=[apartado]))
    return pagina_formulario(request, formulario, f'Editar «{antes}»', apartado, ficha or (url_cliente(antes) if ver else ''))


@permission_required('gestion.change_material')
def contacto_eliminar(request, pk):
    contacto = get_object_or_404(Contacto, pk=pk)
    if request.method == 'POST':
        if clave_nombre(contacto.nombre) in usos_de(contacto.tipo):
            messages.error(request, f'«{contacto.nombre}» no se puede eliminar porque está en uso.')
        else:
            borrar(request, contacto, f'«{contacto.nombre}» eliminado de Contactos.')
    return volver_a(request, reverse('contactos', args=[slug_de(contacto.tipo)]))
