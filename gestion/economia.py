"""
Economía de los trabajos (Oficina).

Gastos (salen de lo apuntado, no se escriben a mano):
- Materiales: los apuntes que no son horas (cantidad × precio guardado en el apunte).
- Trabajadores: los apuntes de horas (horas × precio de la hora guardado en el apunte).
- Subcontratas: lo pagado a otras empresas (GastoSubcontrata).
Ingresos:
- Si el trabajo tiene certificaciones, lo certificado (cada certificación en su mes).
- Si no, el ingreso que escribe Oficina (precio cerrado), en el mes en que se terminó.
Beneficio = ingresos − gastos. Margen = beneficio / ingresos (en %).
"""
from decimal import Decimal

from django.db.models import DecimalField, ExpressionWrapper, F, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce, ExtractMonth

from .models import Certificacion, Consumo, GastoSubcontrata, Proyecto

CERO = Decimal('0.00')
MESES = ['Ene', 'Feb', 'Mar', 'Abr', 'May', 'Jun', 'Jul', 'Ago', 'Sep', 'Oct', 'Nov', 'Dic']
DINERO = DecimalField(max_digits=14, decimal_places=2)

# Importe de cada apunte: cantidad × precio. ExpressionWrapper le dice a Django qué tipo de dato sale
IMPORTE = ExpressionWrapper(F('consumos__cantidad') * F('consumos__precio_unitario'), output_field=DINERO)
IMPORTE_APUNTE = ExpressionWrapper(F('cantidad') * F('precio_unitario'), output_field=DINERO)
ES_HORA = Q(consumos__material__unidad='H')


def suma(expresion, filtro):
    """SUM con filtro; si no hay apuntes, 0 en vez de None (Coalesce)."""
    return Coalesce(Sum(expresion, filter=filtro), Value(CERO), output_field=DINERO)


def total_de(modelo):
    """Suma de los importes de otra tabla (certificaciones o subcontratas) de cada proyecto.
    Va en una subconsulta para que no se multiplique con los apuntes al juntar tablas."""
    importes = (modelo.objects.filter(proyecto=OuterRef('pk')).order_by()
                .values('proyecto').annotate(total=Sum('importe')).values('total'))
    return Coalesce(Subquery(importes, output_field=DINERO), Value(CERO), output_field=DINERO)


def con_importes(proyectos):
    """Añade a cada proyecto material, mano_obra, horas, subcontratas y certificado en una consulta."""
    return proyectos.annotate(
        material=suma(IMPORTE, ~ES_HORA),
        mano_obra=suma(IMPORTE, ES_HORA),
        horas=suma('consumos__cantidad', ES_HORA),
        en_subcontratas=total_de(GastoSubcontrata),
        certificado=total_de(Certificacion),
    )


def porcentaje(parte, total):
    return round(parte * 100 / total, 1) if total else None


def completar(proyecto):
    """Con los importes ya calculados: gastado, ingreso_real, beneficio, margen y beneficio previsto."""
    proyecto.gastado = proyecto.material + proyecto.mano_obra + proyecto.en_subcontratas
    # Lo certificado si hay certificaciones; si no, el ingreso escrito (None: todavía sin ingresos)
    proyecto.ingreso_real = proyecto.certificado if proyecto.certificado else proyecto.ingreso
    proyecto.beneficio = proyecto.ingreso_real - proyecto.gastado if proyecto.ingreso_real is not None else None
    proyecto.margen = porcentaje(proyecto.beneficio, proyecto.ingreso_real) if proyecto.beneficio is not None else None
    # Lo que quedaría si se cobra el presupuesto: presupuesto − lo gastado hasta ahora
    proyecto.beneficio_previsto = proyecto.presupuesto - proyecto.gastado if proyecto.presupuesto is not None else None
    return proyecto


def resumen(proyecto):
    """Economía de un solo proyecto (para su pestaña en la ficha)."""
    return completar(con_importes(Proyecto.objects.filter(pk=proyecto.pk)).get())


def margen_general(proyectos):
    """Margen de todos los trabajos que ya tienen ingresos."""
    con_ingreso = [p for p in proyectos if p.ingreso_real]
    ingresos = sum((p.ingreso_real for p in con_ingreso), CERO)
    gastos = sum((p.gastado for p in con_ingreso), CERO)
    return {'margen': porcentaje(ingresos - gastos, ingresos), 'trabajos': len(con_ingreso)}


