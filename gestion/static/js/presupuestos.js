// Montaje de presupuestos (Oficina). Todo se hace en el navegador: los PDF no salen del equipo.
// Librerías: pdf-lib (window.PDFLib) para montar el PDF y pdf.js para leer el resumen y la vista previa.
const raiz = document.getElementById("presu");
const pdfjsLib = await import(raiz.dataset.pdfjs);
pdfjsLib.GlobalWorkerOptions.workerSrc = raiz.dataset.worker;
const logoBytes = new Uint8Array(await (await fetch(raiz.dataset.logo)).arrayBuffer());

// Motor de montaje de presupuestos Gregal
// Funciona en navegador y en Node: recibe PDFLib como parámetro.

const A4W = 595.28, A4H = 841.89;
const M = 14; // margen lateral

const norm = (s) => (s || "").normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/\s+/g, "").toUpperCase();

// ---------- Análisis del resumen de Presto (texto de pdf.js) ----------
// items: textContent.items de pdf.js (transform[4]=x, transform[5]=y desde abajo)
function analyzeResumen(items, pageW, pageH) {
  const its = items.filter((i) => i.str && i.str.trim()).map((i) => ({
    s: i.str, x: i.transform[4], y: i.transform[5], h: i.height || Math.abs(i.transform[3]) || 8, w: i.width || 0,
  }));
  // agrupar en líneas
  const lines = [];
  for (const it of its.sort((a, b) => b.y - a.y || a.x - b.x)) {
    let ln = lines.find((l) => Math.abs(l.y - it.y) < 2.5);
    if (!ln) { ln = { y: it.y, h: it.h, items: [] }; lines.push(ln); }
    ln.items.push(it); ln.h = Math.max(ln.h, it.h);
  }
  lines.sort((a, b) => b.y - a.y);
  lines.forEach((l) => { l.items.sort((a, b) => a.x - b.x); l.text = l.items.map((i) => i.s).join(" ").replace(/\s+/g, " ").trim(); l.n = norm(l.text); });

  const find = (key) => lines.find((l) => l.n.includes(norm(key)));
  const title = find("RESUMEN DE PRESUPUESTO") || lines[0];
  const footer = [...lines].reverse().find((l) => /PAGINA\d*$/.test(l.n) || l.n.includes("PAGINA"));
  const idx = lines.indexOf(title);
  const obraLine = lines[idx + 1];
  const obra = obraLine && !obraLine.n.startsWith("CAPITULO") ? obraLine.text : "";

  const minX = Math.min(...its.map((i) => i.x));
  const maxX = Math.max(...its.map((i) => i.x + i.w));
  const below = (l, pad = 7) => (l ? l.y - pad : null);
  const stops = {
    pem: below(find("EJECUCION MATERIAL")),
    total: below(find("TOTAL PRESUPUESTO GENERAL")),
    asciende: below(find("Asciende el presupuesto")),
    firmas: find("El promotor") ? Math.max(find("El promotor").y - 45, footer ? footer.y + footer.h + 8 : 30)
      : footer ? footer.y + footer.h + 8 : 40,
  };
  const lastNum = (l) => { if (!l) return ""; const m = l.text.match(/(-?[\d.]+,\d{2})\s*$/); return m ? m[1] : ""; };
  const totals = {
    pem: lastNum(find("EJECUCION MATERIAL")),
    total: lastNum(find("TOTAL PRESUPUESTO GENERAL")),
    letra: (find("Asciende el presupuesto")?.text || "").replace(/^.*cantidad de\s*/i, "").replace(/\s+/g, " ").trim(),
  };
  // Líneas que se eliminan del resumen (con su raya superior)
  const skip = [];
  const contrata = find("EJECUCION POR CONTRATA");
  if (contrata) skip.push({ top: contrata.y + contrata.h + 5, bottom: contrata.y - 3.5 });
  return {
    obra,
    totals,
    skip,
    top: title.y + title.h + 4,
    left: Math.max(0, minX - 6),
    right: Math.min(pageW, maxX + 6),
    stops,
    footerY: footer ? footer.y : null,
  };
}

