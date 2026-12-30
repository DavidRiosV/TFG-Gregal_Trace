"""
Economía de los trabajos (Oficina).

Gastos:
- Materiales: los apuntes que no son horas (cantidad × precio guardado en el apunte).
- Trabajadores: los apuntes de horas (horas × precio de la hora guardado en el apunte), menos las de subcontrata.
- Subcontratas: lo pagado a otras empresas (GastoSubcontrata) más las horas del puesto «Subcontrata».
Ingresos (lo primero que haya):
- Las certificaciones de obra que ha apuntado Oficina.
- Si el trabajo se cobra por horas (subcontratado a Gregal): las horas × su precio por hora.
- Si no, los ingresos que apunta Oficina en la ficha (Ingreso), cada uno en su fecha.
Beneficio = ingresos − gastos. Margen = beneficio / ingresos.
Margen estimado al terminar: con presupuesto, presupuesto − coste estimado, donde el coste estimado
sale de lo gastado y de lo avanzado (lo certificado sobre el presupuesto).
"""
from datetime import date
from decimal import Decimal

from django.db.models import DecimalField, ExpressionWrapper, F, Q, Sum
from django.db.models.functions import ExtractMonth

from .models import Certificacion, Consumo, Estimacion, GastoSubcontrata, Ingreso, Proyecto, PUESTO_SUBCONTRATA

CERO = Decimal('0.00')
MESES = ['Ene', 'Feb', 'Mar', 'Abr', 'May', 'Jun', 'Jul', 'Ago', 'Sep', 'Oct', 'Nov', 'Dic']
DINERO = DecimalField(max_digits=14, decimal_places=2)

# Importe de cada apunte: cantidad × precio. ExpressionWrapper dice a Django qué tipo de dato sale
IMPORTE_APUNTE = ExpressionWrapper(F('cantidad') * F('precio_unitario'), output_field=DINERO)
ES_HORA = Q(material__unidad='H')
# Las horas del puesto «Subcontrata» son de otra empresa: van a Subcontratas, no a Trabajadores
ES_SUBCONTRATA = Q(material__unidad='H', material__nombre__istartswith=PUESTO_SUBCONTRATA)


def clase_de_gasto(unidad, nombre):
    """En qué gasto cuenta un apunte según su material: material, personal o subcontratas."""
    if unidad != 'H':
        return 'material'
    return 'subcontratas' if nombre.lower().startswith(PUESTO_SUBCONTRATA.lower()) else 'personal'


def con_importes(proyectos):
    """Lista de los proyectos con sus importes de material, horas, subcontratas y certificado. Son cinco consultas,
    haya los proyectos que haya: los apuntes se suman aparte y no junto a los datos de cada proyecto, que con
    cientos de miles de apuntes tardaba más de un segundo."""
    proyectos = list(proyectos)
    pks = [p.pk for p in proyectos]

    def totales(modelo):
        return dict(modelo.objects.filter(proyecto__in=pks).order_by().values_list('proyecto').annotate(Sum('importe')))

    # (los nombres de las sumas no pueden coincidir con el campo «material» del apunte)
    apuntes = {fila['proyecto']: fila for fila in
               Consumo.objects.filter(proyecto__in=pks).order_by().values('proyecto').annotate(
                   en_material=Sum(IMPORTE_APUNTE, filter=~ES_HORA),
                   en_horas=Sum(IMPORTE_APUNTE, filter=ES_HORA), n_horas=Sum('cantidad', filter=ES_HORA),
                   en_horas_sub=Sum(IMPORTE_APUNTE, filter=ES_SUBCONTRATA), n_horas_sub=Sum('cantidad', filter=ES_SUBCONTRATA))}
    empresas, certificado, ingresado = totales(GastoSubcontrata), totales(Certificacion), totales(Ingreso)
    for p in proyectos:
        suyos = apuntes.get(p.pk, {})
        p.material = suyos.get('en_material') or CERO
        p.importe_horas = suyos.get('en_horas') or CERO
        p.horas = suyos.get('n_horas') or CERO
        p.importe_horas_subcontrata = suyos.get('en_horas_sub') or CERO
        p.horas_subcontrata = suyos.get('n_horas_sub') or CERO
        p.gastos_empresas = empresas.get(p.pk, CERO)
        p.certificado = certificado.get(p.pk, CERO)
        p.ingresado = ingresado.get(p.pk)   # None si no tiene ninguno
    return proyectos


def porcentaje(parte, total):
    return round(parte * 100 / total, 1) if total else None


