// Gasto diario en Claude (Chart.js): barras apiladas por modelo o por tarea.
// Los datos los escribe Django en la página con el filtro json_script (<script id="datos-gasto">).
(function () {
    var lienzo = document.getElementById("grafico-gasto");
    var fuente = document.getElementById("datos-gasto");
    if (!lienzo || !fuente || typeof Chart === "undefined") { return; }
    var datos = JSON.parse(fuente.textContent);
    var colores = ["#2E5E1E", "#E8A33D", "#7C3AED", "#1D4ED8", "#C2410C"];
    var dolares = new Intl.NumberFormat("es-ES", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    function texto(valor) { return dolares.format(valor) + " $"; }

    new Chart(lienzo, {
        type: "bar",
        data: {
            labels: datos.dias,
            datasets: datos.series.map(function (serie, n) {
                return { label: serie.nombre, data: serie.datos, backgroundColor: colores[n % colores.length], maxBarThickness: 28, borderRadius: 2 };
            })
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
                    filter: function (e) { return e.parsed.y !== 0; },
                    callbacks: { label: function (c) { return " " + c.dataset.label + ": " + texto(c.parsed.y); } }
                }
            },
            scales: {
                x: { stacked: true, grid: { display: false }, ticks: { maxRotation: 0, autoSkipPadding: 12 } },
                y: { stacked: true, beginAtZero: true, grid: { color: "#EEF2EA" }, border: { display: false }, ticks: { callback: texto, maxTicksLimit: 6 } }
            }
        }
    });
})();
