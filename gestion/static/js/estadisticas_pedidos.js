// Gráficas de los pedidos de material (Chart.js): mes a mes por clase, por familia y los 10 materiales con más gasto.
// Los datos los escribe Django en la página con json_script (<script id="datos-pedidos">).
(function () {
    var fuente = document.getElementById("datos-pedidos");
    if (!fuente || typeof Chart === "undefined") { return; }
    var datos = JSON.parse(fuente.textContent);
    var euros = new Intl.NumberFormat("es-ES", { style: "currency", currency: "EUR", maximumFractionDigits: 0, useGrouping: "always" });
    var VENTANA = { backgroundColor: "#ffffff", titleColor: "#1F2A17", bodyColor: "#3B4A32", footerColor: "#1F2A17",
                    borderColor: "#D5DECB", borderWidth: 1, padding: 12, boxPadding: 4, usePointStyle: true };
    var EJE_EUROS = { beginAtZero: true, grid: { color: "#EEF2EA" }, border: { display: false },
                      ticks: { maxTicksLimit: 6, callback: function (v) { return euros.format(v); } } };
    var COLORES_CLASE = { PRI: "#2E5E1E", ACC: "#E8A33D", SOP: "#6B7280" };
    var COLORES = ["#2E5E1E", "#C2410C", "#E8A33D", "#1D4ED8", "#7C3AED", "#0E7490", "#A16207", "#6B7280", "#BE185D"];

    // 1. Mes a mes, barras apiladas por clase de material
    new Chart(document.getElementById("grafico-pedidos-meses"), {
        type: "bar",
        data: {
            labels: datos.meses,
            datasets: datos.clases.map(function (clase) {
                return { label: clase.nombre, data: clase.datos, backgroundColor: COLORES_CLASE[clase.clave], maxBarThickness: 34, borderRadius: 3 };
            })
        },
        options: {
            responsive: true, maintainAspectRatio: false, interaction: { mode: "index", intersect: false },
            plugins: {
                legend: { position: "bottom", labels: { usePointStyle: true, pointStyle: "rectRounded", padding: 14 } },
                tooltip: Object.assign({}, VENTANA, {
                    filter: function (e) { return e.parsed.y !== 0; },
                    callbacks: {
                        label: function (c) { return " " + c.dataset.label + ": " + euros.format(c.parsed.y); },
                        footer: function (e) {
                            var total = e.reduce(function (s, x) { return s + x.parsed.y; }, 0);
                            return "Total del mes: " + euros.format(total);
                        }
                    }
                })
            },
            scales: { x: { stacked: true, grid: { display: false } }, y: Object.assign({ stacked: true }, EJE_EUROS) }
        }
    });

    // 2. Por familia, en queso
    new Chart(document.getElementById("grafico-pedidos-familias"), {
        type: "pie",
        data: { labels: datos.familias.nombres, datasets: [{ data: datos.familias.importes, backgroundColor: COLORES, borderColor: "#fff", borderWidth: 2 }] },
        options: {
            responsive: true, maintainAspectRatio: false,
            plugins: {
                legend: { display: false },
                tooltip: Object.assign({}, VENTANA, { callbacks: { label: function (c) {
                    return " " + c.label + ": " + euros.format(c.parsed) + " (" + datos.familias.porcentajes[c.dataIndex].toLocaleString("es-ES") + " %)";
                } } })
            }
        }
    });

    // 3. Los 10 materiales con más gasto, barras horizontales
    new Chart(document.getElementById("grafico-pedidos-materiales"), {
        type: "bar",
        data: { labels: datos.materiales.nombres, datasets: [{ label: "Gasto", data: datos.materiales.importes, backgroundColor: "#2E5E1E", borderRadius: 3, maxBarThickness: 22 }] },
        options: {
            indexAxis: "y", responsive: true, maintainAspectRatio: false,
            plugins: { legend: { display: false }, tooltip: Object.assign({}, VENTANA, { callbacks: { label: function (c) { return " " + euros.format(c.parsed.x); } } }) },
            scales: {
                x: EJE_EUROS,
                y: { grid: { display: false }, ticks: { callback: function (v) { var t = this.getLabelForValue(v); return t.length > 26 ? t.slice(0, 25) + "…" : t; } } }
            }
        }
    });
})();
