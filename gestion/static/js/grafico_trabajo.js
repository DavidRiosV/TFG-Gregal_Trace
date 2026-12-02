// Gráficos de la pestaña «Economía» de un trabajo (Chart.js).
// Página 1: un mes cada vez, día a día (ingresos y gastos acumulados, y lo gastado cada día).
// Página «Año»: lo mismo con el año entero, de enero a diciembre (se suman los días de cada mes).
// Página 2: el presupuesto repartido en gastos y beneficio (queso).
// Página 3: el material repartido en principal, accesorios y soportes, con su porcentaje.
// Los datos los escribe Django con json_script.
(function () {
    var caja = document.querySelector("[data-graficos-trabajo]");
    if (!caja) { return; }
    var euros = new Intl.NumberFormat("es-ES", { style: "currency", currency: "EUR", maximumFractionDigits: 0 });
    var botones = caja.querySelectorAll("[data-pagina-grafico]");
    var tartas = {};
    var dibujarAnio = null;   // se prepara más abajo; se dibuja al abrir la página «Año» (ya visible)

    // ---------- Cambiar de página ----------
    function mostrar(pagina) {
        botones.forEach(function (boton) {
            var activo = boton.dataset.paginaGrafico === pagina;
            boton.classList.toggle("segmento--activo", activo);
            boton.setAttribute("aria-selected", activo ? "true" : "false");
        });
        caja.querySelectorAll("[data-pagina]").forEach(function (bloque) {
            bloque.hidden = bloque.dataset.pagina !== pagina;
        });
        // Los quesos se dibujan al abrir su página, cuando ya se ven (si no, saldrían a tamaño 0)
        if (pagina === "anio") { if (dibujarAnio) { dibujarAnio(); } }
        else if (pagina !== "meses" && !tartas[pagina] && typeof Chart !== "undefined") {
            tartas[pagina] = dibujarQueso(pagina);
            // En «Presupuesto» va también la estructura de gastos
            if (pagina === "presupuesto") { tartas.estructura = dibujarQueso("estructura"); }
        }
    }
    botones.forEach(function (boton) {
        boton.addEventListener("click", function () { mostrar(boton.dataset.paginaGrafico); });
    });

    if (typeof Chart === "undefined") { return; }

    // Ventana al pasar el ratón: blanca y legible (la de Chart.js por defecto es gris y transparente)
    var VENTANA = {
        backgroundColor: "#ffffff", titleColor: "#1F2A17", bodyColor: "#3B4A32", footerColor: "#1F2A17",
        borderColor: "#D5DECB", borderWidth: 1, padding: 12, boxPadding: 4, usePointStyle: true,
        titleFont: { weight: "700" }, footerFont: { weight: "700" }
    };
    window.GREGAL_VENTANA_GRAFICO = VENTANA;

    // ---------- Página 1: un mes, día a día ----------
    // Barras: lo gastado cada día (apilado). Líneas: ingresos y gastos acumulados en el mes.
    // Las flechas cambian de mes sin recargar la página (se empieza por el último mes con movimiento).
    var fuente = document.getElementById("datos-grafico-trabajo");
    var caja_mes = caja.querySelector("[data-mes-economico]");
    if (fuente && caja_mes) {
        var todo = JSON.parse(fuente.textContent);
        var indice = todo.meses.length - 1;
        var nombreIngresos = { certificaciones: "Certificado", previsto: "Ingresos previstos", ingresos: "Ingresos" }[todo.tipo_ingreso];
        var grafico = null;

        function sumar(lista) { return lista.reduce(function (a, b) { return a + b; }, 0); }
        function acumular(lista) { var total = 0; return lista.map(function (v) { total += v; return Math.round(total * 100) / 100; }); }
        function texto(selector, valor) { caja_mes.querySelector(selector).textContent = valor; }

        function pintarMes() {
            var mes = todo.meses[indice];
            var gastosDia = mes.dias.map(function (_, i) { return mes.material[i] + mes.personal[i] + mes.subcontratas[i]; });
            var ingresos = sumar(mes.ingresos), gastos = sumar(gastosDia), beneficio = ingresos - gastos;

            // Cabecera y cifras del mes
            texto("[data-mes-nombre]", mes.nombre);
            caja_mes.querySelector("[data-mes-anterior]").disabled = indice === 0;
            caja_mes.querySelector("[data-mes-siguiente]").disabled = indice === todo.meses.length - 1;
            texto('[data-cifra-nombre="ingresos"]', nombreIngresos);
            texto('[data-cifra="ingresos"]', euros.format(ingresos));
            texto('[data-cifra="gastos"]', euros.format(gastos));
            // Desglose solo con lo que tiene importe ese mes
            texto('[data-cifra="desglose"]', [["Mat.", mes.material], ["trab.", mes.personal], ["subc.", mes.subcontratas]]
                .filter(function (p) { return sumar(p[1]) > 0; })
                .map(function (p) { return p[0] + " " + euros.format(sumar(p[1])); }).join(" · "));
            texto('[data-cifra="beneficio"]', euros.format(beneficio));
            texto('[data-cifra="margen"]', ingresos ? "Margen " + (beneficio * 100 / ingresos).toLocaleString("es-ES", { maximumFractionDigits: 1 }) + " %" : "Sin ingresos este mes");
            var cajaBeneficio = caja_mes.querySelector("[data-cifra-beneficio]");
            cajaBeneficio.classList.toggle("mes-economico__cifra--ganancia", beneficio >= 0);
            cajaBeneficio.classList.toggle("mes-economico__cifra--perdida", beneficio < 0);

            var datos = {
                labels: mes.dias,
                datasets: [
                    { type: "line", label: nombreIngresos + " (acumulado)", data: acumular(mes.ingresos), borderColor: "#2E5E1E", backgroundColor: "rgba(46,94,30,0.08)",
                      fill: false, stepped: todo.tipo_ingreso === "certificaciones", borderWidth: 2.5, pointRadius: 0, pointHoverRadius: 4, order: 1 },
                    { type: "line", label: "Gastos (acumulado)", data: acumular(gastosDia), borderColor: "#B42318", backgroundColor: "#B42318",
                      borderWidth: 2.5, pointRadius: 0, pointHoverRadius: 4, order: 1 },
                    { type: "bar", label: "Materiales", data: mes.material, backgroundColor: "#E9A27C", stack: "dia", order: 2, maxBarThickness: 14, borderRadius: 2 },
                    { type: "bar", label: "Trabajadores", data: mes.personal, backgroundColor: "#F2C77B", stack: "dia", order: 2, maxBarThickness: 14, borderRadius: 2 },
                    { type: "bar", label: "Subcontratas", data: mes.subcontratas, backgroundColor: "#B9A3EE", stack: "dia", order: 2, maxBarThickness: 14, borderRadius: 2 }
                ]
            };
            if (grafico) { grafico.data = datos; grafico.update(); return; }
            grafico = new Chart(document.getElementById("grafico-trabajo"), {
                data: datos,
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    interaction: { mode: "index", intersect: false },
                    plugins: {
                        legend: { position: "bottom", labels: { usePointStyle: true, pointStyle: "rectRounded", padding: 14 } },
                        tooltip: Object.assign({}, VENTANA, {
                            filter: function (e) { return e.dataset.type === "line" || e.parsed.y !== 0; },
                            callbacks: {
                                title: function (e) { return e[0].label + " de " + todo.meses[indice].nombre.toLowerCase(); },
                                label: function (c) { return " " + c.dataset.label + ": " + euros.format(c.parsed.y); },
                                footer: function (e) {
                                    var i = e[0].dataIndex, d = grafico.data.datasets;
                                    return "Beneficio hasta este día: " + euros.format(d[0].data[i] - d[1].data[i]);
                                }
                            }
                        })
                    },
                    scales: {
                        x: { stacked: true, grid: { display: false }, ticks: { maxRotation: 0, autoSkipPadding: 8 } },
                        y: { stacked: false, beginAtZero: true, grid: { color: "#EEF2EA" }, border: { display: false },
                             ticks: { maxTicksLimit: 6, callback: function (valor) { return euros.format(valor); } } }
                    }
                }
            });
        }
        caja_mes.querySelector("[data-mes-anterior]").addEventListener("click", function () { if (indice > 0) { indice--; pintarMes(); } });
        caja_mes.querySelector("[data-mes-siguiente]").addEventListener("click", function () { if (indice < todo.meses.length - 1) { indice++; pintarMes(); } });
        if (typeof Chart !== "undefined") { pintarMes(); }

        // ---------- Página «Año»: los 12 meses, con los mismos datos sumados por mes ----------
        var caja_anio = caja.querySelector("[data-anio-economico]");
        var NOMBRES = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"];
        // Años con movimiento y, de cada uno, los totales de cada mes
        var anios = {};
        todo.meses.forEach(function (mes) {
            var partes = mes.clave.split("-"), anio = partes[0], numero = parseInt(partes[1], 10) - 1;
            if (!anios[anio]) {
                anios[anio] = { material: Array(12).fill(0), personal: Array(12).fill(0), subcontratas: Array(12).fill(0), ingresos: Array(12).fill(0), horas: Array(12).fill(0) };
            }
            ["material", "personal", "subcontratas", "ingresos", "horas"].forEach(function (campo) {
                anios[anio][campo][numero] = Math.round(sumar(mes[campo]) * 100) / 100;
            });
        });
        var listaAnios = Object.keys(anios).sort();
        var indiceAnio = listaAnios.length - 1;
        var graficoAnio = null;

        function textoAnio(selector, valor) { caja_anio.querySelector(selector).textContent = valor; }

        function pintarAnio() {
            var anio = listaAnios[indiceAnio], d = anios[anio];
            var gastosMes = d.material.map(function (_, i) { return d.material[i] + d.personal[i] + d.subcontratas[i]; });
            var ingresos = sumar(d.ingresos), gastos = sumar(gastosMes), beneficio = ingresos - gastos;
            textoAnio("[data-mes-nombre]", "Año " + anio);
            caja_anio.querySelector("[data-mes-anterior]").disabled = indiceAnio === 0;
            caja_anio.querySelector("[data-mes-siguiente]").disabled = indiceAnio === listaAnios.length - 1;
            textoAnio('[data-cifra-nombre="ingresos"]', nombreIngresos);
            textoAnio('[data-cifra="ingresos"]', euros.format(ingresos));
            textoAnio('[data-cifra="gastos"]', euros.format(gastos));
            textoAnio('[data-cifra="desglose"]', [["Mat.", d.material], ["trab.", d.personal], ["subc.", d.subcontratas]]
                .filter(function (p) { return sumar(p[1]) > 0; })
                .map(function (p) { return p[0] + " " + euros.format(sumar(p[1])); }).join(" · "));
            textoAnio('[data-cifra="beneficio"]', euros.format(beneficio));
            textoAnio('[data-cifra="margen"]', ingresos ? "Margen " + (beneficio * 100 / ingresos).toLocaleString("es-ES", { maximumFractionDigits: 1 }) + " %" : "Sin ingresos este año");
            var cajaBeneficio = caja_anio.querySelector("[data-cifra-beneficio]");
            cajaBeneficio.classList.toggle("mes-economico__cifra--ganancia", beneficio >= 0);
            cajaBeneficio.classList.toggle("mes-economico__cifra--perdida", beneficio < 0);

            // Las líneas solo en los meses con movimiento del trabajo (sin arrastrarlas desde enero ni hasta diciembre)
            var conMovimiento = d.material.map(function (_, i) { return gastosMes[i] !== 0 || d.ingresos[i] !== 0; });
            var primero = conMovimiento.indexOf(true), ultimo = conMovimiento.lastIndexOf(true);
            function recortar(lista) { return lista.map(function (v, i) { return i < primero || i > ultimo ? null : v; }); }

            var datos = {
                labels: NOMBRES,
                datasets: [
                    { type: "line", label: nombreIngresos + " (acumulado)", data: recortar(acumular(d.ingresos)), borderColor: "#2E5E1E", backgroundColor: "#2E5E1E",
                      stepped: todo.tipo_ingreso === "certificaciones", borderWidth: 2.5, pointRadius: 3, pointHoverRadius: 5, order: 1 },
                    { type: "line", label: "Gastos (acumulado)", data: recortar(acumular(gastosMes)), borderColor: "#B42318", backgroundColor: "#B42318",
                      borderWidth: 2.5, pointRadius: 3, pointHoverRadius: 5, order: 1 },
                    { type: "bar", label: "Materiales", data: d.material, backgroundColor: "#E9A27C", stack: "mes", order: 2, maxBarThickness: 30, borderRadius: 2 },
                    { type: "bar", label: "Trabajadores", data: d.personal, backgroundColor: "#F2C77B", stack: "mes", order: 2, maxBarThickness: 30, borderRadius: 2 },
                    { type: "bar", label: "Subcontratas", data: d.subcontratas, backgroundColor: "#B9A3EE", stack: "mes", order: 2, maxBarThickness: 30, borderRadius: 2 }
                ]
            };
            pintarExtrasAnio(d, gastosMes, primero, ultimo);
            if (graficoAnio) { graficoAnio.data = datos; graficoAnio.update(); return; }
            graficoAnio = new Chart(document.getElementById("grafico-trabajo-anio"), {
                data: datos,
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    interaction: { mode: "index", intersect: false },
                    plugins: {
                        legend: { position: "bottom", labels: { usePointStyle: true, pointStyle: "rectRounded", padding: 14 } },
                        tooltip: Object.assign({}, VENTANA, {
                            filter: function (e) { return (e.dataset.type === "line" && e.parsed.y !== null) || (e.dataset.type !== "line" && e.parsed.y !== 0); },
                            callbacks: {
                                title: function (e) { return e.length ? NOMBRES_LARGOS[e[0].dataIndex] + " de " + listaAnios[indiceAnio] : ""; },
                                label: function (c) { return " " + c.dataset.label + ": " + euros.format(c.parsed.y); },
                                footer: function (e) {
                                    if (!e.length) { return ""; }      // mes sin movimiento: no hay nada que enseñar
                                    var i = e[0].dataIndex, ds = graficoAnio.data.datasets;
                                    if (ds[0].data[i] === null) { return ""; }
                                    return "Beneficio hasta este mes: " + euros.format(ds[0].data[i] - ds[1].data[i]);
                                }
                            }
                        })
                    },
                    scales: {
                        x: { stacked: true, grid: { display: false }, ticks: { maxRotation: 0, autoSkip: true, autoSkipPadding: 6 } },
                        y: { stacked: false, beginAtZero: true, grid: { color: "#EEF2EA" }, border: { display: false },
                             ticks: { maxTicksLimit: 6, callback: function (valor) { return euros.format(valor); } } }
                    }
                }
            });
        }
        // ---------- Evolución mensual, margen de cada mes y resumen en tabla (página «Año») ----------
        var graficoEvolucion = null, graficoMargen = null;
        function pintarExtrasAnio(d, gastosMes, primero, ultimo) {
            var beneficioMes = d.ingresos.map(function (v, i) { return Math.round((v - gastosMes[i]) * 100) / 100; });
            // Margen de cada mes (solo los meses con ingresos) y el medio del año
            var margenMes = d.ingresos.map(function (v, i) { return v ? Math.round(beneficioMes[i] * 1000 / v) / 10 : null; });
            var ingresosAnio = sumar(d.ingresos), medio = ingresosAnio ? Math.round((ingresosAnio - sumar(gastosMes)) * 1000 / ingresosAnio) / 10 : null;
            var visibles = function (lista) { return lista.map(function (v, i) { return i < primero || i > ultimo ? null : v; }); };

            // 1. Evolución económica mensual: ingresos frente a gastos, con la línea de beneficio
            var evolucion = {
                labels: NOMBRES,
                datasets: [
                    { type: "line", label: "Beneficio del mes", data: visibles(beneficioMes), borderColor: "#1D4ED8", backgroundColor: "#1D4ED8", borderWidth: 2.5, pointRadius: 3, order: 1 },
                    { type: "bar", label: nombreIngresos, data: d.ingresos, backgroundColor: "#2E5E1E", maxBarThickness: 22, borderRadius: 3, order: 2 },
                    { type: "bar", label: "Gastos", data: gastosMes, backgroundColor: "#E8833A", maxBarThickness: 22, borderRadius: 3, order: 2 }
                ]
            };
            if (graficoEvolucion) { graficoEvolucion.data = evolucion; graficoEvolucion.update(); }
            else {
                graficoEvolucion = new Chart(document.getElementById("grafico-anio-evolucion"), {
                    data: evolucion,
                    options: {
                        responsive: true, maintainAspectRatio: false, interaction: { mode: "index", intersect: false },
                        plugins: {
                            legend: { position: "bottom", labels: { usePointStyle: true, pointStyle: "rectRounded", padding: 14 } },
                            tooltip: Object.assign({}, VENTANA, {
                                filter: function (e) { return e.parsed.y !== null && e.parsed.y !== 0; },
                                callbacks: {
                                    title: function (e) { return e.length ? NOMBRES_LARGOS[e[0].dataIndex] : ""; },
                                    label: function (c) { return " " + c.dataset.label + ": " + euros.format(c.parsed.y); }
                                }
                            })
                        },
                        scales: {
                            x: { grid: { display: false }, ticks: { maxRotation: 0, autoSkip: true, autoSkipPadding: 6 } },
                            y: { grid: { color: "#EEF2EA" }, border: { display: false }, ticks: { maxTicksLimit: 6, callback: function (v) { return euros.format(v); } } }
                        }
                    }
                });
            }

            // 2. Margen de beneficio de cada mes, con la línea del margen medio
            caja_anio.querySelector("[data-margen-medio]").textContent = medio === null ? "—" : medio.toLocaleString("es-ES") + " %";
            var margen = {
                labels: NOMBRES,
                datasets: [
                    { type: "bar", label: "Margen del mes", data: margenMes,
                      backgroundColor: margenMes.map(function (v) { return v !== null && v < 0 ? "#B42318" : "#2E5E1E"; }), maxBarThickness: 26, borderRadius: 3 },
                    { type: "line", label: "Margen medio", data: NOMBRES.map(function () { return medio; }), borderColor: "#1D4ED8",
                      borderDash: [6, 4], borderWidth: 1.5, pointRadius: 0 }
                ]
            };
            if (graficoMargen) { graficoMargen.data = margen; graficoMargen.update(); }
            else {
                graficoMargen = new Chart(document.getElementById("grafico-anio-margen"), {
                    data: margen,
                    options: {
                        responsive: true, maintainAspectRatio: false, interaction: { mode: "index", intersect: false },
                        plugins: {
                            legend: { position: "bottom", labels: { usePointStyle: true, pointStyle: "rectRounded", padding: 14 } },
                            tooltip: Object.assign({}, VENTANA, {
                                filter: function (e) { return e.parsed.y !== null; },
                                callbacks: {
                                    title: function (e) { return e.length ? NOMBRES_LARGOS[e[0].dataIndex] : ""; },
                                    label: function (c) { return " " + c.dataset.label + ": " + c.parsed.y.toLocaleString("es-ES") + " %"; }
                                }
                            })
                        },
                        scales: {
                            x: { grid: { display: false }, ticks: { maxRotation: 0, autoSkip: true, autoSkipPadding: 6 } },
                            y: { grid: { color: "#EEF2EA" }, border: { display: false }, ticks: { maxTicksLimit: 6, callback: function (v) { return v + " %"; } } }
                        }
                    }
                });
            }

            // 3. Resumen mensual en tabla (solo los meses con movimiento) y el total del año
            var cuerpo = caja_anio.querySelector("[data-resumen-mensual]"), pie = caja_anio.querySelector("[data-resumen-total]");
            caja_anio.querySelector("[data-cabecera-ingresos]").textContent = nombreIngresos;
            // Cada celda lleva su etiqueta (en el móvil la tabla se ve como tarjetas)
            var ETIQUETAS = [nombreIngresos, "Materiales", "Trabajadores", "Subcontratas", "Gastos", "Horas", "Beneficio", "Margen"], columna = 0;
            function celda(valor, clase) {
                var etiqueta = ETIQUETAS[columna % ETIQUETAS.length]; columna++;
                return '<td class="num' + (clase ? " " + clase : "") + '" data-etiqueta="' + etiqueta + '">' + valor + "</td>";
            }
            function horas(v) { return v ? v.toLocaleString("es-ES", { maximumFractionDigits: 1 }) + " h" : "—"; }
            function margenTexto(v) { return v === null ? "—" : v.toLocaleString("es-ES") + " %"; }
            var filas = "";
            for (var i = 0; i < 12; i++) {
                if (i < primero || i > ultimo) { continue; }
                filas += "<tr><td>" + NOMBRES_LARGOS[i] + "</td>" + celda(euros.format(d.ingresos[i])) + celda(euros.format(d.material[i])) +
                    celda(euros.format(d.personal[i])) + celda(euros.format(d.subcontratas[i])) + celda(euros.format(gastosMes[i])) +
                    celda(horas(d.horas[i])) + celda(euros.format(beneficioMes[i]), beneficioMes[i] < 0 ? "importe--negativo" : "") +
                    celda(margenTexto(margenMes[i]), margenMes[i] !== null && margenMes[i] < 0 ? "importe--negativo" : "") + "</tr>";
            }
            cuerpo.innerHTML = filas;
            var beneficioAnio = ingresosAnio - sumar(gastosMes);
            pie.innerHTML = "<tr><th scope=\"row\">Total</th>" + celda(euros.format(ingresosAnio)) + celda(euros.format(sumar(d.material))) +
                celda(euros.format(sumar(d.personal))) + celda(euros.format(sumar(d.subcontratas))) + celda(euros.format(sumar(gastosMes))) +
                celda(horas(sumar(d.horas))) + celda(euros.format(beneficioAnio), beneficioAnio < 0 ? "importe--negativo" : "") + celda(margenTexto(medio)) + "</tr>";
        }

        var NOMBRES_LARGOS = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"];
        if (caja_anio) {
            caja_anio.querySelector("[data-mes-anterior]").addEventListener("click", function () { if (indiceAnio > 0) { indiceAnio--; pintarAnio(); } });
            caja_anio.querySelector("[data-mes-siguiente]").addEventListener("click", function () { if (indiceAnio < listaAnios.length - 1) { indiceAnio++; pintarAnio(); } });
            dibujarAnio = function () { if (typeof Chart !== "undefined" && !graficoAnio) { pintarAnio(); } };
            // «Año» es la página que se ve al abrir la pestaña: se dibuja ya
            if (!caja_anio.closest("[data-pagina]").hidden) { dibujarAnio(); }
        }
    }

    // ---------- Páginas 2 y 3: quesos del presupuesto y del material ----------
    var QUESOS = {
        presupuesto: { lienzo: "grafico-presupuesto", datos: "datos-grafico-presupuesto", colores: ["#C2410C", "#E8A33D", "#7C3AED", "#2E5E1E"] },
        material: { lienzo: "grafico-material", datos: "datos-grafico-material", colores: ["#2E5E1E", "#E8A33D", "#6B7280", "#A3A3A3"] },
        estructura: { lienzo: "grafico-estructura", datos: "datos-grafico-estructura", colores: ["#C2410C", "#E8A33D", "#7C3AED"] }
    };
    function dibujarQueso(pagina) {
        var queso = QUESOS[pagina];
        var fuenteQueso = queso && document.getElementById(queso.datos);
        if (!fuenteQueso) { return null; }
        var datosQueso = JSON.parse(fuenteQueso.textContent);
        return new Chart(document.getElementById(queso.lienzo), {
            type: "pie",
            data: {
                labels: datosQueso.nombres,
                datasets: [{ data: datosQueso.importes, backgroundColor: queso.colores, borderColor: "#fff", borderWidth: 2 }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: { display: false },
                    tooltip: Object.assign({}, VENTANA, { callbacks: { label: function (c) {
                        return " " + c.label + ": " + euros.format(c.parsed) + " (" + datosQueso.porcentajes[c.dataIndex].toLocaleString("es-ES") + " %)";
                    } } })
                }
            }
        });
    }
})();
