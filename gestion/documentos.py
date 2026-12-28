"""
Documentos en PDF con la plantilla de Gregal (biblioteca reportlab).

Parte de trabajo de un proyecto: cabecera con el logo y los datos de la empresa, los datos del
trabajo, el material y las horas apuntadas, las notas y un espacio para las firmas.
- Para el cliente o el operario: sin precios.
- Para Oficina (con_importes=True): con el precio de cada línea, los totales y el resumen económico.

reportlab dibuja el PDF por código: «platypus» coloca bloques (párrafos, tablas) uno detrás de otro
y pasa de página solo; la cabecera y el pie se dibujan en cada página con una función propia.
"""
from datetime import date
from io import BytesIO
from pathlib import Path

from django.conf import settings
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .models import horas_texto

# Datos de la empresa que salen en todos los documentos
EMPRESA = {
    'nombre': 'Gregal Ingeniería de Instalaciones SL',
    'lema': 'Trabajos de calidad para clientes de calidad',
    'web': 'instalacionesgregal.com',
}
LOGO = Path(settings.BASE_DIR) / 'gestion' / 'static' / 'img' / 'logo.png'

# Colores de la marca (los mismos que la web)
VERDE = colors.HexColor('#2E5E1E')
VERDE_SUAVE = colors.HexColor('#EEF4E8')
GRIS = colors.HexColor('#5B6655')
LINEA = colors.HexColor('#D5DECB')

ESTILOS = {
    'titulo': ParagraphStyle('titulo', fontName='Helvetica-Bold', fontSize=16, leading=20, textColor=VERDE, spaceAfter=2),
    'subtitulo': ParagraphStyle('subtitulo', fontName='Helvetica', fontSize=9.5, leading=12, textColor=GRIS),
    'seccion': ParagraphStyle('seccion', fontName='Helvetica-Bold', fontSize=11, leading=14, textColor=VERDE, spaceBefore=12, spaceAfter=5, keepWithNext=1),
    'normal': ParagraphStyle('normal', fontName='Helvetica', fontSize=9, leading=12),
    'pequeno': ParagraphStyle('pequeno', fontName='Helvetica', fontSize=8, leading=10, textColor=GRIS),
    'celda': ParagraphStyle('celda', fontName='Helvetica', fontSize=8.5, leading=10.5),
    'celda_der': ParagraphStyle('celda_der', fontName='Helvetica', fontSize=8.5, leading=10.5, alignment=TA_RIGHT),
}


def euros(valor):
    """1234.5 -> «1.234,50 €» (formato español)."""
    texto = f'{valor:,.2f}'.replace(',', '#').replace('.', ',').replace('#', '.')
    return f'{texto} €'


def numero(valor):
    """Cantidad sin ceros de sobra: 3.00 -> «3», 12.50 -> «12,5»."""
    return f'{valor.normalize():f}'.replace('.', ',')


def texto_pdf(texto):
    """Las fuentes básicas del PDF no traen «²» ni «³»: se escriben como 2 y 3 (mm² -> mm2)."""
    return texto.replace('²', '2').replace('³', '3')


def cabecera_y_pie(canvas, documento):
    """Se dibuja en cada página: logo y empresa arriba, y abajo la web y el número de página."""
    ancho, alto = A4
    canvas.saveState()
    if LOGO.exists():
        canvas.drawImage(str(LOGO), 18 * mm, alto - 30 * mm, width=14 * mm, height=14 * mm, mask='auto')
    canvas.setFillColor(VERDE)
    canvas.setFont('Helvetica-Bold', 13)
    canvas.drawString(36 * mm, alto - 21 * mm, 'Gregal')
    canvas.setFont('Helvetica', 8.5)
    canvas.setFillColor(GRIS)
    canvas.drawString(36 * mm, alto - 26 * mm, EMPRESA['nombre'])
    canvas.drawRightString(ancho - 18 * mm, alto - 21 * mm, documento.titulo_documento)
    canvas.drawRightString(ancho - 18 * mm, alto - 26 * mm, f'Emitido el {date.today():%d/%m/%Y}')
    canvas.setStrokeColor(VERDE)
    canvas.setLineWidth(1.2)
    canvas.line(18 * mm, alto - 33 * mm, ancho - 18 * mm, alto - 33 * mm)
    # Pie
    canvas.setStrokeColor(LINEA)
    canvas.setLineWidth(0.5)
    canvas.line(18 * mm, 16 * mm, ancho - 18 * mm, 16 * mm)
    canvas.setFont('Helvetica-Oblique', 8)
    canvas.drawString(18 * mm, 11 * mm, f"{EMPRESA['lema']} · {EMPRESA['web']}")
    canvas.setFont('Helvetica', 8)
    canvas.drawRightString(ancho - 18 * mm, 11 * mm, f'Página {documento.page}')
    canvas.restoreState()