def completar(proyecto):
    """Con los importes ya calculados: gastado, ingreso_real, beneficio, margen y estimaciones."""
    proyecto.mano_obra = proyecto.importe_horas - proyecto.importe_horas_subcontrata
    proyecto.horas_trabajadores = proyecto.horas - proyecto.horas_subcontrata
    proyecto.en_subcontratas = proyecto.gastos_empresas + proyecto.importe_horas_subcontrata
    proyecto.trabajo = proyecto.mano_obra + proyecto.en_subcontratas   # casilla «Horas» de la ficha
    proyecto.gastado = proyecto.material + proyecto.trabajo
    if proyecto.certificado:
        proyecto.ingreso_real = proyecto.certificado
    elif proyecto.subcontratada and proyecto.precio_hora_subcontrata:
        proyecto.ingreso_real = proyecto.horas * proyecto.precio_hora_subcontrata
    else:
        # None: todavía no hay ningún ingreso (por ejemplo, un trabajo en proceso)
        proyecto.ingreso_real = proyecto.ingresado
    # Sin ingreso no hay beneficio real: solo el previsto, si hay presupuesto
    proyecto.beneficio = proyecto.ingreso_real - proyecto.gastado if proyecto.ingreso_real is not None else None
    proyecto.margen = porcentaje(proyecto.beneficio, proyecto.ingreso_real) if proyecto.beneficio is not None else None
    proyecto.beneficio_previsto = proyecto.presupuesto - proyecto.gastado if proyecto.presupuesto is not None else None

    # Estimación al terminar (solo con presupuesto)
    proyecto.avance = None
    proyecto.avance_pct = None
    proyecto.coste_estimado = None
    proyecto.margen_estimado = None
    if proyecto.presupuesto:
        if proyecto.esta_terminado():
            proyecto.coste_estimado = proyecto.gastado
        elif proyecto.certificado and proyecto.certificado >= proyecto.presupuesto / 10:
            # (con menos de un 10 % certificado la estimación no es fiable)
            # Lo certificado dice cuánto se ha avanzado: con un 40 % hecho, el coste final ≈ gastado / 0,4
            proyecto.avance = min(proyecto.certificado / proyecto.presupuesto, Decimal('1'))
            proyecto.coste_estimado = proyecto.gastado / proyecto.avance
            proyecto.avance_pct = round(proyecto.avance * 100)
        if proyecto.coste_estimado is not None:
            ingreso_final = proyecto.ingreso_real if proyecto.esta_terminado() and proyecto.ingreso_real else proyecto.presupuesto
            proyecto.margen_estimado = porcentaje(ingreso_final - proyecto.coste_estimado, ingreso_final)
    if proyecto.margen_estimado is None and proyecto.margen is not None:
        proyecto.margen_estimado = proyecto.margen
    return proyecto


def resumen(proyecto):
    """Economía de un solo proyecto (para su pestaña en la ficha)."""
    return completar(con_importes(Proyecto.objects.filter(pk=proyecto.pk))[0])


def margen_general(proyectos):
    """Margen de todos los trabajos que ya tienen ingreso, y el estimado de los que tienen estimación."""
    con_ingreso = [p for p in proyectos if p.ingreso_real]
    ingresos = sum((p.ingreso_real for p in con_ingreso), CERO)
    gastos = sum((p.gastado for p in con_ingreso), CERO)
    estimados = [p for p in proyectos if p.coste_estimado is not None]
    base = sum(((p.ingreso_real if p.esta_terminado() and p.ingreso_real else p.presupuesto) for p in estimados), CERO)
    coste = sum((p.coste_estimado for p in estimados), CERO)
    return {
        'margen': porcentaje(ingresos - gastos, ingresos),
        'trabajos': len(con_ingreso),
        'margen_estimado': porcentaje(base - coste, base),
        'trabajos_estimados': len(estimados),
    }


