// Mostrar u ocultar la contraseña con el botón del ojo.
// Cuando la contraseña se ve, el icono pasa a ojo tachado: pulsarlo la vuelve a ocultar.
document.querySelectorAll("[data-mostrar-contrasena]").forEach(function (boton) {
    boton.addEventListener("click", function () {
        var campo = document.getElementById(boton.dataset.mostrarContrasena);
        var mostrar = campo.type === "password";
        campo.type = mostrar ? "text" : "password";
        boton.classList.toggle("entrada__ojo--visible", mostrar);
        boton.setAttribute("aria-pressed", mostrar ? "true" : "false");
        boton.setAttribute("aria-label", mostrar ? "Ocultar contraseña" : "Mostrar contraseña");
    });
});

// Avisos («Apuntado…», «Proyecto creado»...): se cierran solos a los 4 segundos.
// Si el ratón está encima, esperan; la X los cierra al momento.
document.querySelectorAll(".avisos .aviso").forEach(function (aviso) {
    var cerrar = document.createElement("button");
    cerrar.type = "button";
    cerrar.className = "aviso__cerrar";
    cerrar.setAttribute("aria-label", "Cerrar aviso");
    cerrar.textContent = "×";
    aviso.appendChild(cerrar);

    var temporizador;
    function ocultar() {
        aviso.classList.add("aviso--saliendo");
        setTimeout(function () { aviso.remove(); }, 300);
    }
    function programar() {
        temporizador = setTimeout(ocultar, 4000);
    }
    cerrar.addEventListener("click", ocultar);
    aviso.addEventListener("mouseenter", function () { clearTimeout(temporizador); });
    aviso.addEventListener("mouseleave", programar);
    programar();
});

// Al elegir un material de la lista, se escribe su unidad junto a la cantidad (m, ud, kg...)
document.querySelectorAll("[data-opciones-material]").forEach(function (formulario) {
    var unidad = formulario.querySelector("[data-unidad-cantidad]");
    function poner() {
        var elegido = formulario.querySelector("input[name=material]:checked");
        unidad.textContent = elegido ? elegido.dataset.unidad : "";
    }
    formulario.addEventListener("change", poner);
    poner();
});

// Pestañas de la ficha del proyecto: Horas, Material, Apuntes, Notas, Albaranes y Citas.
// Sin JavaScript se ven todos los apartados seguidos; con él, solo el elegido.
document.querySelectorAll("[data-pestanas]").forEach(function (bloque) {
    var botones = bloque.querySelectorAll("[data-pestana]");
    bloque.classList.add("pestanas-proyecto--activas");

    function abrir(nombre) {
        botones.forEach(function (boton) {
            var elegida = boton.dataset.pestana === nombre;
            boton.classList.toggle("pestana-proyecto--activa", elegida);
            document.getElementById(boton.dataset.pestana).hidden = !elegida;
        });
    }

    botones.forEach(function (boton) {
        boton.addEventListener("click", function (evento) {
            evento.preventDefault();
            abrir(boton.dataset.pestana);
        });
    });

    // Al cargar: la de la dirección (Django vuelve a #notas tras guardar una nota),
    // la que pide la vista si un formulario tiene errores o, si no, la primera
    var inicial = location.hash.slice(1) || bloque.dataset.pestanaInicial;
    if (!bloque.querySelector('[data-pestana="' + inicial + '"]')) {
        inicial = botones[0].dataset.pestana;
    }
    abrir(inicial);
});