def mes_del_ingreso(proyecto):
    """Mes en que cuenta el ingreso de precio cerrado: el de fin; si no tiene, el del último apunte."""
    if proyecto.fecha_fin:
        return proyecto.fecha_fin
    ultimo = proyecto.consumos.order_by('-fecha').values_list('fecha', flat=True).first()
    return ultimo or proyecto.fecha_inicio


def mes_a_mes(anio):
    """Gastos e ingresos de cada mes del año, de todos los trabajos (página de Estadísticas)."""
    meses = [{'mes': MESES[n], 'material': CERO, 'mano_obra': CERO, 'subcontratas': CERO, 'ingresos': CERO}
             for n in range(12)]

    # Apuntes del año agrupados por mes, separando horas y material
    # (los nombres de las sumas no pueden coincidir con el campo «material» del apunte)
    apuntes = Consumo.objects.filter(fecha__year=anio).annotate(numero=ExtractMonth('fecha'))
    for fila in apuntes.values('numero').annotate(
            en_material=Sum(IMPORTE_APUNTE, filter=~Q(material__unidad='H')),
            en_mano_obra=Sum(IMPORTE_APUNTE, filter=Q(material__unidad='H'))).order_by():
        meses[fila['numero'] - 1]['material'] = fila['en_material'] or CERO
        meses[fila['numero'] - 1]['mano_obra'] = fila['en_mano_obra'] or CERO

    for fila in (GastoSubcontrata.objects.filter(fecha__year=anio).annotate(numero=ExtractMonth('fecha'))
                 .values('numero').annotate(total=Sum('importe')).order_by()):
        meses[fila['numero'] - 1]['subcontratas'] = fila['total']

    # Ingresos: las certificaciones en su mes...
    for fila in (Certificacion.objects.filter(fecha__year=anio).annotate(numero=ExtractMonth('fecha'))
                 .values('numero').annotate(total=Sum('importe')).order_by()):
        meses[fila['numero'] - 1]['ingresos'] += fila['total']
    # ...y los trabajos sin certificaciones, su ingreso en el mes en que se terminaron
    for proyecto in Proyecto.objects.filter(ingreso__isnull=False, certificaciones__isnull=True):
        fecha = mes_del_ingreso(proyecto)
        if fecha and fecha.year == anio:
            meses[fecha.month - 1]['ingresos'] += proyecto.ingreso

    for mes in meses:
        mes['gastos'] = mes['material'] + mes['mano_obra'] + mes['subcontratas']
        mes['beneficio'] = mes['ingresos'] - mes['gastos']
    return meses


# ---------- Gráficos de un solo trabajo (pestaña Economía de la ficha) ----------

def _numero(valor):
    """Decimal -> float con 2 decimales, para pasarlo al gráfico en JSON."""
    return round(float(valor), 2)


def meses_de_proyecto(proyecto):
    """Economía de un trabajo mes a mes, separada por años (para la página «Año» de la ficha).
    Devuelve {'anios': {'2026': {'material': [12 importes], 'personal': [...], 'subcontratas': [...],
    'ingresos': [...], 'horas': [...]}}, 'con_certificaciones': True/False}, o None si no hay nada."""
    anios = {}

    def mes(fecha):
        # La lista de 12 meses de ese año (se crea la primera vez) y la posición del mes (0 = enero)
        datos = anios.setdefault(str(fecha.year), {campo: [CERO] * 12 for campo in
                                                    ('material', 'personal', 'subcontratas', 'ingresos', 'horas')})
        return datos, fecha.month - 1

    for apunte in (proyecto.consumos.annotate(importe=IMPORTE_APUNTE)
                   .values('fecha', 'material__unidad', 'importe', 'cantidad')):
        datos, n = mes(apunte['fecha'])
        if apunte['material__unidad'] == 'H':
            datos['personal'][n] += apunte['importe']
            datos['horas'][n] += apunte['cantidad']
        else:
            datos['material'][n] += apunte['importe']
    for gasto in proyecto.subcontratas.all():
        datos, n = mes(gasto.fecha)
        datos['subcontratas'][n] += gasto.importe

    certificaciones = list(proyecto.certificaciones.all())
    for certificacion in certificaciones:
        datos, n = mes(certificacion.fecha)
        datos['ingresos'][n] += certificacion.importe
    if not certificaciones and proyecto.ingreso is not None:
        fecha = mes_del_ingreso(proyecto)
        if fecha:
            datos, n = mes(fecha)
            datos['ingresos'][n] += proyecto.ingreso

    if not anios:
        return None
    # Decimal -> números normales para json_script
    for datos in anios.values():
        for campo, valores in datos.items():
            datos[campo] = [_numero(v) for v in valores]
    return {'anios': anios, 'con_certificaciones': bool(certificaciones)}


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
