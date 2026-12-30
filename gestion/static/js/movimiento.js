// Respuesta visual (movimiento.css): línea de carga, botones ocupados, fila guardada y raya de las pestañas.
// Va el último: mira si otro archivo ya se ha encargado del clic o del envío (defaultPrevented) y entonces no hace nada.

// ---------- Cargando: si la página nueva tarda más de un cuarto de segundo, sale una línea arriba ----------
(function () {
    var espera = null, linea = null, soltar = [];

    function cargando() {
        clearTimeout(espera);
        espera = setTimeout(function () {
            if (linea) { return; }
            linea = document.createElement("div");
            linea.className = "cargando";
            linea.setAttribute("aria-hidden", "true");
            document.body.appendChild(linea);
            // Si era una descarga, la página no cambia: la línea se quita sola
            espera = setTimeout(parar, 15000);
        }, 250);
    }
    function parar() {
        clearTimeout(espera);
        if (linea) { linea.remove(); linea = null; }
    }

    window.addEventListener("click", function (evento) {
        if (evento.defaultPrevented || evento.button || evento.ctrlKey || evento.metaKey || evento.shiftKey || evento.altKey) { return; }
        var enlace = evento.target.closest && evento.target.closest("a[href]");
        if (!enlace || (enlace.target && enlace.target !== "_self") || enlace.hasAttribute("download") || enlace.origin !== location.origin) { return; }
        if (enlace.hash && enlace.pathname + enlace.search === location.pathname + location.search) { return; }
        cargando();
    });

    // Familia, tipo y orden: main.js envía el formulario sin que salte «submit»
    document.addEventListener("change", function (evento) {
        if (evento.target.matches("select[data-filtro]")) { cargando(); }
    });

    // ---------- Al enviar un formulario, su botón gira y no se puede enviar dos veces ----------
    window.addEventListener("submit", function (evento) {
        if (evento.target.dataset.enviado) { evento.preventDefault(); evento.stopImmediatePropagation(); }
    }, true);
    window.addEventListener("submit", function (evento) {
        var formulario = evento.target;
        var destino = (evento.submitter && evento.submitter.formTarget) || formulario.target;
        if (evento.defaultPrevented || (destino && destino !== "_self") || formulario.method === "dialog") { return; }
        var boton = evento.submitter;
        formulario.dataset.enviado = "1";
        var gira = setTimeout(function () {
            if (boton) { boton.classList.add("ocupado"); boton.setAttribute("aria-busy", "true"); }
        }, 150);
        function liberar() {
            clearTimeout(gira);
            clearTimeout(limite);
            delete formulario.dataset.enviado;
            if (boton) { boton.classList.remove("ocupado"); boton.removeAttribute("aria-busy"); }
        }
        // Por si la página no llega a cambiar (se para la carga). Subir archivos puede tardar más
        var limite = setTimeout(liberar, formulario.enctype === "multipart/form-data" ? 180000 : 20000);
        soltar.push(liberar);
        cargando();
    });

    // Al volver atrás, el navegador puede enseñar la página tal como se dejó
    window.addEventListener("pageshow", function () {
        parar();
        soltar.splice(0).forEach(function (liberar) { liberar(); });
    });
})();

// ---------- Almacén y Material/Precios: la fila que se acaba de guardar se ilumina ----------
(function () {
    var CLAVE = "fila-guardada";
    try {
        var accion = sessionStorage.getItem(CLAVE);
        sessionStorage.removeItem(CLAVE);
        document.querySelectorAll(".stock-form").forEach(function (formulario) {
            var direccion = formulario.getAttribute("action");
            if (accion === direccion && document.querySelector(".aviso--success")) {
                var fila = formulario.closest("tr");
                if (fila) { fila.classList.add("fila-guardada"); }
            }
            formulario.addEventListener("submit", function () { sessionStorage.setItem(CLAVE, direccion); });
        });
    } catch (error) { /* Sin sessionStorage no se ilumina */ }
})();

// ---------- Pestañas del trabajo: la raya verde se desliza hasta la elegida ----------
document.querySelectorAll(".pestanas-proyecto--activas").forEach(function (bloque) {
    var barra = bloque.querySelector(".pestanas-proyecto__barra");
    if (!barra) { return; }
    var raya = document.createElement("span");
    raya.className = "pestanas-proyecto__raya";
    raya.setAttribute("aria-hidden", "true");
    barra.appendChild(raya);

    function colocar(suave) {
        var activa = barra.querySelector(".pestana-proyecto--activa");
        if (!activa) { return; }
        var izquierda = activa.offsetLeft, ancho = activa.offsetWidth;
        raya.style.transition = suave ? "" : "none";
        raya.style.transform = "translateX(" + izquierda + "px) scaleX(" + ancho / 100 + ")";
        // En el móvil la fila se desliza: la pestaña elegida queda en el centro
        if (barra.scrollWidth > barra.clientWidth) {
            var quieto = !suave || window.matchMedia("(prefers-reduced-motion: reduce)").matches;
            barra.scrollTo({ left: izquierda - (barra.clientWidth - ancho) / 2, behavior: quieto ? "instant" : "smooth" });
        }
    }
    colocar(false);
    bloque.classList.add("pestanas-proyecto--con-raya");
    // main.js cambia la clase de la pestaña elegida, se abra desde donde se abra
    new MutationObserver(function () {
        bloque.classList.add("pestanas-proyecto--usadas");
        colocar(true);
    }).observe(barra, { subtree: true, attributes: true, attributeFilter: ["class"] });
    // Al girar el móvil o cuando termina de llegar la letra
    new ResizeObserver(function () { colocar(false); }).observe(barra);
});
