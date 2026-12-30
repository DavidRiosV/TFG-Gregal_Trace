// Guardar una casilla sin recargar la página, ventana propia de confirmación y botón «Deshacer».

// ---------- Almacén y Material/Precios: se guarda la casilla y se pasa a la siguiente ----------
// Va por delante de los demás («capture»): si este código no se carga, el formulario se envía como siempre.
document.addEventListener("submit", function (evento) {
    var formulario = evento.target;
    if (!formulario.matches(".stock-form:not(.proveedores-form)") || !window.fetch) { return; }
    evento.preventDefault();
    evento.stopPropagation();
    if (formulario.dataset.guardando) { return; }
    var casilla = formulario.querySelector('input[type="number"]');
    var boton = formulario.querySelector("button");
    var enviado = casilla.value;
    formulario.dataset.guardando = "1";
    // Solo si tarda se ve que está trabajando
    var gira = setTimeout(function () { boton.classList.add("ocupado"); boton.setAttribute("aria-busy", "true"); }, 150);
    function acabar() {
        clearTimeout(gira);
        delete formulario.dataset.guardando;
        boton.classList.remove("ocupado");
        boton.removeAttribute("aria-busy");
    }
    fetch(formulario.action, {
        method: "POST", body: new FormData(formulario), credentials: "same-origin", headers: { "X-Requested-With": "fetch" }
    }).then(function (respuesta) {
        // Sesión caducada: se vuelve a cargar la lista, que pide entrar y después vuelve aquí
        if (respuesta.redirected) { location.reload(); return null; }
        // Cualquier otra página en vez de la respuesta es un error del servidor
        if ((respuesta.headers.get("Content-Type") || "").indexOf("application/json") === -1) {
            acabar();
            avisar("No se ha guardado. Recarga la página y prueba otra vez.", "error");
            return null;
        }
        return respuesta.json();
    }).then(function (datos) {
        if (!datos) { return; }
        acabar();
        if (!datos.ok) { avisar(datos.mensaje, "error"); casilla.focus(); return; }
        // Si mientras tanto se ha escrito otra cosa, se queda escrita y sin guardar
        var cambiada = casilla.value !== enviado;
        formulario.dispatchEvent(new CustomEvent("casilla-guardada", { bubbles: true, detail: { casilla: casilla, datos: datos } }));
        casilla.defaultValue = datos.valor;
        if (!cambiada) { casilla.value = datos.valor; }
        casilla.dispatchEvent(new Event("input", { bubbles: true }));
        avisar(datos.mensaje, "success");
        var fila = formulario.closest("tr");
        if (cambiada) { return; }
        fila.classList.remove("fila-guardada");
        void fila.offsetWidth;   // para que se ilumine otra vez si se guarda dos veces seguidas
        fila.classList.add("fila-guardada");
        boton.classList.add("boton-tabla--hecho");
        setTimeout(function () { boton.classList.remove("boton-tabla--hecho"); }, 1600);
        // A la siguiente, si nadie se ha ido ya a otra casilla. En el móvil no: abriría el teclado en cada guardado
        var aqui = formulario.contains(document.activeElement) || document.activeElement === document.body;
        var siguiente = fila.nextElementSibling && fila.nextElementSibling.querySelector('.stock-form:not(.proveedores-form) input[type="number"]');
        if (aqui && siguiente && window.matchMedia("(min-width: 761px)").matches) { siguiente.focus(); siguiente.select(); }
    }).catch(function () {
        acabar();
        avisar("No se ha guardado: no hay conexión. Lo que has escrito sigue en la casilla.", "error");
    });
}, true);

// Almacén: la etiqueta de unidades y los contadores «Hay» y «No hay» de arriba
document.addEventListener("casilla-guardada", function (evento) {
    var datos = evento.detail.datos;
    if (!("hay" in datos)) { return; }
    var etiqueta = evento.target.closest("tr").querySelector(".stock");
    var habia = etiqueta.classList.contains("stock--hay");
    etiqueta.textContent = datos.texto;
    etiqueta.classList.toggle("stock--hay", datos.hay);
    etiqueta.classList.toggle("stock--no", !datos.hay);
    if (habia === datos.hay) { return; }
    [["si", datos.hay ? 1 : -1], ["no", datos.hay ? -1 : 1]].forEach(function (par) {
        var punto = document.querySelector(".segmentos .punto-stock--" + par[0]);
        var numero = punto && punto.parentNode.querySelector(".segmento__numero");
        if (numero) { numero.textContent = Number(numero.textContent.replace(/\D/g, "")) + par[1]; }
    });
});

// ---------- Confirmar lo que no se puede deshacer, con una ventana de la aplicación ----------
// <button data-confirmar="Qué va a pasar" data-titulo="¿…?" data-si="Texto del botón">
document.addEventListener("click", function (evento) {
    var boton = evento.target.closest("button[data-confirmar]");
    if (!boton || boton.dataset.confirmado) { return; }
    evento.preventDefault();
    evento.stopPropagation();
    var si = boton.dataset.si || "Eliminar";
    var ventana = document.createElement("dialog");
    ventana.className = "confirmar";
    ventana.setAttribute("aria-labelledby", "confirmar-titulo");
    ventana.innerHTML = '<h2 class="confirmar__titulo" id="confirmar-titulo"></h2><p class="confirmar__texto"></p>' +
        '<div class="confirmar__botones"><button type="button" class="boton boton--secundario" autofocus>Cancelar</button><button type="button" class="boton"></button></div>';
    ventana.querySelector("h2").textContent = boton.dataset.titulo || "¿Eliminar?";
    ventana.querySelector("p").textContent = boton.dataset.confirmar;
    var botones = ventana.querySelectorAll("button");
    botones[1].textContent = si;
    if (!boton.dataset.si) { botones[1].classList.add("boton--borrar"); }
    botones[0].addEventListener("click", function () { ventana.close(); });
    botones[1].addEventListener("click", function () {
        ventana.close();
        // Con el mismo botón, para que se envíe también su valor
        boton.dataset.confirmado = "1";
        boton.form.requestSubmit(boton);
        delete boton.dataset.confirmado;
    });
    ventana.addEventListener("click", function (e) { if (e.target === ventana) { ventana.close(); } });
    ventana.addEventListener("close", function () { ventana.remove(); boton.focus(); });
    document.body.appendChild(ventana);
    ventana.showModal();
}, true);

// ---------- Deshacer: se vuelve a la misma pestaña de la ficha en la que se estaba ----------
document.querySelectorAll("[data-deshacer]").forEach(function (formulario) {
    formulario.addEventListener("submit", function () {
        formulario.elements.volver.value = formulario.elements.volver.value.split("#")[0] + location.hash;
    });
});