// ---------- Utilidades de dibujo ----------
function makeSafe(font) {
  const set = new Set(font.getCharacterSet());
  const map = { "\t": " ", "–": "-", "—": "-", "‘": "'", "’": "'", "“": '"', "”": '"', " ": " " };
  return (s) => Array.from(String(s ?? "").replace(/\r/g, "")).map((ch) => (ch === "\n" || set.has(ch.codePointAt(0)) ? ch : map[ch] ?? "?")).join("");
}

function wrap(text, font, size, maxW) {
  const out = [];
  for (const para of String(text || "").split(/\r?\n/)) {
    if (!para.trim()) { out.push(""); continue; }
    let line = "";
    for (const word of para.split(/\s+/)) {
      const t = line ? line + " " + word : word;
      if (font.widthOfTextAtSize(t, size) <= maxW) line = t;
      else {
        if (line) out.push(line);
        // palabra demasiado larga: cortar
        let w = word;
        while (font.widthOfTextAtSize(w, size) > maxW && w.length > 1) {
          let k = w.length;
          while (k > 1 && font.widthOfTextAtSize(w.slice(0, k), size) > maxW) k--;
          out.push(w.slice(0, k)); w = w.slice(k);
        }
        line = w;
      }
    }
    out.push(line);
  }
  return out;
}

function fitText(text, font, size, maxW, min = 6) {
  let s = size;
  while (s > min && font.widthOfTextAtSize(text, s) > maxW) s -= 0.25;
  return s;
}