// ---------- Buscador global: Ctrl+K (o Cmd+K) y el botón «Buscar» ----------
(function () {
    var cuadro = document.querySelector("[data-buscador]");
    if (!cuadro || typeof cuadro.showModal !== "function") { return; }
    var entrada = cuadro.querySelector("[data-buscador-texto]");
    var lista = cuadro.querySelector("[data-buscador-resultados]");
    var espera = null;
    var elegido = -1;

    function abrir() {
        cuadro.showModal();
        entrada.select();
    }
    function enlaces() { return lista.querySelectorAll("a"); }
    function marcar(indice) {
        var todos = enlaces();
        if (!todos.length) { return; }
        elegido = (indice + todos.length) % todos.length;
        todos.forEach(function (enlace, i) { enlace.classList.toggle("buscador-global__resultado--elegido", i === elegido); });
        todos[elegido].scrollIntoView({ block: "nearest" });
    }
    function mensaje(texto) {
        lista.innerHTML = "";
        var p = document.createElement("p");
        p.className = "buscador-global__vacio";
        p.textContent = texto;
        lista.appendChild(p);
    }
    function pintar(resultados) {
        if (!resultados.length) { mensaje("No hay nada que coincida."); return; }
        lista.innerHTML = "";
        var grupoActual = "";
        resultados.forEach(function (r) {
            if (r.grupo !== grupoActual) {
                grupoActual = r.grupo;
                var titulo = document.createElement("p");
                titulo.className = "buscador-global__grupo";
                titulo.textContent = r.grupo;
                lista.appendChild(titulo);
            }
            var enlace = document.createElement("a");
            enlace.className = "buscador-global__resultado";
            enlace.href = r.url;
            var nombre = document.createElement("strong");
            nombre.textContent = r.titulo;
            var detalle = document.createElement("span");
            detalle.textContent = r.detalle;
            enlace.appendChild(nombre);
            enlace.appendChild(detalle);
            lista.appendChild(enlace);
        });
        marcar(0);
    }
    function buscar() {
        var texto = entrada.value.trim();
        elegido = -1;
        if (texto.length < 2) { mensaje("Escribe al menos dos letras."); return; }
        fetch(cuadro.dataset.url + "?q=" + encodeURIComponent(texto), { headers: { "Accept": "application/json" } })
            .then(function (respuesta) { return respuesta.json(); })
            .then(function (datos) { if (entrada.value.trim() === texto) { pintar(datos.resultados); } })
            .catch(function () { mensaje("No se ha podido buscar. Revisa la conexión."); });
    }

    entrada.addEventListener("input", function () {
        clearTimeout(espera);
        espera = setTimeout(buscar, 200);
    });
    entrada.addEventListener("keydown", function (evento) {
        if (evento.key === "ArrowDown") { evento.preventDefault(); marcar(elegido + 1); }
        if (evento.key === "ArrowUp") { evento.preventDefault(); marcar(elegido - 1); }
        if (evento.key === "Enter") {
            var todos = enlaces();
            if (todos[elegido]) { evento.preventDefault(); location.href = todos[elegido].href; }
        }
    });
    // Pulsar fuera del cuadro lo cierra
    cuadro.addEventListener("click", function (evento) { if (evento.target === cuadro) { cuadro.close(); } });
    document.querySelectorAll("[data-abrir-buscador]").forEach(function (boton) { boton.addEventListener("click", abrir); });
    document.addEventListener("keydown", function (evento) {
        if ((evento.ctrlKey || evento.metaKey) && evento.key.toLowerCase() === "k") {
            evento.preventDefault();
            if (cuadro.open) { cuadro.close(); } else { abrir(); }
        }
    });
})();

// ---------- Menús desplegables («Más acciones» y el del usuario): se cierran al pulsar fuera ----------
document.addEventListener("click", function (evento) {
    document.querySelectorAll("details.mas-acciones[open], details.usuario-menu[open], details.pestana-grupo[open]").forEach(function (menu) {
        if (!menu.contains(evento.target)) { menu.open = false; }
    });
});

// Barra inferior del móvil (Oficina): al abrir un grupo se cierran los demás
document.querySelectorAll("details.pestana-grupo").forEach(function (grupo) {
    grupo.addEventListener("toggle", function () {
        if (!grupo.open) { return; }
        document.querySelectorAll("details.pestana-grupo[open]").forEach(function (otro) {
            if (otro !== grupo) { otro.open = false; }
        });
    });
});