def mes_a_mes(anio):
    """Evaluación de cada mes del año (todos los trabajos): certificaciones e ingresos, trabajadores,
    subcontratas, materiales y beneficio."""
    meses = [{'mes': MESES[n], 'material': CERO, 'mano_obra': CERO, 'subcontratas': CERO, 'ingresos': CERO}
             for n in range(12)]

    apuntes = Consumo.objects.filter(fecha__year=anio).annotate(numero=ExtractMonth('fecha'))
    # (los nombres de las sumas no pueden coincidir con el campo «material» del apunte)
    de_subcontrata = Q(material__unidad='H', material__nombre__istartswith=PUESTO_SUBCONTRATA)
    for fila in apuntes.values('numero').annotate(
            en_material=Sum(IMPORTE_APUNTE, filter=~Q(material__unidad='H')),
            en_horas=Sum(IMPORTE_APUNTE, filter=Q(material__unidad='H')),
            en_horas_sub=Sum(IMPORTE_APUNTE, filter=de_subcontrata)).order_by():
        mes = meses[fila['numero'] - 1]
        mes['material'] = fila['en_material'] or CERO
        mes['subcontratas'] = fila['en_horas_sub'] or CERO
        mes['mano_obra'] = (fila['en_horas'] or CERO) - mes['subcontratas']

    for fila in (GastoSubcontrata.objects.filter(fecha__year=anio).annotate(numero=ExtractMonth('fecha'))
                 .values('numero').annotate(total=Sum('importe')).order_by()):
        meses[fila['numero'] - 1]['subcontratas'] += fila['total']

    # Ingresos: certificaciones de cada mes
    for fila in (Certificacion.objects.filter(fecha__year=anio).annotate(numero=ExtractMonth('fecha'))
                 .values('numero').annotate(total=Sum('importe')).order_by()):
        meses[fila['numero'] - 1]['ingresos'] += fila['total']

    # Trabajos sin certificaciones: por horas, cada mes sus horas × precio; si no, los ingresos de cada mes
    sin_cert = Q(proyecto__certificaciones__isnull=True)
    horas_sub = apuntes.filter(sin_cert, material__unidad='H', proyecto__subcontratada=True,
                               proyecto__precio_hora_subcontrata__isnull=False)
    precio_sub = ExpressionWrapper(F('cantidad') * F('proyecto__precio_hora_subcontrata'), output_field=DINERO)
    for fila in horas_sub.values('numero').annotate(total=Sum(precio_sub)).order_by():
        meses[fila['numero'] - 1]['ingresos'] += fila['total'] or CERO
    sueltos = (Ingreso.objects.filter(sin_cert, fecha__year=anio)
               .exclude(proyecto__subcontratada=True, proyecto__precio_hora_subcontrata__isnull=False))
    for fila in (sueltos.annotate(numero=ExtractMonth('fecha'))
                 .values('numero').annotate(total=Sum('importe')).order_by()):
        meses[fila['numero'] - 1]['ingresos'] += fila['total']

    for mes in meses:
        mes['gastos'] = mes['material'] + mes['mano_obra'] + mes['subcontratas']
        mes['beneficio'] = mes['ingresos'] - mes['gastos']
    return meses


# ---------- Gráficos de un solo trabajo (pestaña Economía de la ficha) ----------

def _numero(valor):
    """Decimal -> float con 2 decimales, para pasarlo al gráfico en JSON."""
    return round(float(valor), 2)


def repartir(ingreso, datos, mes, proyecto):
    """Reparte el ingreso previsto (el presupuesto) entre los meses del trabajo, en proporción a lo gastado
    cada mes (si en un mes se hizo el 40 % del trabajo, se le cuenta el 40 % del precio).
    Sin gastos, todo va al mes en que se terminó o empezó."""
    gastos = {clave: v['material'] + v['personal'] + v['subcontratas'] for clave, v in datos.items()}
    total = sum(gastos.values())
    if not total:
        fecha = proyecto.fecha_fin or proyecto.fecha_inicio
        if fecha:
            mes(fecha)['ingresos'] += ingreso
        return
    claves = sorted(clave for clave, gasto in gastos.items() if gasto)
    repartido = CERO
    for clave in claves[:-1]:
        parte = (ingreso * gastos[clave] / total).quantize(Decimal('0.01'))
        datos[clave]['ingresos'] += parte
        repartido += parte
    datos[claves[-1]]['ingresos'] += ingreso - repartido     # lo que sobra del redondeo, al último