// ---------- Construcción del PDF ----------
// opts: { prestoBytes, resumenBytes, logoBytes, data, crop:{top,bottom,left,right}, coverOnly }
async function buildPdf(PDFLib, opts) {
  const { PDFDocument, StandardFonts, rgb } = PDFLib;
  const d = opts.data || {};
  const out = await PDFDocument.create();
  const reg = await out.embedFont(StandardFonts.Helvetica);
  const bold = await out.embedFont(StandardFonts.HelveticaBold);
  const sReg = makeSafe(reg), sBold = makeSafe(bold);

  const NAVY = rgb(0, 0, 121 / 255);
  const LAV = rgb(210 / 255, 210 / 255, 1);
  const LAV2 = rgb(239 / 255, 239 / 255, 1);
  const GREY = rgb(239 / 255, 239 / 255, 239 / 255);
  const GREYB = rgb(0.78, 0.78, 0.78);
  const TXT = rgb(0.15, 0.15, 0.17);
  const TXT2 = rgb(0.26, 0.26, 0.27);

  const p = out.addPage([A4W, A4H]);
  const Y = (t) => A4H - t; // coordenadas desde arriba
  const text = (s, x, t, { f = reg, size = 8, color = TXT, maxW } = {}) => {
    const safe = (f === bold ? sBold : sReg)(s);
    const sz = maxW ? fitText(safe, f, size, maxW) : size;
    p.drawText(safe, { x, y: Y(t), size: sz, font: f, color });
  };
  const box = (x, t, w, h, o = {}) => p.drawRectangle({ x, y: Y(t + h), width: w, height: h, ...o });
  const hline = (x1, x2, t, th, color = NAVY) => p.drawLine({ start: { x: x1, y: Y(t) }, end: { x: x2, y: Y(t) }, thickness: th, color });

  const R = A4W - M; // borde derecho

  // --- Caja cliente ---
  // --- Caja con los datos de la empresa (fija) ---
  box(M, 14, 250, 114, { color: GREY, borderColor: GREYB, borderWidth: 0.6 });
  const emp = [
    ["Gregal Ingeniería de Instalaciones SL", bold],
    ["B26750430", reg],
    ["Paseo Del Ferrocarril, 50", reg],
    ["07500", reg],
    ["Manacor", reg],
  ];
  let ct = 39;
  for (const [s, f] of emp) { text(s, M + 5, ct, { f, size: 9.5, maxW: 238 }); ct += 17.8; }

  // --- Logo ---
  if (opts.logoBytes) {
    const img = await out.embedJpg(opts.logoBytes);
    const lw = 270, lh = (lw * img.height) / img.width;
    p.drawImage(img, { x: R - lw - 4, y: Y(44 + lh), width: lw, height: lh });
  }

  // --- Título ---
  const titulo = sBold(d.titulo || "");
  const tl = wrap(titulo, bold, 11.5, 292);
  if (tl.length <= 2) tl.forEach((l, i) => text(l, M + 3, 173 + i * 13 - (tl.length - 1) * 6, { f: bold, size: 11.5, color: TXT2 }));
  else wrap(titulo, bold, 9, 292).slice(0, 3).forEach((l, i) => text(l, M + 3, 163 + i * 11, { f: bold, size: 9, color: TXT2 }));

  // --- Tabla documento ---
  const tx = 318, tw = R - tx;
  box(tx, 162, tw, 16, { color: LAV, borderColor: NAVY, borderWidth: 0.75 });
  const cols = [tx + 8, tx + 85, tx + 156, tx + 210];
  ["DOCUMENTO", "NÚMERO", "PÁGINA", "FECHA"].forEach((h, i) => text(h, cols[i], 174, { f: bold, size: 7, color: TXT }));
  text(d.documento || "Presupuesto", cols[0], 190, { size: 8, maxW: 74 });
  text(d.numero || "", cols[1], 190, { size: 8, maxW: 68 });
  text(d.pagina || "1", cols[2], 190, { size: 8, maxW: 50 });
  text(d.fecha || "", cols[3], 190, { size: 8, maxW: R - cols[3] - 2 });
  hline(tx, R, 197, 1.5);

  // --- Barra NIF / agente / forma de pago ---
  box(M, 207, R - M, 15, { color: LAV, borderColor: NAVY, borderWidth: 0.75 });
  box(M, 222, R - M, 14, { color: LAV2 });
  const bc = [M + 8, M + 125, M + 372];
  ["N.I.F.", "AGENTE", "FORMA DE PAGO"].forEach((h, i) => text(h, bc[i], 218, { f: bold, size: 7 }));
  text(d.nifCliente || "", bc[0], 232, { size: 8, maxW: 110 });
  text(d.agente || "", bc[1], 232, { size: 8, maxW: 240 });
  text(d.formaPago || "", bc[2], 232, { size: 8, maxW: R - bc[2] - 4 });
  hline(M, R, 243, 2);

  // --- Notas (abajo) ---
  const NOTE_SIZE = 8.5, NOTE_LH = 11;
  const footerT = 826;
  let noteLines = wrap(sReg(d.notas || ""), reg, NOTE_SIZE, R - M - 16);
  while (noteLines.length && !noteLines[noteLines.length - 1].trim()) noteLines.pop();
  const maxNoteLines = 22;
  if (noteLines.length > maxNoteLines) noteLines = noteLines.slice(0, maxNoteLines);
  const notesBodyH = Math.max(46, noteLines.length * NOTE_LH + 12);
  const notesTop = footerT - 14 - notesBodyH - 15;
  box(M, notesTop, R - M, 15, { color: LAV, borderColor: NAVY, borderWidth: 0.75 });
  text("NOTAS", M + 8, notesTop + 11, { f: bold, size: 7.5 });
  box(M, notesTop + 15, R - M, notesBodyH, { borderColor: LAV, borderWidth: 0.9 });
  noteLines.forEach((l, i) => text(l, M + 8, notesTop + 15 + 13 + i * NOTE_LH, { size: NOTE_SIZE }));

  // --- Pie con datos de la empresa ---
  const pie = d.pie ?? "";
  if (pie) {
    const s = sReg(pie), sz = fitText(s, reg, 7, R - M);
    p.drawText(s, { x: (A4W - reg.widthOfTextAtSize(s, sz)) / 2, y: Y(footerT + 4), size: sz, font: reg, color: rgb(0.45, 0.45, 0.48) });
  }

  // --- Resumen de presupuesto incrustado ---
  if (opts.resumenBytes) {
    const rdoc = await PDFDocument.load(opts.resumenBytes, { ignoreEncryption: true });
    const rp = rdoc.getPage(0);
    const { width: rw, height: rh } = rp.getSize();
    const c = opts.crop || { top: rh - 20, bottom: 40, left: 15, right: rw - 15 };
    // tramos visibles (de arriba abajo), quitando las zonas "skip"
    let segs = [[c.top, c.bottom]];
    for (const s of (c.skip || []).slice().sort((a, b) => b.top - a.top)) {
      const next = [];
      for (const [t, b] of segs) {
        if (s.bottom >= t || s.top <= b) { next.push([t, b]); continue; }
        if (s.top < t) next.push([t, s.top]);
        if (s.bottom > b) next.push([s.bottom, b]);
      }
      segs = next;
    }
    segs = segs.filter(([t, b]) => t - b > 0.5);
    const cw = c.right - c.left, chh = segs.reduce((a, [t, b]) => a + (t - b), 0);
    const areaTop = 252, areaBottom = notesTop - 10;
    const availW = R - M - 10, availH = areaBottom - areaTop;
    const sc = Math.min(availW / cw, availH / chh, 1.05);
    const dw = cw * sc;
    let cur = areaTop;
    for (const [t, b] of segs) {
      const emb = await out.embedPage(rp, { left: c.left, bottom: b, right: c.right, top: t });
      const h = (t - b) * sc;
      p.drawPage(emb, { x: (A4W - dw) / 2, y: Y(cur + h), xScale: sc, yScale: sc });
      cur += h;
    }
  }

  // --- Presupuesto Presto completo ---
  if (opts.prestoBytes && !opts.coverOnly) {
    const src = await PDFDocument.load(opts.prestoBytes, { ignoreEncryption: true });
    const pages = await out.copyPages(src, src.getPageIndices());
    pages.forEach((pg) => out.addPage(pg));
  }

  out.setTitle(sReg(d.titulo || "Presupuesto"));
  out.setAuthor("Gregal Ingeniería de Instalaciones SL");
  out.setProducer("Gregal - Montaje de presupuestos");
  return await out.save();
}

