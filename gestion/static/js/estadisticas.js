// Evaluación económica mensual de todos los trabajos (Chart.js).
// Barras apiladas de gastos (materiales, trabajadores, subcontratas), barra de ingresos
// (certificaciones, anticipos y cuotas) y línea de beneficio del mes.
// Los datos los escribe Django en la página con el filtro json_script (<script id="datos-grafico">).
(function () {
    var lienzo = document.getElementById("grafico-meses");
    var fuente = document.getElementById("datos-grafico");
    if (!lienzo || !fuente || typeof Chart === "undefined") { return; }
    var datos = JSON.parse(fuente.textContent);
    var euros = new Intl.NumberFormat("es-ES", { style: "currency", currency: "EUR", maximumFractionDigits: 0, useGrouping: "always" });

    new Chart(lienzo, {
        data: {
            labels: datos.meses,
            datasets: [
                { type: "bar", label: "Materiales", data: datos.material, backgroundColor: "#C2410C", stack: "gastos", order: 2, maxBarThickness: 28, borderRadius: 2 },
                { type: "bar", label: "Trabajadores", data: datos.personal, backgroundColor: "#E8A33D", stack: "gastos", order: 2, maxBarThickness: 28, borderRadius: 2 },
                { type: "bar", label: "Subcontratas", data: datos.subcontratas, backgroundColor: "#7C3AED", stack: "gastos", order: 2, maxBarThickness: 28, borderRadius: 2 },
                { type: "bar", label: "Ingresos", data: datos.ingresos, backgroundColor: "#2E5E1E", stack: "ingresos", order: 2, maxBarThickness: 28, borderRadius: 2 },
                { type: "line", label: "Beneficio", data: datos.beneficio, borderColor: "#1D4ED8", backgroundColor: "#1D4ED8", tension: 0.25, pointRadius: 3, order: 1, stack: "beneficio" }
            ]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            interaction: { mode: "index", intersect: false },
            plugins: {
                legend: { position: "bottom", labels: { usePointStyle: true, pointStyle: "rectRounded", padding: 14 } },
                tooltip: {
                    backgroundColor: "#ffffff", titleColor: "#1F2A17", bodyColor: "#3B4A32", borderColor: "#D5DECB",
                    borderWidth: 1, padding: 12, boxPadding: 4, usePointStyle: true,
                    filter: function (e) { return e.parsed.y !== 0 || e.dataset.label === "Beneficio"; },
                    callbacks: { label: function (c) { return " " + c.dataset.label + ": " + euros.format(c.parsed.y); } }
                }
            },
            scales: {
                x: { stacked: true, grid: { display: false } },
                y: { stacked: true, grid: { color: "#EEF2EA" }, border: { display: false }, ticks: { callback: function (valor) { return euros.format(valor); } } }
            }
        }
    });
})();