def meses_de_proyecto(proyecto):
    """Evaluación mensual de un trabajo: certificaciones (o ingresos), trabajadores, subcontratas,
    materiales, beneficio del mes y lo gastado acumulado para compararlo con el presupuesto.
    Va del primer al último mes con algún movimiento."""
    datos = {}   # (año, mes) -> importes
    vacio = {'material': CERO, 'personal': CERO, 'subcontratas': CERO, 'ingresos': CERO}

    def mes(fecha):
        return datos.setdefault((fecha.year, fecha.month), dict(vacio))

    apuntes = proyecto.consumos.all()
    for apunte in (apuntes.values('fecha', 'material__unidad', 'material__nombre')
                   .annotate(total=Sum(IMPORTE_APUNTE)).order_by()):
        clave = clase_de_gasto(apunte['material__unidad'], apunte['material__nombre'])
        mes(apunte['fecha'])[clave] += apunte['total'] or CERO
    for gasto in proyecto.subcontratas.all():
        mes(gasto.fecha)['subcontratas'] += gasto.importe

    certificaciones = list(proyecto.certificaciones.all())
    ingresos = list(proyecto.ingresos.all())
    previsto = False
    if certificaciones:
        for certificacion in certificaciones:
            mes(certificacion.fecha)['ingresos'] += certificacion.importe
    elif proyecto.subcontratada and proyecto.precio_hora_subcontrata:
        for apunte in apuntes.filter(material__unidad='H').values('fecha').annotate(horas=Sum('cantidad')).order_by():
            mes(apunte['fecha'])['ingresos'] += apunte['horas'] * proyecto.precio_hora_subcontrata
    elif ingresos:
        for ingreso in ingresos:
            mes(ingreso.fecha)['ingresos'] += ingreso.importe
    elif proyecto.presupuesto and proyecto.estado == 'PRO':
        # En curso y sin cobrar todavía: se enseña lo previsto (el presupuesto repartido igual)
        previsto = True
        repartir(proyecto.presupuesto, datos, mes, proyecto)

    # Solo los meses con movimiento; sin ningún apunte no hay gráfico
    if not datos:
        return None

    (anio, numero), fin = min(datos), max(datos)
    resultado = {'meses': [], 'material': [], 'personal': [], 'subcontratas': [], 'ingresos': [], 'beneficio': [],
                 'acumulado': [], 'con_certificaciones': bool(certificaciones), 'previsto': previsto,
                 'presupuesto': _numero(proyecto.presupuesto) if proyecto.presupuesto is not None else None}
    acumulado = CERO
    while (anio, numero) <= fin:   # también los meses sin movimiento entre el primero y el último
        valores = datos.get((anio, numero), vacio)
        gasto = valores['material'] + valores['personal'] + valores['subcontratas']
        acumulado += gasto
        resultado['meses'].append(f'{MESES[numero - 1]} {str(anio)[2:]}')
        for clave in ('material', 'personal', 'subcontratas', 'ingresos'):
            resultado[clave].append(_numero(valores[clave]))
        resultado['beneficio'].append(_numero(valores['ingresos'] - gasto))
        resultado['acumulado'].append(_numero(acumulado))
        numero += 1
        if numero == 13:
            anio, numero = anio + 1, 1
    return resultado


def en_cuotas(importe, meses=12):
    """Un importe pagado en cuotas mensuales iguales, al céntimo. La última lleva lo que sobra del redondeo."""
    cuota = (importe / meses).quantize(Decimal('0.01'))
    return {'meses': meses, 'cuota': cuota, 'ultima': importe - cuota * (meses - 1)}


def reparto_presupuesto(economia):
    """Cómo se reparte el presupuesto: materiales, trabajadores, subcontratas y lo que queda (beneficio).
    Si lo gastado pasa del presupuesto, no queda beneficio y se indica la pérdida."""
    presupuesto = economia.presupuesto
    if not presupuesto:
        return None
    partes = [('Materiales', economia.material), ('Trabajadores', economia.mano_obra),
              ('Subcontratas', economia.en_subcontratas)]
    queda = presupuesto - economia.gastado
    if queda > 0:
        partes.append(('Beneficio (lo que queda)', queda))
    base = max(presupuesto, economia.gastado)
    return {
        'nombres': [nombre for nombre, _ in partes],
        'importes': [_numero(importe) for _, importe in partes],
        'porcentajes': [float(porcentaje(importe, base)) for _, importe in partes],
        'filas': [{'nombre': n, 'importe': i, 'porcentaje': porcentaje(i, base)} for n, i in partes],
        'perdida': -queda if queda < 0 else None,
    }