const PDFLib = window.PDFLib;
const $ = (s) => document.querySelector(s);

const estado = { presto: null, prestoPaginas: 0, resumen: null, analisis: null };

// ---------- guardado en este dispositivo (agente y forma de pago) ----------
const guardado = {
  get(k, d) { try { const v = localStorage.getItem("gregal.presu." + k); return v == null ? d : JSON.parse(v); } catch { return d; } },
  set(k, v) { try { localStorage.setItem("gregal.presu." + k, JSON.stringify(v)); } catch {} },
};

// fecha por defecto: hoy (en hora local)
const hoy = new Date();
$("#fecha").value = `${hoy.getFullYear()}-${String(hoy.getMonth() + 1).padStart(2, "0")}-${String(hoy.getDate()).padStart(2, "0")}`;
const fechaES = (v) => { if (!v) return ""; const [a, m, d] = v.split("-"); return `${d}/${m}/${a}`; };

document.querySelectorAll("[data-recordar]").forEach((el) => {
  const v = guardado.get(el.dataset.k, null);
  if (v != null) el.value = v;
  el.addEventListener("change", () => guardado.set(el.dataset.k, el.value));
});

function leerDatos() {
  const d = {};
  document.querySelectorAll("[data-k]").forEach((el) => (d[el.dataset.k] = el.value.trim()));
  d.notas = $("#notas").value; // conservar los saltos de línea
  d.fecha = fechaES($("#fecha").value);
  return d;
}

