"""
Estadísticas de los pedidos de material (Oficina).

Un «pedido» es cada apunte de material en un trabajo (lo que se pide y se gasta en la obra:
3 m de tubería, 1 termo...). Las horas no cuentan aquí.
Todo sale de los apuntes (Consumo) del año: cantidad × precio guardado en el apunte.
"""
from django.db.models import Count, DecimalField, ExpressionWrapper, F, Sum
from django.db.models.functions import ExtractMonth

from .economia import CERO, MESES
from .models import Consumo, Material

IMPORTE = ExpressionWrapper(F('cantidad') * F('precio_unitario'), output_field=DecimalField(max_digits=14, decimal_places=2))
CLASES = dict(Material.CLASES)


def porcentaje(parte, total):
    return round(parte * 100 / total, 1) if total else 0


def pedidos_material(anio):
    """Resumen de los pedidos de material de un año: totales, mes a mes por clase, por familia,
    los materiales y proveedores con más gasto y los trabajos que más material han llevado."""
    pedidos = Consumo.objects.filter(fecha__year=anio).exclude(material__unidad='H')
    total = pedidos.aggregate(t=Sum(IMPORTE))['t'] or CERO
    numero = pedidos.count()

    # Mes a mes, separado en principal / accesorios / soportes
    meses = {clase: [0.0] * 12 for clase in CLASES}
    for fila in (pedidos.annotate(mes=ExtractMonth('fecha')).values('mes', 'material__clase')
                 .annotate(t=Sum(IMPORTE)).order_by()):
        clase = fila['material__clase'] or 'PRI'
        meses[clase][fila['mes'] - 1] += round(float(fila['t']), 2)

    # Por familia (Fontanería, Climatización...)
    familias = [{'nombre': f['material__categoria__nombre'], 'importe': f['t'], 'pedidos': f['n'],
                 'porcentaje': porcentaje(f['t'], total)}
                for f in pedidos.values('material__categoria__nombre').annotate(t=Sum(IMPORTE), n=Count('id')).order_by('-t')]

    # Los 10 materiales con más gasto
    materiales = [{'nombre': m['material__nombre'], 'importe': m['t'], 'cantidad': m['c'], 'pedidos': m['n'],
                   'unidad': Material(unidad=m['material__unidad']).abreviatura(), 'porcentaje': porcentaje(m['t'], total)}
                  for m in pedidos.values('material__nombre', 'material__unidad')
                  .annotate(t=Sum(IMPORTE), c=Sum('cantidad'), n=Count('id')).order_by('-t')[:10]]

    # Proveedores (el habitual de cada material)
    proveedores = [{'nombre': p['material__proveedor'] or 'Sin proveedor', 'importe': p['t'], 'pedidos': p['n'],
                    'porcentaje': porcentaje(p['t'], total)}
                   for p in pedidos.values('material__proveedor').annotate(t=Sum(IMPORTE), n=Count('id')).order_by('-t')[:8]]

    # Los 10 trabajos que más material han llevado
    trabajos = [{'pk': t['proyecto'], 'nombre': t['proyecto__nombre'], 'tipo': t['proyecto__tipo'],
                 'importe': t['t'], 'pedidos': t['n'], 'porcentaje': porcentaje(t['t'], total)}
                for t in pedidos.values('proyecto', 'proyecto__nombre', 'proyecto__tipo')
                .annotate(t=Sum(IMPORTE), n=Count('id')).order_by('-t')[:10]]

    por_clase = {clase: sum(valores) for clase, valores in meses.items()}
    return {
        'total': total,
        'pedidos': numero,
        'media': (total / numero) if numero else CERO,
        'trabajos_con_material': pedidos.values('proyecto').distinct().count(),
        'complementos': porcentaje(por_clase['ACC'] + por_clase['SOP'], float(total)),
        'familias': familias,
        'materiales': materiales,
        'proveedores': proveedores,
        'trabajos': trabajos,
        # Para Chart.js (números normales, no Decimal)
        'grafico': {
            'meses': MESES,
            'clases': [{'nombre': CLASES[c], 'clave': c, 'datos': meses[c]} for c in CLASES],
            'familias': {'nombres': [f['nombre'] for f in familias], 'importes': [float(f['importe']) for f in familias],
                         'porcentajes': [float(f['porcentaje']) for f in familias]},
            'materiales': {'nombres': [m['nombre'] for m in materiales], 'importes': [float(m['importe']) for m in materiales]},
        },
    }
