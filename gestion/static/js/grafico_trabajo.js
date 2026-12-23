// Gráficos de la pestaña «Economía» de un trabajo (Chart.js).
// Los datos los calcula Django (economia.py) y los escribe en la página con json_script.
//
// Página «Año» (la primera): cifras del año, ingresos y gastos acumulados, evolución mensual,
//   margen de cada mes y el resumen mensual en tabla. Las flechas cambian de año.
// Página «Presupuesto»: reparto del presupuesto y estructura de gastos (quesos).
// Página «Material»: el material repartido en principal, accesorios y soportes (queso).
(function () {
    var caja = document.querySelector("[data-graficos-trabajo]");
    if (!caja) { return; }

    var euros = new Intl.NumberFormat("es-ES", { style: "currency", currency: "EUR", maximumFractionDigits: 0, useGrouping: "always" });
    var MESES = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"];
    var MESES_LARGOS = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"];
    // Ventana al pasar el ratón: blanca y legible
    var VENTANA = { backgroundColor: "#ffffff", titleColor: "#1F2A17", bodyColor: "#3B4A32", footerColor: "#1F2A17",
                    borderColor: "#D5DECB", borderWidth: 1, padding: 12, boxPadding: 4, usePointStyle: true };
    var LEYENDA = { position: "bottom", labels: { usePointStyle: true, pointStyle: "rectRounded", padding: 14 } };
    var EJE_X = { grid: { display: false }, ticks: { maxRotation: 0, autoSkip: true, autoSkipPadding: 6 } };
    var EJE_EUROS = { beginAtZero: true, grid: { color: "#EEF2EA" }, border: { display: false },
                      ticks: { maxTicksLimit: 6, callback: function (v) { return euros.format(v); } } };

    function sumar(lista) { return lista.reduce(function (a, b) { return a + b; }, 0); }
    function acumular(lista) { var total = 0; return lista.map(function (v) { total += v; return Math.round(total * 100) / 100; }); }
    function redondear(v) { return Math.round(v * 100) / 100; }

    // ---------- Cambiar de página (Año / Presupuesto / Material) ----------
    var botones = caja.querySelectorAll("[data-pagina-grafico]");
    var dibujadas = {};
    function mostrar(pagina) {
        botones.forEach(function (boton) {
            var activo = boton.dataset.paginaGrafico === pagina;
            boton.classList.toggle("segmento--activo", activo);
            boton.setAttribute("aria-selected", activo ? "true" : "false");
        });
        caja.querySelectorAll("[data-pagina]").forEach(function (bloque) { bloque.hidden = bloque.dataset.pagina !== pagina; });
        // Los quesos se dibujan la primera vez que se ve su página (escondidos saldrían a tamaño 0)
        if (typeof Chart !== "undefined" && !dibujadas[pagina]) {
            dibujadas[pagina] = true;
            if (pagina === "presupuesto") { dibujarQueso("grafico-presupuesto", "datos-grafico-presupuesto", ["#C2410C", "#E8A33D", "#7C3AED", "#2E5E1E"]);
                                            dibujarQueso("grafico-estructura", "datos-grafico-estructura", ["#C2410C", "#E8A33D", "#7C3AED"]); }
            if (pagina === "material") { dibujarQueso("grafico-material", "datos-grafico-material", ["#2E5E1E", "#E8A33D", "#6B7280", "#A3A3A3"]); }
        }
    }
    botones.forEach(function (boton) { boton.addEventListener("click", function () { mostrar(boton.dataset.paginaGrafico); }); });

    if (typeof Chart === "undefined") { return; }

    // ---------- Quesos (presupuesto, estructura de gastos y material) ----------
    function dibujarQueso(lienzo, fuente, colores) {
        var elemento = document.getElementById(fuente);
        if (!elemento) { return; }
        var datos = JSON.parse(elemento.textContent);
        new Chart(document.getElementById(lienzo), {
            type: "pie",
            data: { labels: datos.nombres, datasets: [{ data: datos.importes, backgroundColor: colores, borderColor: "#fff", borderWidth: 2 }] },
            options: {
                responsive: true, maintainAspectRatio: false,
                plugins: {
                    legend: { display: false },
                    tooltip: Object.assign({}, VENTANA, { callbacks: { label: function (c) {
                        return " " + c.label + ": " + euros.format(c.parsed) + " (" + datos.porcentajes[c.dataIndex].toLocaleString("es-ES") + " %)";
                    } } })
                }
            }
        });
    }

    // ---------- Página «Año» ----------
    var fuente = document.getElementById("datos-grafico-trabajo");
    var cajaAnio = caja.querySelector("[data-anio-economico]");
    if (!fuente || !cajaAnio) { return; }
    var todo = JSON.parse(fuente.textContent);
    var nombreIngresos = todo.con_certificaciones ? todo.nombre_cobrado : "Ingresos";
    var anios = Object.keys(todo.anios).sort();
    var indice = anios.length - 1;          // se empieza por el último año con movimiento
    var graficos = {};

    function texto(selector, valor) { cajaAnio.querySelector(selector).textContent = valor; }

    // Crea el gráfico la primera vez y después solo cambia sus datos
    function pintar(nombre, lienzo, datos, opciones) {
        if (graficos[nombre]) { graficos[nombre].data = datos; graficos[nombre].update(); return; }
        graficos[nombre] = new Chart(document.getElementById(lienzo), { data: datos, options: opciones });
    }

    function pintarAnio() {
        var anio = anios[indice], d = todo.anios[anio];
        var gastos = d.material.map(function (_, i) { return redondear(d.material[i] + d.personal[i] + d.subcontratas[i]); });
        var beneficio = d.ingresos.map(function (v, i) { return redondear(v - gastos[i]); });
        var margen = d.ingresos.map(function (v, i) { return v ? Math.round(beneficio[i] * 1000 / v) / 10 : null; });
        var ingresosAnio = sumar(d.ingresos), gastosAnio = sumar(gastos), beneficioAnio = ingresosAnio - gastosAnio;
        var margenAnio = ingresosAnio ? Math.round(beneficioAnio * 1000 / ingresosAnio) / 10 : null;
        // Meses con movimiento: las líneas y la tabla van del primero al último
        var conMovimiento = gastos.map(function (g, i) { return g !== 0 || d.ingresos[i] !== 0; });
        var primero = conMovimiento.indexOf(true), ultimo = conMovimiento.lastIndexOf(true);
        function recortar(lista) { return lista.map(function (v, i) { return i < primero || i > ultimo ? null : v; }); }

        // Cabecera y cifras del año
        texto("[data-mes-nombre]", "Año " + anio);
        cajaAnio.querySelector("[data-mes-anterior]").disabled = indice === 0;
        cajaAnio.querySelector("[data-mes-siguiente]").disabled = indice === anios.length - 1;
        texto('[data-cifra-nombre="ingresos"]', nombreIngresos);
        texto('[data-cifra="ingresos"]', euros.format(ingresosAnio));
        texto('[data-cifra="gastos"]', euros.format(gastosAnio));
        texto('[data-cifra="desglose"]', "Mat. " + euros.format(sumar(d.material)) + " · trab. " + euros.format(sumar(d.personal)) +
              " · subc. " + euros.format(sumar(d.subcontratas)));
        texto('[data-cifra="beneficio"]', euros.format(beneficioAnio));
        texto('[data-cifra="margen"]', margenAnio === null ? "Sin ingresos este año" : "Margen " + margenAnio.toLocaleString("es-ES") + " %");
        var cajaBeneficio = cajaAnio.querySelector("[data-cifra-beneficio]");
        cajaBeneficio.classList.toggle("mes-economico__cifra--ganancia", beneficioAnio >= 0);
        cajaBeneficio.classList.toggle("mes-economico__cifra--perdida", beneficioAnio < 0);

        var titulo = function (e) { return e.length ? MESES_LARGOS[e[0].dataIndex] + " de " + anio : ""; };

        // 1. Ingresos y gastos acumulados (líneas) y lo gastado cada mes (barras apiladas)
        pintar("acumulado", "grafico-trabajo-anio", {
            labels: MESES,
            datasets: [
                { type: "line", label: nombreIngresos + " (acumulado)", data: recortar(acumular(d.ingresos)), borderColor: "#2E5E1E", backgroundColor: "#2E5E1E", borderWidth: 2.5, pointRadius: 3, order: 1 },
                { type: "line", label: "Gastos (acumulado)", data: recortar(acumular(gastos)), borderColor: "#B42318", backgroundColor: "#B42318", borderWidth: 2.5, pointRadius: 3, order: 1 },
                { type: "bar", label: "Materiales", data: d.material, backgroundColor: "#E9A27C", stack: "mes", order: 2, maxBarThickness: 30, borderRadius: 2 },
                { type: "bar", label: "Trabajadores", data: d.personal, backgroundColor: "#F2C77B", stack: "mes", order: 2, maxBarThickness: 30, borderRadius: 2 },
                { type: "bar", label: "Subcontratas", data: d.subcontratas, backgroundColor: "#B9A3EE", stack: "mes", order: 2, maxBarThickness: 30, borderRadius: 2 }
            ]
        }, {
            responsive: true, maintainAspectRatio: false, interaction: { mode: "index", intersect: false },
            plugins: { legend: LEYENDA, tooltip: Object.assign({}, VENTANA, {
                filter: function (e) { return e.parsed.y !== null && e.parsed.y !== 0; },
                callbacks: { title: titulo, label: function (c) { return " " + c.dataset.label + ": " + euros.format(c.parsed.y); } }
            }) },
            scales: { x: Object.assign({ stacked: true }, EJE_X), y: EJE_EUROS }
        });

        // 2. Evolución económica mensual: ingresos frente a gastos y la línea de beneficio
        pintar("evolucion", "grafico-anio-evolucion", {
            labels: MESES,
            datasets: [
                { type: "line", label: "Beneficio del mes", data: recortar(beneficio), borderColor: "#1D4ED8", backgroundColor: "#1D4ED8", borderWidth: 2.5, pointRadius: 3, order: 1 },
                { type: "bar", label: nombreIngresos, data: d.ingresos, backgroundColor: "#2E5E1E", maxBarThickness: 22, borderRadius: 3, order: 2 },
                { type: "bar", label: "Gastos", data: gastos, backgroundColor: "#E8833A", maxBarThickness: 22, borderRadius: 3, order: 2 }
            ]
        }, {
            responsive: true, maintainAspectRatio: false, interaction: { mode: "index", intersect: false },
            plugins: { legend: LEYENDA, tooltip: Object.assign({}, VENTANA, {
                filter: function (e) { return e.parsed.y !== null && e.parsed.y !== 0; },
                callbacks: { title: titulo, label: function (c) { return " " + c.dataset.label + ": " + euros.format(c.parsed.y); } }
            }) },
            scales: { x: EJE_X, y: Object.assign({}, EJE_EUROS, { beginAtZero: false }) }
        });

        // 3. Margen de cada mes (rojo si es negativo) y la línea del margen medio del año
        texto("[data-margen-medio]", margenAnio === null ? "—" : margenAnio.toLocaleString("es-ES") + " %");
        pintar("margen", "grafico-anio-margen", {
            labels: MESES,
            datasets: [
                { type: "bar", label: "Margen del mes", data: margen, maxBarThickness: 26, borderRadius: 3,
                  backgroundColor: margen.map(function (v) { return v !== null && v < 0 ? "#B42318" : "#2E5E1E"; }) },
                { type: "line", label: "Margen medio", data: MESES.map(function () { return margenAnio; }), borderColor: "#1D4ED8", borderDash: [6, 4], borderWidth: 1.5, pointRadius: 0 }
            ]
        }, {
            responsive: true, maintainAspectRatio: false, interaction: { mode: "index", intersect: false },
            plugins: { legend: LEYENDA, tooltip: Object.assign({}, VENTANA, {
                filter: function (e) { return e.parsed.y !== null; },
                callbacks: { title: titulo, label: function (c) { return " " + c.dataset.label + ": " + c.parsed.y.toLocaleString("es-ES") + " %"; } }
            }) },
            scales: { x: EJE_X, y: { grid: { color: "#EEF2EA" }, border: { display: false }, ticks: { maxTicksLimit: 6, callback: function (v) { return v + " %"; } } } }
        });

        // 4. Resumen mensual en tabla: una fila por mes con movimiento y el total del año
        texto("[data-cabecera-ingresos]", nombreIngresos);
        function celda(valor, negativo) { return '<td class="num' + (negativo ? " importe--negativo" : "") + '">' + valor + "</td>"; }
        function horas(v) { return v ? v.toLocaleString("es-ES", { maximumFractionDigits: 1 }) + " h" : "—"; }
        function porciento(v) { return v === null ? "—" : v.toLocaleString("es-ES") + " %"; }
        var filas = "";
        for (var i = Math.max(primero, 0); i <= ultimo; i++) {
            filas += "<tr><td>" + MESES_LARGOS[i] + "</td>" + celda(euros.format(d.ingresos[i])) + celda(euros.format(d.material[i])) +
                     celda(euros.format(d.personal[i])) + celda(euros.format(d.subcontratas[i])) + celda(euros.format(gastos[i])) +
                     celda(horas(d.horas[i])) + celda(euros.format(beneficio[i]), beneficio[i] < 0) + celda(porciento(margen[i]), margen[i] < 0) + "</tr>";
        }
        cajaAnio.querySelector("[data-resumen-mensual]").innerHTML = filas;
        cajaAnio.querySelector("[data-resumen-total]").innerHTML = '<tr><th scope="row">Total</th>' + celda(euros.format(ingresosAnio)) +
            celda(euros.format(sumar(d.material))) + celda(euros.format(sumar(d.personal))) + celda(euros.format(sumar(d.subcontratas))) +
            celda(euros.format(gastosAnio)) + celda(horas(sumar(d.horas))) + celda(euros.format(beneficioAnio), beneficioAnio < 0) + celda(porciento(margenAnio)) + "</tr>";
    }

    cajaAnio.querySelector("[data-mes-anterior]").addEventListener("click", function () { if (indice > 0) { indice--; pintarAnio(); } });
    cajaAnio.querySelector("[data-mes-siguiente]").addEventListener("click", function () { if (indice < anios.length - 1) { indice++; pintarAnio(); } });
    pintarAnio();
})();