def estimado_y_real(proyecto):
    """Lo que se pensaba gastar (pestaña «Presupuestar») frente a lo gastado, campo a campo. None si no hay estimación.
    Lo gastado en algo que no se había estimado también sale, con 0 estimado: así el total es el gasto del Balance."""
    estimaciones = list(proyecto.estimaciones.select_related('campo', 'familia'))
    if not estimaciones:
        return None
    sin_campo = 'Ingeniero' if proyecto.es_ingenieria() else 'Sin campo'
    partes = {clase: {} for clase, _ in Estimacion.CLASES}   # clase -> nombre -> [estimado, real]

    def sumar(clase, nombre, estimado=CERO, real=CERO):
        fila = partes[clase].setdefault(nombre, [CERO, CERO])
        fila[0] += estimado
        fila[1] += real

    for e in estimaciones:
        nombres = {Estimacion.HORAS: e.campo.nombre if e.campo else sin_campo,
                   Estimacion.MATERIAL: e.familia.nombre if e.familia else 'Otros'}
        sumar(e.clase, nombres.get(e.clase, 'Subcontratas'), estimado=e.importe)
    for a in (proyecto.consumos.values('material__unidad', 'material__nombre', 'material__categoria__nombre', 'campo__nombre')
              .annotate(total=Sum(IMPORTE_APUNTE)).order_by()):
        clase = clase_de_gasto(a['material__unidad'], a['material__nombre'])
        if clase == 'material':
            sumar(Estimacion.MATERIAL, a['material__categoria__nombre'], real=a['total'])
        elif clase == 'personal':
            sumar(Estimacion.HORAS, a['campo__nombre'] or sin_campo, real=a['total'])
        else:
            sumar(Estimacion.SUBCONTRATAS, 'Subcontratas', real=a['total'])
    pagado = proyecto.subcontratas.aggregate(total=Sum('importe'))['total']
    if pagado:
        sumar(Estimacion.SUBCONTRATAS, 'Subcontratas', real=pagado)

    def comparar(nombre, estimado, real):
        """porcentaje: lo gastado sobre lo estimado (None si no se había estimado nada)."""
        parte = round(real * 100 / estimado) if estimado else None
        return {'nombre': nombre, 'estimado': estimado, 'real': real, 'diferencia': abs(estimado - real),
                'pasado': real > estimado, 'porcentaje': parte, 'ancho': min(parte, 100) if parte is not None else (100 if real else 0)}

    grupos = []
    for clase, titulo in Estimacion.CLASES:
        filas = [comparar(nombre, *importes) for nombre, importes in sorted(partes[clase].items()) if any(importes)]
        if filas:
            suma_grupo = comparar(titulo, sum(f['estimado'] for f in filas), sum(f['real'] for f in filas))
            grupos.append({**suma_grupo, 'filas': filas})
    total = comparar('Total', sum(g['estimado'] for g in grupos), sum(g['real'] for g in grupos))
    beneficio = proyecto.presupuesto - total['estimado'] if proyecto.presupuesto else None
    return {'grupos': grupos, 'total': total, 'beneficio': beneficio,
            'perdida': -beneficio if beneficio is not None and beneficio < 0 else None,
            'margen': porcentaje(beneficio, proyecto.presupuesto) if beneficio is not None else None}


def material_por_clase(proyecto):
    """Gasto de material de un trabajo repartido en principal, accesorios y soportes, con su %."""
    nombres = {'PRI': 'Material principal', 'ACC': 'Accesorios', 'SOP': 'Soportes', '': 'Otros'}
    totales = dict.fromkeys(nombres, CERO)
    filas = (proyecto.consumos.exclude(material__unidad='H')
             .values('material__clase').annotate(total=Sum(IMPORTE_APUNTE)).order_by())
    for fila in filas:
        totales[fila['material__clase'] or ''] += fila['total'] or CERO
    total = sum(totales.values())
    grupos = []
    for clave, nombre in nombres.items():
        if clave == '' and not totales[clave]:
            continue   # «Otros» solo si hay material sin clase
        grupos.append({'clave': clave or 'OTR', 'nombre': nombre, 'importe': totales[clave],
                       'porcentaje': porcentaje(totales[clave], total) or 0})
    return {'total': total, 'grupos': grupos}