// ---------- notas automáticas ----------
let notasEditadas = false;
function generarNotas() {
  const a = estado.analisis || {};
  const t = a.totals || {};
  const d = leerDatos();
  const l = [];
  if (a.obra) l.push(`Obra: ${a.obra}.`);
  if (t.total && t.total !== "0,00") l.push(`Importe total del presupuesto: ${t.total} €${t.letra ? " (" + t.letra.toLowerCase() + ")" : ""}, impuestos incluidos.`);
  else if (t.pem && t.pem !== "0,00") l.push(`Presupuesto de ejecución material: ${t.pem} €.`);
  if (d.formaPago) l.push(`Forma de pago: ${d.formaPago}.`);
  l.push(`Presupuesto válido durante 30 días desde su fecha de emisión${d.fecha ? " (" + d.fecha + ")" : ""}.`);
  l.push("Los trabajos no incluidos en las mediciones del presente presupuesto se valorarán aparte.");
  return l.join("\n");
}
function notasAuto(forzar = false) {
  if (notasEditadas && !forzar) return;
  $("#notas").value = generarNotas();
  notasEditadas = false;
}
$("#notas").addEventListener("input", () => (notasEditadas = true));
$("#regenerar").addEventListener("click", () => { notasAuto(true); programarVista(); });
["#fecha", "#formaPago"].forEach((q) => $(q).addEventListener("input", () => notasAuto()));

function avisar(texto, clase = "") { const m = $("#mensaje"); m.textContent = texto; m.className = "presu__mensaje" + (clase ? " presu__mensaje--" + clase : ""); }

// ---------- carga de los PDF (pulsar o arrastrar) ----------
function prepararZona(zonaId, inputId, alCargar) {
  const zona = $(zonaId), input = $(inputId);
  input.addEventListener("change", () => input.files[0] && alCargar(input.files[0], zona));
  ["dragenter", "dragover"].forEach((ev) => zona.addEventListener(ev, (e) => { e.preventDefault(); zona.classList.add("presu__zona--encima"); }));
  ["dragleave", "drop"].forEach((ev) => zona.addEventListener(ev, () => zona.classList.remove("presu__zona--encima")));
  zona.addEventListener("drop", (e) => { e.preventDefault(); const f = e.dataTransfer.files[0]; if (f) alCargar(f, zona); });
}
const leerArchivo = (f) => f.arrayBuffer().then((b) => new Uint8Array(b));

prepararZona("#zonaPresto", "#archivoPresto", async (f, zona) => {
  try {
    const bytes = await leerArchivo(f);
    const doc = await PDFLib.PDFDocument.load(bytes, { ignoreEncryption: true });
    estado.presto = bytes; estado.prestoPaginas = doc.getPageCount();
    zona.classList.add("presu__zona--lista");
    zona.querySelector("small").textContent = `${f.name} · ${estado.prestoPaginas} págs.`;
    avisar(""); actualizarBoton(); actualizarMeta();
  } catch (e) { avisar("No se ha podido leer el presupuesto: " + e.message, "error"); }
});

prepararZona("#zonaResumen", "#archivoResumen", async (f, zona) => {
  try {
    const bytes = await leerArchivo(f);
    const doc = await pdfjsLib.getDocument({ data: bytes.slice() }).promise;
    const pagina = await doc.getPage(1);
    const vp = pagina.getViewport({ scale: 1 });
    const tc = await pagina.getTextContent();
    estado.analisis = analyzeResumen(tc.items, vp.width, vp.height);
    estado.resumen = bytes;
    zona.classList.add("presu__zona--lista");
    zona.querySelector("small").textContent = f.name;
    const t = $("#titulo");
    if (!t.value && estado.analisis.obra) t.value = "Presupuesto instalaciones - " + estado.analisis.obra;
    // las opciones que no están en este resumen no se pueden elegir
    for (const o of $("#corte").options) o.disabled = estado.analisis.stops[o.value] == null;
    $("#corte").value = !$("#corte").querySelector('[value="total"]').disabled ? "total" : "firmas";
    notasAuto();
    avisar(""); actualizarBoton(); programarVista();
  } catch (e) { avisar("No se ha podido leer el resumen: " + e.message, "error"); }
});

