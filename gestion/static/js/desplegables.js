// Desplegables con buscador: al pulsarlos se abre la lista, agrupada por tipos, y al escribir se queda en
// lo que coincide (sin tildes, en cualquier orden). Vale para tres casos:
//   · Todos los <select>: solo se puede elegir algo de la lista. El <select> sigue ahí, escondido, y es lo que se envía.
//   · <input list="...">: campo con sugerencias (<datalist>). Con data-solo-lista en el <datalist>, hay que elegir una;
//     sin él se puede escribir algo nuevo (un cliente o una empresa que no estaba).
//   · Los buscadores de las listas (<form class="buscador">): al escribir se ven los primeros resultados, que manda el
//     servidor (views/previa.py). Pulsar uno lo abre; «Buscar» o Intro siguen enseñando la lista entera.
// Sin JavaScript quedan los del navegador, que también funcionan.
var Desplegables = (function () {
    var panel = null;     // la lista que está abierta (solo hay una a la vez)
    var actual = null;    // { entrada, lista (<select> o <datalist>), soloLista, escribiendo } o, en un buscador, { entrada, total, formulario }
    var elegida = -1;     // opción marcada con el teclado
    var contador = 0;
    var MAXIMO = 200;     // opciones que se pintan de una vez: con miles (el catálogo) se quedaba congelado al abrir

    function sinTildes(texto) { return texto.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase(); }
    function crear(etiqueta, clase, texto) {
        var elemento = document.createElement(etiqueta);
        elemento.className = clase;
        if (texto) { elemento.textContent = texto; }
        return elemento;
    }
    function esSelect(lista) { return lista.tagName === "SELECT"; }
    // La opción sin valor («Todas», «Sin tipo»): si se puede dejar así, sale la primera de la lista
    function opcionVacia(select) {
        return Array.prototype.find.call(select.options, function (o) { return !o.value; });
    }
    function sinRayas(texto) { return /^-*$/.test(texto) ? "" : texto; }   // Django pone «---------»
    function textoElegido(select) {
        var opcion = select.options[select.selectedIndex];
        return opcion && opcion.value ? opcion.textContent.trim() : "";
    }

    // ---------- La lista ----------
    function leerOpciones(lista) {
        // Las escondidas o apagadas no se pueden elegir (los tipos de otra familia, por ejemplo)
        var opciones = Array.prototype.filter.call(lista.querySelectorAll("option"), function (o) { return o.value && !o.hidden && !o.disabled; }).map(function (o) {
            var grupo = o.parentElement.tagName === "OPTGROUP" ? o.parentElement.label : "";
            // En un <select> el texto es el nombre; en un <datalist> el nombre es el valor y el texto, una aclaración
            var nombre = esSelect(lista) ? o.textContent.trim() : o.value;
            var detalle = esSelect(lista) ? "" : o.textContent.trim();
            return { valor: o.value, nombre: nombre, detalle: detalle === nombre ? "" : detalle, grupo: grupo,
                     buscar: sinTildes(nombre + " " + detalle + " " + grupo) };
        });
        var vacia = esSelect(lista) && !lista.required && opcionVacia(lista);
        if (vacia) { opciones.unshift({ valor: "", nombre: sinRayas(vacia.textContent.trim()) || "Sin elegir", detalle: "", grupo: "", buscar: "" }); }
        return opciones;
    }

    function coincidencias() {
        if (actual.formulario) { return actual.opciones; }   // ya vienen buscadas del servidor
        var palabras = actual.escribiendo ? sinTildes(actual.entrada.value).split(/\s+/).filter(Boolean) : [];
        return actual.opciones.filter(function (o) {
            return (o.valor || !palabras.length) && palabras.every(function (p) { return o.buscar.indexOf(p) !== -1; });
        });
    }

    function pintar() {
        var opciones = coincidencias();
        var grupoAnterior = null;
        var puesta = actual.formulario ? null : esSelect(actual.lista) ? actual.lista.value : actual.entrada.value;
        var total = opciones.length;
        // Sin escribir nada, desde un poco antes de la que está puesta, para que se vea
        var puestaEn = actual.escribiendo ? -1 : opciones.findIndex(function (o) { return o.valor === puesta; });
        var desde = puestaEn < MAXIMO ? 0 : Math.min(puestaEn - 20, total - MAXIMO);
        opciones = opciones.slice(desde, desde + MAXIMO);
        panel.textContent = "";
        elegida = -1;
        opciones.forEach(function (o, i) {
            if (o.grupo && o.grupo !== grupoAnterior) {
                var titulo = crear("div", "desplegable-lista__grupo", o.grupo);
                titulo.setAttribute("role", "presentation");
                panel.appendChild(titulo);
                grupoAnterior = o.grupo;
            }
            var fila = crear(actual.formulario ? "a" : "div", "desplegable-lista__opcion", o.nombre);
            if (actual.formulario) { fila.href = o.valor; fila.tabIndex = -1; }
            fila.id = panel.id + "-" + i;
            fila.setAttribute("role", "option");
            fila.setAttribute("aria-selected", o.valor === puesta ? "true" : "false");
            if (o.detalle) { fila.appendChild(crear("span", "desplegable-lista__detalle", o.detalle)); }
            else { fila.addEventListener("click", function () { elegir(o); }); }
            panel.appendChild(fila);
            if (!actual.escribiendo && o.valor === puesta) { elegida = i; }
        });
        actual.visibles = opciones;
        if (actual.formulario && actual.total > opciones.length) { panel.appendChild(botonVerTodos(actual)); }
        if (total > MAXIMO && !actual.formulario) { panel.appendChild(crear("p", "desplegable-lista__vacio", "Hay " + (total - MAXIMO) + " más. Escribe para encontrarlo.")); }
        if (!opciones.length && actual.soloLista) { panel.appendChild(crear("p", "desplegable-lista__vacio", "No hay ninguno que coincida.")); }
        panel.hidden = !panel.childNodes.length;
        // Escribiendo, la primera ya queda marcada para elegirla con Intro. Si se puede poner algo nuevo, no
        // En un buscador tampoco: Intro busca
        if (actual.escribiendo && actual.soloLista && opciones.length && !actual.formulario) { elegida = 0; }
        marcar(elegida);
        colocar();
    }

    function marcar(indice) {
        var filas = panel.querySelectorAll("[role=option]");
        elegida = indice;
        filas.forEach(function (fila, i) { fila.classList.toggle("desplegable-lista__opcion--marcada", i === indice); });
        if (indice < 0) { actual.entrada.removeAttribute("aria-activedescendant"); return; }
        var fila = filas[indice];
        actual.entrada.setAttribute("aria-activedescendant", fila.id);
        // Solo se mueve la lista, no la página
        if (fila.offsetTop < panel.scrollTop) { panel.scrollTop = indice === 0 ? 0 : fila.offsetTop; }
        else if (fila.offsetTop + fila.offsetHeight > panel.scrollTop + panel.clientHeight) { panel.scrollTop = fila.offsetTop + fila.offsetHeight - panel.clientHeight; }
    }

    // Debajo del campo o, si no cabe (abajo del todo, o con el teclado del móvil abierto), encima
    function colocar() {
        if (!panel) { return; }
        var caja = (actual.entrada.closest(".entrada, .buscador") || actual.entrada).getBoundingClientRect();
        var vista = window.visualViewport;
        var arriba = vista ? vista.offsetTop : 0;
        var abajo = arriba + (vista ? vista.height : window.innerHeight);
        var debajo = abajo - caja.bottom - 12, encima = caja.top - arriba - 12;
        var subir = debajo < 200 && encima > debajo;
        var ancho = Math.min(Math.max(caja.width, 260), document.documentElement.clientWidth - 16);
        panel.style.maxHeight = Math.max(120, Math.min(340, subir ? encima : debajo)) + "px";
        panel.style.width = ancho + "px";
        panel.style.left = Math.max(8, Math.min(caja.left, document.documentElement.clientWidth - ancho - 8)) + window.scrollX + "px";
        panel.style.top = (subir ? caja.top - panel.offsetHeight - 4 : caja.bottom + 4) + window.scrollY + "px";
    }

    function ponerPanel(entrada) {
        panel = crear("div", "desplegable-lista");
        panel.id = "desplegable-" + (++contador);
        panel.setAttribute("role", "listbox");
        panel.addEventListener("mousedown", function (evento) { evento.preventDefault(); });   // que el campo no pierda el foco
        document.body.appendChild(panel);
        entrada.setAttribute("aria-expanded", "true");
        entrada.setAttribute("aria-controls", panel.id);
        pintar();
    }

    function abrir(entrada, lista, escribiendo) {
        if (panel && actual.entrada === entrada) { actual.escribiendo = escribiendo || actual.escribiendo; pintar(); return; }
        cerrar();
        lista.dispatchEvent(new CustomEvent("desplegable:abrir", { bubbles: true }));   // por si hay que rellenarla antes
        actual = { entrada: entrada, lista: lista, escribiendo: escribiendo, opciones: leerOpciones(lista),
                   soloLista: esSelect(lista) || lista.hasAttribute("data-solo-lista") };
        ponerPanel(entrada);
    }

    function cerrar() {
        if (!panel) { return; }
        panel.remove();
        panel = null;
        actual.entrada.setAttribute("aria-expanded", "false");
        actual.entrada.removeAttribute("aria-controls");
        actual.entrada.removeAttribute("aria-activedescendant");
        actual = null;
    }

    function elegir(opcion) {
        var entrada = actual.entrada, lista = actual.lista;
        cerrar();
        entrada.value = opcion.valor ? opcion.nombre : "";
        if (esSelect(lista)) {
            lista.value = opcion.valor;
            lista.dispatchEvent(new Event("change", { bubbles: true }));
        } else {
            entrada.dataset.eligiendo = "1";   // para que el aviso de abajo no vuelva a abrir la lista
            entrada.dispatchEvent(new Event("input", { bubbles: true }));
            delete entrada.dataset.eligiendo;
            entrada.dispatchEvent(new Event("change", { bubbles: true }));
        }
    }

    // Al salir del campo: si lo escrito deja uno solo, es ese. Si no, un <select> vuelve a lo que tenía
    function salir(entrada, lista) {
        if (panel && actual.entrada === entrada) {
            var vacio = !entrada.value.trim();
            if (actual.escribiendo && actual.soloLista && !vacio && actual.visibles.length === 1) { elegir(actual.visibles[0]); return; }
            if (actual.escribiendo && vacio && esSelect(lista) && lista.value && opcionVacia(lista)) {
                lista.value = "";
                lista.dispatchEvent(new Event("change", { bubbles: true }));
            }
            cerrar();
        }
        if (esSelect(lista)) { entrada.value = textoElegido(lista); }
    }

    function serCombobox(entrada) {
        entrada.setAttribute("role", "combobox");
        entrada.setAttribute("aria-autocomplete", "list");
        entrada.setAttribute("aria-expanded", "false");
        entrada.autocomplete = "off";
    }
    // Flechas: bajan y suben por la lista abierta
    function moverMarca(tecla) {
        var total = actual.visibles.length;
        if (total) { marcar(tecla === "ArrowDown" ? (elegida + 1) % total : (elegida <= 0 ? total : elegida) - 1); }
    }

    function conectar(entrada, lista) {
        serCombobox(entrada);
        entrada.addEventListener("click", function () {
            if (panel && actual.entrada === entrada) { return; }
            if (entrada.selectionStart === entrada.selectionEnd) { entrada.select(); }   // para escribir otro encima sin borrar
            abrir(entrada, lista, false);
        });
        entrada.addEventListener("input", function () {
            if (!entrada.dataset.eligiendo) { abrir(entrada, lista, true); }
        });
        entrada.addEventListener("blur", function () { salir(entrada, lista); });
        entrada.addEventListener("keydown", function (evento) {
            var abierto = panel && actual.entrada === entrada;
            if (evento.key === "ArrowDown" || evento.key === "ArrowUp") {
                evento.preventDefault();
                if (!abierto) { abrir(entrada, lista, false); return; }
                moverMarca(evento.key);
            } else if (evento.key === "Enter" && abierto && elegida >= 0) {
                evento.preventDefault();   // elige; el formulario se envía con el siguiente Intro
                elegir(actual.visibles[elegida]);
            } else if (evento.key === "Escape" && abierto) {
                evento.preventDefault();
                evento.stopPropagation();
                cerrar();
                if (esSelect(lista)) { entrada.value = textoElegido(lista); }
            }
        });
    }

    // ---------- <select>: delante se pone el campo donde se escribe ----------
    // Su nombre para el lector de pantalla. La etiqueta puede tener el <select> dentro: sus opciones no cuentan
    function nombreDe(select) {
        var etiqueta = select.labels && select.labels[0];
        if (select.getAttribute("aria-label") || !etiqueta) { return select.getAttribute("aria-label"); }
        var copia = etiqueta.cloneNode(true);
        copia.querySelectorAll("select").forEach(function (s) { s.remove(); });
        return copia.textContent.trim();
    }

    function prepararSelect(select) {
        if (select.dataset.desplegable) { return; }
        select.dataset.desplegable = "listo";
        var caja = crear("span", select.closest(".entrada") ? "desplegable" : "desplegable entrada desplegable--suelto");
        var entrada = document.createElement("input");
        var titulo = nombreDe(select);
        entrada.type = "text";
        function ponerAyuda() {
            var vacia = opcionVacia(select);
            entrada.placeholder = vacia && sinRayas(vacia.textContent.trim()) || "Elige…";
            // Con pocas opciones no hace falta escribir: en el móvil no se abre el teclado, que taparía la lista
            entrada.inputMode = select.options.length > 8 ? "text" : "none";
        }
        ponerAyuda();
        entrada.setAttribute("aria-label", titulo || entrada.placeholder);
        entrada.disabled = select.disabled;
        select.before(caja);
        caja.appendChild(entrada);
        caja.appendChild(select);
        select.classList.add("desplegable__select");
        select.tabIndex = -1;
        select.setAttribute("aria-hidden", "true");
        // Al pulsar su etiqueta, o si falta por elegir al enviar, el foco va a lo que se ve
        select.addEventListener("focus", function () { entrada.focus(); });
        function alDia() { if (document.activeElement !== entrada) { entrada.value = textoElegido(select); } }
        select.addEventListener("change", function () { entrada.value = textoElegido(select); });
        // Cuando otro código de la página le pone un valor, también se ve
        var valor = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value");
        Object.defineProperty(select, "value", {
            get: function () { return valor.get.call(select); },
            set: function (nuevo) { valor.set.call(select, nuevo); entrada.value = textoElegido(select); },
        });
        new MutationObserver(function () { ponerAyuda(); alDia(); }).observe(select, { childList: true });   // la página sin conexión lo rellena después
        if (select.form) { select.form.addEventListener("reset", function () { setTimeout(alDia); }); }
        alDia();
        conectar(entrada, select);
    }

    function preparar(raiz) { raiz.querySelectorAll("select:not([multiple])").forEach(prepararSelect); }

    // ---------- <input list>: se prepara al entrar en él (en Almacén hay uno por material) ----------
    document.addEventListener("focusin", function (evento) {
        var entrada = evento.target;
        if (entrada.tagName !== "INPUT" || !entrada.hasAttribute("list")) { return; }
        var lista = document.getElementById(entrada.getAttribute("list"));
        if (!lista) { return; }
        entrada.removeAttribute("list");   // si no, saldría también la lista del navegador
        conectar(entrada, lista);
    });

    // ---------- <form class="buscador">: los primeros resultados mientras se escribe ----------
    function botonVerTodos(buscador) {
        var boton = crear("button", "desplegable-lista__todos", "Ver los " + buscador.total + " resultados");
        boton.type = "button";
        boton.tabIndex = -1;
        boton.addEventListener("click", function () { buscador.formulario.requestSubmit(); });
        return boton;
    }

    function prepararBuscador(formulario) {
        var entrada = formulario.querySelector("input[type=search]");
        if (!entrada) { return; }
        var espera = null, pedido = 0;
        serCombobox(entrada);

        function abierto() { return panel && actual.entrada === entrada; }
        function quitar() {
            clearTimeout(espera);
            pedido++;   // lo que esté en camino ya no vale
            if (abierto()) { cerrar(); }
        }
        function pedir() {
            var este = ++pedido;
            var datos = new URLSearchParams(new FormData(formulario));   // con los filtros y el orden que estén puestos
            datos.set("previa", "1");
            fetch(location.pathname + "?" + datos, { headers: { "Accept": "application/json" } })
                .then(function (respuesta) { return respuesta.json(); })
                .then(function (recibido) {
                    if (este !== pedido || document.activeElement !== entrada) { return; }
                    cerrar();
                    actual = { entrada: entrada, formulario: formulario, total: recibido.total, soloLista: true, escribiendo: true,
                               opciones: recibido.resultados.map(function (r) { return { valor: r.url, nombre: r.titulo, detalle: r.detalle, grupo: "" }; }) };
                    ponerPanel(entrada);
                })
                .catch(function () { if (este === pedido) { quitar(); } });   // sin red: queda el botón «Buscar»
        }
        function escribir() {
            if (entrada.value.trim().length < 2) { quitar(); return; }
            clearTimeout(espera);
            espera = setTimeout(pedir, 200);
        }
        entrada.addEventListener("input", escribir);
        entrada.addEventListener("click", function () { if (!abierto()) { escribir(); } });
        entrada.addEventListener("blur", quitar);
        formulario.addEventListener("submit", quitar);
        entrada.addEventListener("keydown", function (evento) {
            if (!abierto()) { return; }
            if (evento.key === "ArrowDown" || evento.key === "ArrowUp") {
                evento.preventDefault();
                moverMarca(evento.key);
            } else if (evento.key === "Enter" && elegida >= 0) {
                evento.preventDefault();
                panel.querySelectorAll("[role=option]")[elegida].click();
            } else if (evento.key === "Escape") {
                evento.preventDefault();   // cierra la lista sin borrar lo escrito
                quitar();
            }
        });
    }

    window.addEventListener("resize", colocar);
    // Con captura: también cuando lo que se desplaza es una tabla o un panel de dentro
    document.addEventListener("scroll", function (evento) { if (panel && evento.target !== panel) { colocar(); } }, true);
    if (window.visualViewport) { window.visualViewport.addEventListener("resize", colocar); }

    preparar(document);
    document.querySelectorAll("form.buscador").forEach(prepararBuscador);
    return { preparar: preparar };
})();