def dias_de_proyecto(proyecto):
    """Economía de un trabajo día a día, agrupada por meses (para el gráfico de la ficha, que enseña
    un mes y deja pasar al anterior o al siguiente).
    Cada mes trae, por día: materiales, trabajadores, subcontratas e ingresos.
    Ingresos: las certificaciones el día que se emiten; si se cobra por horas, las horas de cada día por
    su precio; si no, los ingresos apuntados en su fecha. Sin nada cobrado, lo previsto: el presupuesto
    repartido según lo gastado cada día."""
    from calendar import monthrange
    dias = {}   # fecha -> importes
    vacio = {'material': CERO, 'personal': CERO, 'subcontratas': CERO, 'ingresos': CERO, 'horas': CERO}

    def dia(fecha):
        return dias.setdefault(fecha, dict(vacio))

    apuntes = proyecto.consumos.all()
    for apunte in (apuntes.values('fecha', 'material__unidad', 'material__nombre')
                   .annotate(total=Sum(IMPORTE_APUNTE), cantidad=Sum('cantidad')).order_by()):
        clave = clase_de_gasto(apunte['material__unidad'], apunte['material__nombre'])
        dia(apunte['fecha'])[clave] += apunte['total'] or CERO
        if apunte['material__unidad'] == 'H':
            dia(apunte['fecha'])['horas'] += apunte['cantidad'] or CERO   # para el resumen mensual
    for gasto in proyecto.subcontratas.all():
        dia(gasto.fecha)['subcontratas'] += gasto.importe

    tipo_ingreso = 'ingresos'
    certificaciones = list(proyecto.certificaciones.all())
    ingresos = list(proyecto.ingresos.all())
    if certificaciones:
        tipo_ingreso = 'certificaciones'
        for certificacion in certificaciones:
            dia(certificacion.fecha)['ingresos'] += certificacion.importe
    elif proyecto.subcontratada and proyecto.precio_hora_subcontrata:
        for apunte in apuntes.filter(material__unidad='H').values('fecha').annotate(horas=Sum('cantidad')).order_by():
            dia(apunte['fecha'])['ingresos'] += apunte['horas'] * proyecto.precio_hora_subcontrata
    elif ingresos:
        for ingreso in ingresos:
            dia(ingreso.fecha)['ingresos'] += ingreso.importe
    elif proyecto.presupuesto and proyecto.estado == 'PRO':
        # En curso y sin cobrar todavía: lo previsto
        precio, tipo_ingreso = proyecto.presupuesto, 'previsto'
        gastos = {f: v['material'] + v['personal'] + v['subcontratas'] for f, v in dias.items()}
        total = sum(gastos.values())
        if total:
            con_gasto = sorted(f for f, g in gastos.items() if g)
            repartido = CERO
            for fecha in con_gasto[:-1]:
                parte = (precio * gastos[fecha] / total).quantize(Decimal('0.01'))
                dias[fecha]['ingresos'] += parte
                repartido += parte
            dias[con_gasto[-1]]['ingresos'] += precio - repartido
        elif proyecto.fecha_fin or proyecto.fecha_inicio:
            dia(proyecto.fecha_fin or proyecto.fecha_inicio)['ingresos'] += precio
    if not dias:
        return None

    meses = []
    for anio, numero in sorted({(f.year, f.month) for f in dias}):
        largo = monthrange(anio, numero)[1]
        mes = {'clave': f'{anio}-{numero:02d}', 'nombre': f'{NOMBRES_MES[numero - 1]} {anio}',
               'dias': list(range(1, largo + 1))}
        for campo in ('material', 'personal', 'subcontratas', 'ingresos', 'horas'):
            mes[campo] = [_numero(dias.get(date(anio, numero, d), vacio)[campo]) for d in mes['dias']]
        meses.append(mes)
    return {'meses': meses, 'tipo_ingreso': tipo_ingreso}


NOMBRES_MES = ['Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio', 'Julio', 'Agosto', 'Septiembre',
               'Octubre', 'Noviembre', 'Diciembre']


def anios_de_proyecto(proyecto):
    """Economía de un trabajo mes a mes, separada por años (gráficos de la pestaña Economía).
    Usa las mismas reglas de ingresos que dias_de_proyecto (certificaciones, por horas,
    ingresos apuntados o lo previsto) y suma los días de cada mes.
    Devuelve {'anios': {'2026': {'material': [12 importes], 'personal': [...], 'subcontratas': [...],
    'ingresos': [...], 'horas': [...]}}, 'con_certificaciones': True/False, 'tipo_ingreso': ...},
    o None si no hay nada."""
    por_dias = dias_de_proyecto(proyecto)
    if not por_dias:
        return None
    campos = ('material', 'personal', 'subcontratas', 'ingresos', 'horas')
    anios = {}
    for mes in por_dias['meses']:
        anio, numero = mes['clave'].split('-')
        datos = anios.setdefault(anio, {campo: [0] * 12 for campo in campos})
        for campo in campos:
            datos[campo][int(numero) - 1] = round(sum(mes[campo]), 2)
    return {'anios': anios, 'con_certificaciones': por_dias['tipo_ingreso'] == 'certificaciones',
            'tipo_ingreso': por_dias['tipo_ingreso']}
