// Líneas de albarán por revisar (ficha del trabajo): elegir el material, guardarlo en Materiales o descartar
// la línea sin recargar la página. Sin JavaScript los botones siguen funcionando, recargando.
(function () {
    var catalogo = document.getElementById("catalogo-materiales");
    var nuevoMaterial = document.getElementById("nuevo-material-albaran");
    if (!catalogo) { return; }

    // --- El catálogo está una sola vez en la página y se copia en la lista de una línea cuando se va a abrir ---
    function rellenar(evento) {
        var lista = evento.target.closest("select[data-catalogo]");
        if (!lista || lista.dataset.catalogo === "listo") { return; }
        var elegido = lista.value;
        // Fuera el material que ya venía puesto: está también en el catálogo
        while (lista.options.length > 1) { lista.remove(1); }
        lista.appendChild(catalogo.content.cloneNode(true));
        lista.value = elegido;
        lista.dataset.catalogo = "listo";
    }
    document.addEventListener("desplegable:abrir", rellenar);   // lo avisa desplegables.js antes de enseñar la lista

    // Un material recién creado se añade al catálogo de la página, dentro de su familia
    function ponerEnCatalogo(contenedor, material) {
        if (contenedor.querySelector('option[value="' + material.id + '"]')) { return; }
        var grupo = Array.prototype.find.call(contenedor.querySelectorAll("optgroup"), function (g) { return g.label === material.familia; });
        if (!grupo) {
            grupo = document.createElement("optgroup");
            grupo.label = material.familia;
            contenedor.appendChild(grupo);
        }
        grupo.appendChild(new Option(material.nombre, material.id));
    }

    // --- «+»: se abre el formulario con el nombre y el precio por unidad del albarán ---
    function recordarFamilia(codigo) {
        try { sessionStorage.setItem("familia-albaran", codigo); } catch (e) {}
    }
    function ultimaFamilia() {
        try { return sessionStorage.getItem("familia-albaran") || ""; } catch (e) { return ""; }
    }

    function cerrar(formulario) {
        var linea = formulario.closest(".linea-albaran");
        formulario.remove();
        linea.querySelector("[data-linea-albaran]").style.display = "";
        linea.querySelector("[data-nuevo-material]").focus();
    }

    document.addEventListener("click", function (evento) {
        var mas = evento.target.closest("[data-nuevo-material]");
        if (mas && nuevoMaterial) {
            evento.preventDefault();
            var opciones = mas.closest("form");
            var formulario = nuevoMaterial.content.firstElementChild.cloneNode(true);
            formulario.action = mas.formAction;
            formulario.elements.nombre.value = mas.dataset.nombre.replace(/\s+/g, " ").trim().slice(0, 100);
            formulario.elements.precio.value = mas.dataset.precio;
            // La familia de la última vez: en un albarán suelen ir seguidos los de la misma
            formulario.elements.categoria.value = ultimaFamilia();
            opciones.style.display = "none";
            opciones.after(formulario);
            Desplegables.preparar(formulario);
            formulario.elements.categoria.focus();
            return;
        }
        var cancelar = evento.target.closest("[data-cancelar]");
        if (cancelar && cancelar.closest("[data-guardar-material]")) { cerrar(cancelar.closest("form")); }
    });
    document.addEventListener("keydown", function (evento) {
        var formulario = evento.key === "Escape" && evento.target.closest("[data-guardar-material]");
        if (formulario) { cerrar(formulario); }
    });

    // --- Enviar sin recargar: el servidor devuelve las líneas que han cambiado ---
    var hayApuntes = false;

    function avisar(formulario, texto) {
        var aviso = formulario.querySelector(".error-campo") || document.createElement("p");
        aviso.className = "error-campo";
        aviso.setAttribute("role", "alert");
        aviso.textContent = texto;
        formulario.appendChild(aviso);
    }

    function cambiarLineas(lineas) {
        lineas.forEach(function (cambio) {
            var vieja = document.getElementById("linea-albaran-" + cambio.id);
            if (!vieja) { return; }
            var molde = document.createElement("template");
            molde.innerHTML = cambio.html.trim();
            var nueva = molde.content.querySelector("li");
            vieja.replaceWith(nueva);
            Desplegables.preparar(nueva);
        });
    }

    // Después de una línea, el foco pasa a la siguiente por revisar (la página no se mueve)
    function siguiente(id) {
        var pendientes = Array.prototype.slice.call(document.querySelectorAll(".linea-albaran"));
        var actual = pendientes.findIndex(function (l) { return l.id === id; });
        var otra = pendientes.slice(actual + 1).find(function (l) { return l.querySelector("[data-nuevo-material]"); });
        if (otra) { otra.querySelector("[data-nuevo-material]").focus({ preventScroll: true }); }
    }

    document.addEventListener("submit", function (evento) {
        var formulario = evento.target.closest("[data-linea-albaran]");
        if (!formulario) { return; }
        evento.preventDefault();
        if (formulario.dataset.enviando) { return; }
        formulario.dataset.enviando = "1";
        var boton = evento.submitter;
        var direccion = boton && boton.hasAttribute("formaction") ? boton.formAction : formulario.action;
        var id = formulario.closest(".linea-albaran").id;

        fetch(direccion, {
            method: "POST",
            body: new FormData(formulario),
            headers: { "X-Requested-With": "fetch", "Accept": "application/json" },
        })
            .then(function (respuesta) { return respuesta.json(); })
            .then(function (datos) {
                if (!datos.ok) { avisar(formulario, datos.mensaje); return; }
                if (formulario.elements.categoria) { recordarFamilia(formulario.elements.categoria.value); }
                if (datos.material) {
                    ponerEnCatalogo(catalogo.content, datos.material);
                    document.querySelectorAll('select[data-catalogo="listo"]').forEach(function (lista) { ponerEnCatalogo(lista, datos.material); });
                }
                hayApuntes = hayApuntes || Boolean(datos.apuntado);
                cambiarLineas(datos.lineas);
                siguiente(id);
            })
            .catch(function () { avisar(formulario, "No se ha podido guardar. Recarga la página y prueba otra vez."); })
            .finally(function () { delete formulario.dataset.enviando; });
    });

    // Si se ha apuntado material, las otras pestañas (Apuntes, Balance) se han quedado antiguas: al abrirlas se recarga
    document.addEventListener("click", function (evento) {
        var pestana = evento.target.closest("[data-pestana]");
        if (hayApuntes && pestana && pestana.dataset.pestana !== "albaranes") { location.reload(); }
    });
})();