function recorte() {
  const a = estado.analisis; if (!a) return null;
  const bottom = a.stops[$("#corte").value] ?? a.stops.firmas;
  return { top: a.top, bottom, left: a.left, right: a.right, skip: a.skip || [] };
}
function actualizarBoton() { $("#descargar").disabled = !(estado.presto && estado.resumen); }
function actualizarMeta() {
  $("#meta").textContent = estado.presto ? `PDF final: portada + ${estado.prestoPaginas} páginas de Presto = ${estado.prestoPaginas + 1} páginas` : "";
}

// ---------- vista previa de la portada ----------
let temporizador = null, ocupado = false, otraVez = false;
function programarVista() { clearTimeout(temporizador); temporizador = setTimeout(pintarVista, 250); }
async function pintarVista() {
  if (!estado.resumen) return;
  if (ocupado) { otraVez = true; return; }
  ocupado = true;
  try {
    const bytes = await buildPdf(PDFLib, { resumenBytes: estado.resumen, logoBytes, data: leerDatos(), crop: recorte(), coverOnly: true });
    const tarea = pdfjsLib.getDocument({ data: bytes });
    const doc = await tarea.promise;
    const pagina = await doc.getPage(1);
    const vp = pagina.getViewport({ scale: 2 });
    let lienzo = $("#marco canvas");
    if (!lienzo) { $("#marco").innerHTML = ""; lienzo = document.createElement("canvas"); $("#marco").appendChild(lienzo); }
    const aparte = document.createElement("canvas");
    aparte.width = vp.width; aparte.height = vp.height;
    await pagina.render({ canvasContext: aparte.getContext("2d"), viewport: vp }).promise;
    lienzo.width = aparte.width; lienzo.height = aparte.height;
    lienzo.getContext("2d").drawImage(aparte, 0, 0);
    tarea.destroy();
  } catch (e) { avisar("Error en la vista previa: " + e.message, "error"); }
  ocupado = false;
  if (otraVez) { otraVez = false; pintarVista(); }
}
document.querySelectorAll("#presu input, #presu textarea, #presu select").forEach((el) => el.addEventListener("input", programarVista));
$("#corte").addEventListener("change", programarVista);

// ---------- descarga ----------
const nombreSeguro = (s) => s.replace(/[\\/:*?"<>|]+/g, "-").replace(/\s+/g, " ").trim();

$("#descargar").addEventListener("click", async () => {
  const boton = $("#descargar"); boton.disabled = true; avisar("Generando el PDF…");
  try {
    const d = leerDatos();
    const bytes = await buildPdf(PDFLib, { prestoBytes: estado.presto, resumenBytes: estado.resumen, logoBytes, data: d, crop: recorte() });
    const base = nombreSeguro([d.numero, d.titulo || "Presupuesto"].filter(Boolean).join(" - ")) || "Presupuesto";
    const nombre = base.slice(0, 180) + ".pdf";
    const enlace = document.createElement("a");
    enlace.href = URL.createObjectURL(new Blob([bytes], { type: "application/pdf" }));
    enlace.download = nombre; document.body.appendChild(enlace); enlace.click();
    setTimeout(() => { URL.revokeObjectURL(enlace.href); enlace.remove(); }, 2000);
    avisar(`Listo: ${nombre}`, "ok");
    guardado.set("agente", d.agente); guardado.set("formaPago", d.formaPago);
  } catch (e) { avisar("Error al generar el PDF: " + e.message, "error"); }
  actualizarBoton();
});
