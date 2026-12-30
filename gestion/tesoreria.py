"""
Tesorería: en qué mes entra y sale el dinero de la cuenta. Todos los importes van con IVA.

Ventas: las certificaciones (anticipos, cuotas) y los ingresos que ya tienen factura.
Compras: los pagos que apunta Oficina (Pago) y los gastos de subcontratas que tienen puesto cuándo se pagan.
Cada uno cuenta el día que se pagó; si aún no se ha pagado, el día que vence; y si ya venció, hoy (se espera ya).
Una factura a un cliente sin vencimiento se espera a los 30 días.
"""
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Q
from django.urls import reverse

from .economia import MESES, NOMBRES_MES
from .models import Certificacion, con_iva, GastoSubcontrata, Ingreso, Pago, SaldoBanco

CERO = Decimal('0.00')
DIAS_COBRO = 30


@dataclass
class Movimiento:
    """Una venta o una compra, con lo que necesitan el listado y las cuentas."""
    quien: str
    numero: str
    detalle: str
    fecha: date
    importe: Decimal
    vence: date
    pagada_el: date | None
    hoy: date
    ruta: tuple   # lo que lleva la dirección de sus botones: ('pago', 12)
    proyecto: object = None

    # Las direcciones se calculan al pintar la fila y no al leer los miles de movimientos del año
    @property
    def url_editar(self):
        return reverse('factura_editar' if self.ruta[0] in ('certificacion', 'ingreso') else 'compra_editar', args=self.ruta)

    @property
    def url_pagada(self):
        return reverse('factura_pagada' if self.ruta[0] in ('certificacion', 'ingreso') else 'compra_pagada', args=self.ruta)

    @property
    def url_eliminar(self):
        # Las subcontratas se borran en su trabajo
        return reverse('pago_eliminar', args=self.ruta[1:]) if self.ruta[0] == 'pago' else ''

    @property
    def pagado(self):
        return self.pagada_el is not None

    @property
    def atrasado(self):
        return not self.pagado and self.vence < self.hoy

    @property
    def fecha_caja(self):
        return self.pagada_el or max(self.vence, self.hoy)


def solo_de(consulta, anio, desde):
    """Los que cuentan en ese año: lo que se pagó en él y lo que está sin pagar. Con «desde», también lo pagado después
    de ese día. Así no se leen todos los años cada vez. Sin año, todos."""
    if anio is None:
        return consulta
    cuentan = Q(pagada_el__isnull=True) | Q(pagada_el__year=anio)
    if desde:
        cuentan |= Q(pagada_el__gt=desde)
    return consulta.filter(cuentan)


def ventas(hoy, anio=None, desde=None):
    movimientos = []
    for clase in (Certificacion, Ingreso):
        for c in solo_de(clase.objects.exclude(factura='').select_related('proyecto'), anio, desde):
            movimientos.append(Movimiento(
                quien=c.proyecto.cliente or 'Sin cliente', numero=c.factura, detalle=c.concepto, fecha=c.fecha,
                importe=c.total_con_iva(), vence=c.vence or c.fecha + timedelta(days=DIAS_COBRO), pagada_el=c.pagada_el, hoy=hoy,
                ruta=(c.tipo_cobro(), c.pk), proyecto=c.proyecto))
    return movimientos


def compras(hoy, anio=None, desde=None):
    movimientos = [Movimiento(
        quien=p.nombre, numero=p.numero, detalle=' · '.join(filter(None, [p.get_tipo_display() if p.get_tipo_display() != p.nombre else '', p.concepto])), fecha=p.fecha,
        importe=p.importe, vence=p.vencimiento(), pagada_el=p.pagada_el, hoy=hoy,
        ruta=('pago', p.pk)) for p in solo_de(Pago.objects.all(), anio, desde)]
    for g in solo_de(GastoSubcontrata.objects.exclude(plazo='').select_related('proyecto', 'empresa'), anio, desde):
        movimientos.append(Movimiento(
            quien=g.empresa.nombre, numero='', detalle=' · '.join(filter(None, ['Subcontrata', g.concepto])), fecha=g.fecha,
            importe=con_iva(g.importe, g.iva), vence=g.vencimiento(), pagada_el=g.pagada_el, hoy=hoy,
            ruta=('subcontrata', g.pk), proyecto=g.proyecto))
    return movimientos


def suma(movimientos):
    return sum((m.importe for m in movimientos), CERO)


def por_meses(movimientos, anio):
    """Los movimientos de un año, repartidos en sus 12 meses según el día en que entra o sale el dinero."""
    meses = [[] for _ in range(12)]
    for m in movimientos:
        if m.fecha_caja.year == anio:
            meses[m.fecha_caja.month - 1].append(m)
    return meses


def flujo_del_anio(anio, hoy):
    """Lo que entra y sale cada mes y el saldo del banco al acabarlo. El saldo parte del último apuntado y le suma
    lo que entra y sale después; antes de ese mes no se sabe (None)."""
    apuntado = SaldoBanco.objects.first()
    desde = apuntado and apuntado.fecha
    entradas, salidas = ventas(hoy, anio, desde), compras(hoy, anio, desde)

    def despues_del_saldo(movimientos):
        # Lo pagado hasta ese día ya está dentro del saldo
        return [m for m in movimientos if not m.pagado or m.pagada_el > apuntado.fecha]

    meses = []
    for n, (entra, sale) in enumerate(zip(por_meses(entradas, anio), por_meses(salidas, anio)), start=1):
        saldo = None
        if apuntado and (anio, n) >= (apuntado.fecha.year, apuntado.fecha.month):
            def hasta(movimientos):
                return suma(m for m in despues_del_saldo(movimientos) if (m.fecha_caja.year, m.fecha_caja.month) <= (anio, n))
            saldo = apuntado.importe + hasta(entradas) - hasta(salidas)
        total_entra, total_sale = suma(entra), suma(sale)
        meses.append({'numero': n, 'corto': MESES[n - 1], 'nombre': NOMBRES_MES[n - 1], 'ventas': total_entra,
                      'compras': total_sale, 'neto': total_entra - total_sale, 'saldo': saldo,
                      'actual': (anio, n) == (hoy.year, hoy.month)})
    return {'meses': meses, 'apuntado': apuntado, 'ventas': entradas, 'compras': salidas}
