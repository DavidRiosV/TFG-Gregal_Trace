// Gráficos del panel (Chart.js): gasto diario en Claude y ejecuciones diarias de n8n, en barras apiladas.
// Los datos los escribe Django en la página con el filtro json_script.
(function () {
    var dolares = new Intl.NumberFormat("es-ES", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

    function dibujar(idLienzo, idDatos, colores, texto) {
        var lienzo = document.getElementById(idLienzo);
        var fuente = document.getElementById(idDatos);
        if (!lienzo || !fuente || typeof Chart === "undefined") { return; }
        var datos = JSON.parse(fuente.textContent);
        // El color del texto sale de la página, para que se lea en claro y en oscuro
        Chart.defaults.color = getComputedStyle(lienzo.parentNode).color;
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
                    y: { stacked: true, beginAtZero: true, grid: { color: "rgba(128, 140, 120, 0.2)" }, border: { display: false }, ticks: { callback: texto, maxTicksLimit: 6 } }
                }
            }
        });
    }

    dibujar("grafico-gasto", "datos-gasto", ["#2E5E1E", "#E8A33D", "#7C3AED", "#1D4ED8", "#C2410C"], function (valor) { return dolares.format(valor) + " $"; });

    // n8n puede tardar unos segundos: se pide cuando la página ya se ve
    var hueco = document.querySelector("[data-cargar]");
    if (!hueco) { return; }
    fetch(hueco.dataset.cargar, { credentials: "same-origin" }).then(function (respuesta) {
        if (!respuesta.ok || respuesta.redirected) { throw new Error(respuesta.status); }
        return respuesta.text();
    }).then(function (html) {
        hueco.innerHTML = html;
        dibujar("grafico-n8n", "datos-n8n", ["#2E5E1E", "#B42318"], function (valor) { return Number.isInteger(valor) ? String(valor) : ""; });
        if (location.hash === "#n8n") { document.getElementById("n8n").scrollIntoView(); }
    }).catch(function () {
        hueco.textContent = "No se ha podido cargar n8n. Recarga la página.";
    });
})();