def tabla(filas, anchos, columnas_derecha=(), total=False):
    """Tabla con la cabecera en verde y filas alternas; si total=True, la última fila va en negrita."""
    estilo = [
        ('BACKGROUND', (0, 0), (-1, 0), VERDE),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 8.5),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LINEBELOW', (0, 1), (-1, -1), 0.4, LINEA),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
    ]
    for fila in range(2, len(filas), 2):
        estilo.append(('BACKGROUND', (0, fila), (-1, fila), colors.HexColor('#F7F9F4')))
    for columna in columnas_derecha:
        estilo.append(('ALIGN', (columna, 0), (columna, -1), 'RIGHT'))
    if total:
        estilo += [('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold'), ('BACKGROUND', (0, -1), (-1, -1), VERDE_SUAVE)]
    resultado = Table(filas, colWidths=anchos, repeatRows=1)
    resultado.setStyle(TableStyle(estilo))
    return resultado


def parte_de_trabajo(proyecto, con_importes=False):
    """Devuelve los bytes del PDF del parte de trabajo de un proyecto."""
    buffer = BytesIO()
    documento = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                                  topMargin=40 * mm, bottomMargin=24 * mm,
                                  title=f'Parte de trabajo · {proyecto.nombre}', author=EMPRESA['nombre'])
    documento.titulo_documento = 'Parte de trabajo' + (' (interno, con importes)' if con_importes else '')
    E = ESTILOS
    bloques = [Paragraph(texto_pdf(proyecto.nombre), E['titulo']),
               Paragraph(f'{proyecto.get_tipo_display()} · {proyecto.get_estado_display()}', E['subtitulo']),
               Spacer(1, 8)]

    # ---------- Datos del trabajo ----------
    datos = [['Cliente', proyecto.cliente or '—', 'Inicio', f'{proyecto.fecha_inicio:%d/%m/%Y}'],
             ['Tipo', proyecto.get_tipo_display(), 'Fin', f'{proyecto.fecha_fin:%d/%m/%Y}' if proyecto.fecha_fin else 'En curso']]
    caja = Table(datos, colWidths=[22 * mm, 80 * mm, 18 * mm, 54 * mm])
    caja.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), VERDE_SUAVE), ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'), ('FONTNAME', (2, 0), (2, -1), 'Helvetica-Bold'),
        ('TEXTCOLOR', (0, 0), (0, -1), VERDE), ('TEXTCOLOR', (2, 0), (2, -1), VERDE),
        ('TOPPADDING', (0, 0), (-1, -1), 5), ('BOTTOMPADDING', (0, 0), (-1, -1), 5), ('LEFTPADDING', (0, 0), (-1, -1), 7),
    ]))
    bloques.append(caja)
    if proyecto.descripcion:
        bloques += [Paragraph('Descripción', E['seccion']), Paragraph(proyecto.descripcion.replace('\n', '<br/>'), E['normal'])]

    apuntes = proyecto.consumos.select_related('material', 'trabajador', 'campo').order_by('fecha', 'pk')
    materiales = [a for a in apuntes if a.material.unidad != 'H']
    horas = [a for a in apuntes if a.material.unidad == 'H']

    # ---------- Material: una línea por material, con la cantidad total ----------
    # En Ingeniería no hay material: el apartado solo sale si lo tuviera
    if materiales or not proyecto.es_ingenieria():
        bloques.append(Paragraph('Material utilizado', E['seccion']))
    if materiales:
        agrupado = {}
        for a in materiales:
            linea = agrupado.setdefault(a.material_id, {'material': a.material, 'cantidad': 0, 'importe': 0})
            linea['cantidad'] += a.cantidad
            linea['importe'] += a.total()
        filas = [['Material', 'Cantidad'] + (['Importe'] if con_importes else [])]
        for linea in sorted(agrupado.values(), key=lambda l: l['material'].nombre):
            fila = [Paragraph(texto_pdf(linea['material'].nombre), E['celda']),
                    f"{numero(linea['cantidad'])} {texto_pdf(linea['material'].abreviatura())}"]
            if con_importes:
                fila.append(euros(linea['importe']))
            filas.append(fila)
        if con_importes:
            filas.append(['Total material', '', euros(sum(l['importe'] for l in agrupado.values()))])
            anchos = [116 * mm, 30 * mm, 28 * mm]
        else:
            anchos = [140 * mm, 34 * mm]
        bloques.append(tabla(filas, anchos, columnas_derecha=(1, 2) if con_importes else (1,), total=con_importes))
    elif not proyecto.es_ingenieria():
        bloques.append(Paragraph('No se ha apuntado material.', E['pequeno']))

    # ---------- Horas ----------
    bloques.append(Paragraph('Horas de trabajo', E['seccion']))
    if horas:
        filas = [['Fecha', 'Trabajador', 'Puesto · oficio', 'Horas'] + (['Importe'] if con_importes else [])]
        for a in horas:
            quien = a.trabajador.get_full_name() or a.trabajador.username
            fila = [f'{a.fecha:%d/%m/%Y}', Paragraph(quien, E['celda']), Paragraph(texto_pdf(a.descripcion()), E['celda']), horas_texto(a.cantidad)]
            if con_importes:
                fila.append(euros(a.total()))
            filas.append(fila)
        total_horas = sum(a.cantidad for a in horas)
        filas.append(['', 'Total', '', horas_texto(total_horas)] + ([euros(sum(a.total() for a in horas))] if con_importes else []))
        anchos = [22 * mm, 46 * mm, 62 * mm, 20 * mm, 24 * mm] if con_importes else [24 * mm, 54 * mm, 72 * mm, 24 * mm]
        bloques.append(tabla(filas, anchos, columnas_derecha=(3, 4) if con_importes else (3,), total=True))
    else:
        bloques.append(Paragraph('No se han apuntado horas.', E['pequeno']))

    # ---------- Resumen económico (solo el interno) ----------
    if con_importes:
        from .economia import resumen
        e = resumen(proyecto)
        filas = [['Resumen económico', ''],
                 ['Materiales', euros(e.material)], ['Trabajadores', euros(e.mano_obra)],
                 ['Subcontratas', euros(e.en_subcontratas)], ['Total gastado', euros(e.gastado)]]
        if proyecto.presupuesto is not None:
            filas.append(['Presupuesto acordado', euros(proyecto.presupuesto)])
        if e.ingreso_real is not None:
            filas += [['Ingresos (certificado o cobrado)', euros(e.ingreso_real)],
                      ['Beneficio', f'{euros(e.beneficio)}  ({e.margen} %)' if e.margen is not None else euros(e.beneficio)]]
        bloques += [Spacer(1, 10), KeepTogether(tabla(filas, [110 * mm, 64 * mm], columnas_derecha=(1,), total=e.ingreso_real is not None))]

    # ---------- Notas ----------
    notas = proyecto.notas.select_related('autor').order_by('fecha')
    if notas:
        bloques.append(Paragraph('Observaciones', E['seccion']))
        for nota in notas:
            autor = nota.autor.get_full_name() or nota.autor.username if nota.autor else ''
            bloques.append(Paragraph(f'<font color="#5B6655">{nota.fecha:%d/%m/%Y}'
                                     f'{" · " + autor if autor else ""}:</font> {nota.texto}', E['normal']))
            bloques.append(Spacer(1, 3))

    # ---------- Firmas ----------
    firmas = Table([['Conforme del cliente', 'Por Gregal'], ['', ''], ['Nombre y firma', 'Nombre y firma']],
                   colWidths=[85 * mm, 85 * mm], rowHeights=[6 * mm, 22 * mm, 6 * mm], hAlign='LEFT')
    firmas.setStyle(TableStyle([
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'), ('FONTSIZE', (0, 0), (-1, -1), 8.5),
        ('TEXTCOLOR', (0, 0), (-1, 0), VERDE), ('TEXTCOLOR', (0, 2), (-1, 2), GRIS),
        ('BOX', (0, 1), (0, 1), 0.6, LINEA), ('BOX', (1, 1), (1, 1), 0.6, LINEA),
    ]))
    bloques += [Spacer(1, 16), KeepTogether(firmas)]

    documento.build(bloques, onFirstPage=cabecera_y_pie, onLaterPages=cabecera_y_pie)
    return buffer.getvalue()
