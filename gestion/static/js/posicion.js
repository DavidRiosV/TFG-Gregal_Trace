// La página se queda a la altura en la que se estaba.
// - Al cambiar un filtro, el año, el orden o la vista, y al guardar o borrar algo: es la misma página, misma altura.
// - Al entrar en algo (un trabajo, un material) y volver, también por «Cancelar», guardar o las migas: la lista
//   sale como se dejó, con sus filtros.
// - Empieza arriba lo que es nuevo: lo que se abre desde el menú o el buscador, o una página en la que se entra.
// Va en principal.html justo detrás del contenido, para que la página ya salga colocada, sin saltos.
(function () {
    var CLAVE = "camino", MAXIMO = 20;
    var contenido = document.getElementById("contenido");
    if (!contenido || !window.performance) { return; }

    // «camino»: las páginas por las que se ha pasado desde el menú hasta aquí, con la altura de cada una
    var camino = [], salida = {};
    try {
        var guardado = JSON.parse(sessionStorage.getItem(CLAVE)) || {};
        camino = guardado.camino || [];
        salida = guardado.salida || {};
    } catch (error) { return; /* Sin sessionStorage, las páginas se abren por arriba */ }

    function aqui() { return location.pathname + location.search; }
    function instantanea(y) { window.scrollTo({ top: y, behavior: "instant" }); }
    // Los detalles y las tablas que se deslizan de lado, menos los que son parte de una fila o de un menú
    function abribles(tras_guardar) {
        return Array.from(contenido.querySelectorAll("details")).filter(function (d) {
            if (d.closest("td") || d.matches(".mas-acciones, [data-valor-almacen]")) { return false; }
            // Al guardar, los formularios que se despliegan vuelven a salir cerrados
            return !tras_guardar || d.matches(".citas-pasadas, .grafico__tabla, .aceite");
        });
    }
    function de_lado() { return Array.from(contenido.querySelectorAll(".tabla-contenedor")); }
    function pestana() {
        var activa = contenido.querySelector(".pestana-proyecto--activa");
        return activa ? activa.dataset.pestana : "";
    }

    // Si la página se queda más corta que antes, se alarga lo justo para que nada se mueva de debajo del ratón
    function colocar(y) {
        contenido.style.minHeight = "";
        // Más de una vuelta: si la página no llena la pantalla, lo primero que se alarga no se nota
        for (var vuelta = 0; vuelta < 8; vuelta++) {
            var falta = Math.ceil(y + window.innerHeight - document.documentElement.scrollHeight);
            if (falta <= 0) { break; }
            contenido.style.minHeight = contenido.offsetHeight + falta + "px";
        }
        instantanea(y);
    }

    // ---------- Al llegar ----------
    var navegacion = performance.getEntriesByType("navigation")[0];
    var tipo = navegacion ? navegacion.type : "navigate";
    var desde_la_app = document.referrer.indexOf(location.origin + "/") === 0;
    var anterior = camino[camino.length - 1];
    var destino = null, misma = false;
    if (tipo === "navigate" && (!desde_la_app || salida.modo === "nueva")) {
        camino = [];
    } else if (anterior && (anterior.ruta === location.pathname || salida.modo === "pestana")) {
        camino.pop();
        destino = anterior;
        misma = true;
    } else {
        for (var i = camino.length - 1; i >= 0; i--) {
            if (camino[i].url === aqui()) { destino = camino[i]; camino = camino.slice(0, i); break; }
        }
    }
    // Con atrás, adelante o recargar, el navegador ya deja la página en su sitio
    if (tipo !== "navigate" || salida.modo === "arriba") { destino = null; }

    // Se vuelve a la misma pestaña de la ficha. Si la dirección ya pide otra, manda esa
    if (destino && destino.pestana && (misma || destino.url === aqui())) {
        if (!location.hash && document.getElementById(destino.pestana) && !contenido.querySelector('[data-mover="1"]')) {
            history.replaceState(history.state, "", "#" + destino.pestana);
        } else if (location.hash && location.hash !== "#" + destino.pestana && contenido.querySelector('[data-pestana="' + location.hash.slice(1) + '"]')) {
            destino = null;
        }
    }

    var tocada = false;   // en cuanto la persona mueve la página, ya no se toca
    ["wheel", "touchstart", "keydown", "mousedown"].forEach(function (gesto) {
        window.addEventListener(gesto, function () { tocada = true; }, { passive: true, capture: true });
    });

    function llegar() {
        if (!destino || tocada) { return; }
        if (salida.modo === "lista") {
            // Otra página de una lista: se empieza por su primera fila. Dentro de una pestaña ya lo hace main.js
            if (location.hash) { return; }
            var navegador = contenido.querySelectorAll(".paginas")[salida.numero] || contenido.querySelector(".paginas");
            var lista = navegador && navegador.closest(".panel, section");
            var margen = window.matchMedia("(max-width: 760px)").matches ? 84 : 16;
            var principio = lista ? lista.getBoundingClientRect().top + window.scrollY - margen : 0;
            instantanea(Math.max(0, Math.min(destino.y, principio)));
            return;
        }
        colocar(destino.y);
        de_lado().forEach(function (tabla, n) { if (destino.lados[n]) { tabla.scrollLeft = destino.lados[n]; } });
        // Si el formulario ha vuelto con errores, se enseña el primero
        var error = Array.from(contenido.querySelectorAll(".error-campo")).find(function (e) { return e.offsetParent; });
        if (error) {
            var caja = error.getBoundingClientRect();
            if (caja.top < 80 || caja.bottom > window.innerHeight - 80) { error.scrollIntoView({ block: "center", behavior: "instant" }); }
        }
    }
    if (destino) {
        var ahora = abribles(salida.modo === "guardar");
        if (destino.abiertos.length === abribles().length) {
            abribles().forEach(function (d, n) { if (destino.abiertos[n] && ahora.indexOf(d) !== -1) { d.open = true; } });
        }
        llegar();
        // Otra vez cuando los demás archivos ya han colocado lo suyo (pestañas, gráficas)
        document.addEventListener("DOMContentLoaded", llegar);
        window.addEventListener("load", llegar);
    }

    // «Cancelar» y las migas llevan a la lista tal como estaba, con su búsqueda y sus filtros
    contenido.querySelectorAll("a[href]").forEach(function (enlace) {
        if (enlace.origin !== location.origin || enlace.search || enlace.hash || enlace.pathname === location.pathname) { return; }
        if (!enlace.matches(".migas a, .boton--secundario")) { return; }
        for (var i = camino.length - 1; i >= 0; i--) {
            if (camino[i].ruta === enlace.pathname) { enlace.href = camino[i].url; return; }
        }
    });

    // ---------- Al salir ----------
    var modo = "", numero = 0;
    window.addEventListener("click", function (evento) {
        modo = "";
        var enlace = evento.target.closest && evento.target.closest("a[href]");
        if (!enlace || evento.defaultPrevented) { return; }
        if (!contenido.contains(enlace)) { modo = "nueva"; }
        else if (enlace.closest(".paginas")) {
            modo = "lista";
            numero = Array.from(contenido.querySelectorAll(".paginas")).indexOf(enlace.closest(".paginas"));
        }
        else if (enlace.hasAttribute("data-arriba")) { modo = "arriba"; }
        // Compras y Ventas, Clientes y Proveedores…: son páginas distintas, pero se ven como pestañas
        else if (enlace.matches(".segmento, .apartado")) { modo = "pestana"; }
    });
    window.addEventListener("submit", function (evento) {
        var formulario = evento.target;
        if (evento.defaultPrevented || formulario.method !== "post") { return; }
        modo = contenido.contains(formulario) ? "guardar" : "nueva";
        if (modo === "nueva") { return; }
        // De dónde se viene, para que el servidor devuelva a la lista con sus filtros (volver_a, en views/comun.py)
        formulario.querySelectorAll('input[name="volver_a"]').forEach(function (campo) { campo.remove(); });
        [aqui()].concat(camino.map(function (paso) { return paso.url; }).reverse()).slice(0, 6).forEach(function (url) {
            var campo = document.createElement("input");
            campo.type = "hidden";
            campo.name = "volver_a";
            campo.value = url;
            formulario.appendChild(campo);
        });
    });
    window.addEventListener("pagehide", function () {
        var paso = {
            url: aqui(), ruta: location.pathname, y: Math.round(window.scrollY), pestana: pestana(),
            abiertos: abribles().map(function (d) { return d.open; }),
            lados: de_lado().map(function (tabla) { return tabla.scrollLeft; })
        };
        try {
            sessionStorage.setItem(CLAVE, JSON.stringify({
                camino: camino.concat([paso]).slice(-MAXIMO), salida: { modo: modo, numero: numero }
            }));
        } catch (error) { /* sin memoria */ }
    });
    // Al volver atrás, el navegador puede enseñar la página tal como se dejó
    window.addEventListener("pageshow", function () { modo = ""; });

    // Pestañas de la ficha: si la nueva es más corta, la barra de pestañas no se mueve de donde se ha pulsado
    var altura = 0;
    window.addEventListener("click", function (evento) {
        if (evento.target.closest && evento.target.closest("[data-pestana]")) { altura = window.scrollY; }
    }, true);
    window.addEventListener("click", function (evento) {
        if (evento.target.closest && evento.target.closest("[data-pestana]")) { colocar(altura); }
    });
})();
