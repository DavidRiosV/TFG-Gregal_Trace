// Página «Sin conexión»: apuntar horas con lo que hay guardado en el móvil y ver cuáles faltan por enviar.
// Guardar y enviar lo hace horas_cola.js; las ruedas de horas main.js; el buscador de trabajos, desplegables.js.
(function () {
    function parte(nombre) { return document.querySelector("[data-" + nombre + "]"); }
    var formulario = parte("formulario");
    var trabajo = document.getElementById("trabajo");
    var actual = null;   // lo guardado: usuario, trabajos, puestos y campos

    function crear(etiqueta, clase, texto) {
        var elemento = document.createElement(etiqueta);
        if (clase) { elemento.className = clase; }
        if (texto) { elemento.textContent = texto; }
        return elemento;
    }
    function fechaDeHoy() {
        var hoy = new Date();
        return new Date(hoy.getTime() - hoy.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
    }
    function mensaje(texto, esError) {
        var caja = parte("mensaje");
        caja.textContent = texto;
        caja.classList.toggle("aviso--error", Boolean(esError));
        caja.hidden = !texto;
    }

    // ---------- Formulario ----------
    function pintarTrabajos(trabajos) {
        var elegido = trabajo.value;
        trabajo.textContent = "";
        trabajo.appendChild(new Option("Elige el trabajo…", ""));
        [["Obra", "Obras"], ["Intervención", "Intervenciones"], ["Mantenimiento", "Mantenimientos"], ["Urgencia", "Urgencias"]].forEach(function (tipo) {
            var suyos = trabajos.filter(function (t) { return t.tipo === tipo[0]; });
            if (!suyos.length) { return; }
            var grupo = document.createElement("optgroup");
            grupo.label = tipo[1];
            suyos.forEach(function (t) { grupo.appendChild(new Option(t.nombre + (t.cliente ? " · " + t.cliente : ""), t.id)); });
            trabajo.appendChild(grupo);
        });
        // Si iba a abrir la ficha de un trabajo cuando se quedó sin cobertura, ese ya sale elegido
        var enLaDireccion = location.pathname.match(/^\/proyecto\/(\d+)\//);
        trabajo.value = elegido || (enLaDireccion ? enLaDireccion[1] : "");
        if (trabajo.selectedIndex === -1) { trabajo.value = ""; }
    }

    function pintarOpciones(nombre, opciones, elegirPrimera) {
        var zona = document.querySelector('[data-opciones="' + nombre + '"]');
        var antes = zona.querySelector("input:checked");
        antes = antes ? antes.value : "";
        zona.textContent = "";
        opciones.forEach(function (opcion, i) {
            var etiqueta = crear("label", "familia familia--opcion");
            var boton = document.createElement("input");
            boton.type = "radio"; boton.name = nombre; boton.value = opcion.id;
            boton.checked = antes ? antes === String(opcion.id) : Boolean(elegirPrimera && i === 0);
            etiqueta.appendChild(boton);
            etiqueta.appendChild(document.createTextNode(" " + opcion.nombre));
            zona.appendChild(etiqueta);
        });
    }

    function pintarDatos(datos) {
        actual = datos;
        parte("apuntar").hidden = !datos;
        if (!datos) {
            parte("explicacion").textContent = "Para apuntar horas sin cobertura, entra antes una vez con internet en este móvil.";
            return;
        }
        parte("nombre").textContent = " · " + datos.usuario.nombre;
        pintarTrabajos(datos.trabajos);
        pintarOpciones("material", datos.puestos, true);
        parte("puestos").hidden = datos.puesto_fijo;
        pintarOpciones("campo", datos.campos, false);
        parte("campos").hidden = !datos.campos.length;
        parte("actualizado").textContent = "Lista de trabajos guardada el " + new Date(datos.actualizado).toLocaleString("es-ES", { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" }) + ".";
    }

    function elegido(nombre) { return formulario.querySelector('input[name="' + nombre + '"]:checked'); }
    function textoDe(opcion) { return opcion ? opcion.closest("label").textContent.trim() : ""; }

    formulario.addEventListener("submit", function (evento) {
        evento.preventDefault();
        var puesto = elegido("material"), campo = elegido("campo");
        var cantidad = parseFloat(formulario.elements.cantidad.value) || 0;
        var fecha = formulario.elements.fecha.value;
        var falta = !trabajo.value ? "Elige el trabajo." : !puesto ? "Elige el puesto."
            : actual.campos.length && !campo ? "Elige el campo del trabajo."
            : cantidad <= 0 ? "El tiempo tiene que ser mayor que 0." : !fecha ? "Elige la fecha." : "";
        parte("error").textContent = falta;
        parte("error").hidden = !falta;
        if (falta) { return; }

        var boton = formulario.querySelector("[type=submit]");
        boton.disabled = true;
        HorasCola.apuntar({
            usuario: actual.usuario.id,
            nombre: actual.usuario.nombre,
            proyecto: Number(trabajo.value),
            trabajo: actual.trabajos.find(function (t) { return String(t.id) === trabajo.value; }).nombre,
            material: Number(puesto.value),
            campo: campo ? Number(campo.value) : null,
            detalle: [actual.puesto_fijo ? "" : textoDe(puesto), textoDe(campo)].filter(Boolean).join(" · "),
            cantidad: cantidad.toFixed(2),
            fecha: fecha
        }).then(function () {
            mensaje("Guardado en el móvil: " + HorasCola.horasTexto(cantidad) + ". Se enviará al volver la cobertura.");
            if (campo) { campo.checked = false; }
            return sincronizar();
        }, function () {
            mensaje("No se ha podido guardar en el móvil. Apúntalo en otro sitio y vuelve a intentarlo.", true);
        }).finally(function () { boton.disabled = false; });
    });

    // ---------- Lista de lo apuntado ----------
    var ESTADOS = {
        pendiente: ["Pendiente de enviar", "etiqueta etiqueta--aviso"],
        enviado: ["Enviado", "etiqueta"],
        rechazado: ["No se ha guardado", "etiqueta etiqueta--alerta"]
    };

    function pintarLista() {
        if (!actual) { parte("lista-panel").hidden = true; return Promise.resolve(); }
        return HorasCola.deUsuario(actual.usuario.id).then(function (apuntes) {
            var lista = parte("lista");
            lista.textContent = "";
            parte("lista-panel").hidden = !apuntes.length;
            apuntes.forEach(function (apunte) { lista.appendChild(filaDe(apunte)); });
        });
    }

    function filaDe(apunte) {
        var fila = crear("li", "cola__apunte");
        var texto = crear("div", "cola__texto");
        texto.appendChild(crear("strong", "", apunte.trabajo));
        texto.appendChild(crear("span", "", [HorasCola.horasTexto(apunte.cantidad), apunte.detalle, apunte.fecha.split("-").reverse().join("/")].filter(Boolean).join(" · ")));
        if (apunte.estado === "rechazado") { texto.appendChild(crear("span", "cola__motivo", apunte.motivo)); }
        fila.appendChild(texto);
        fila.appendChild(crear("span", ESTADOS[apunte.estado][1], ESTADOS[apunte.estado][0]));
        if (apunte.estado !== "enviado") {
            var botones = crear("div", "cola__botones");
            if (apunte.estado === "rechazado") {
                botones.appendChild(boton("Volver a enviar", function () { HorasCola.reintentar(apunte).then(sincronizar); }));
            }
            botones.appendChild(boton("Quitar", function () {
                if (confirm("Se borrará este apunte de " + HorasCola.horasTexto(apunte.cantidad) + " sin enviarlo.")) {
                    HorasCola.quitar(apunte.codigo).then(pintarLista);
                }
            }));
            fila.appendChild(botones);
        }
        return fila;
    }

    function boton(texto, alPulsar) {
        var elemento = crear("button", "boton boton--secundario boton--pequeno", texto);
        elemento.type = "button";
        elemento.addEventListener("click", alPulsar);
        return elemento;
    }

    // ---------- Enviar ----------
    // Pinta lo que hay, intenta enviarlo y vuelve a pintar con el resultado
    function sincronizar() {
        if (!HorasCola.disponible) { return Promise.resolve(); }
        return pintarLista().then(HorasCola.enviar).then(function (r) {
            var hayRed = r.estado !== "sin_red";
            parte("titulo").textContent = hayRed ? "Horas sin conexión" : "Sin conexión";
            parte("volver").textContent = hayRed ? "Abrir Gregal Trace" : "Reintentar";
            if (r.enviados) { mensaje(r.enviados === 1 ? "Apunte enviado." : r.enviados + " apuntes enviados."); }
            if (r.estado === "sin_sesion") { mensaje("Ya hay conexión, pero la sesión ha caducado. Pulsa «Abrir Gregal Trace» y entra: lo pendiente se envía solo."); }
            if (hayRed && actual) {
                parte("explicacion").textContent = "Ya hay conexión. Aquí ves las horas que apuntaste sin cobertura.";
            }
            if (r.estado === "ok" || r.estado === "sin_permiso") { return HorasCola.datos().then(pintarDatos); }
        }).then(pintarLista);
    }

    parte("volver").addEventListener("click", function () {
        // La página sale en la dirección que se quería abrir: recargar lleva allí si ya hay red
        if (location.pathname === "/sin-conexion/") { location.href = "/"; } else { location.reload(); }
    });
    window.addEventListener("online", sincronizar);
    document.addEventListener("visibilitychange", function () { if (!document.hidden) { sincronizar(); } });

    // Con mala cobertura el móvil no siempre avisa de que ha vuelto: con la página abierta se prueba cada minuto
    setInterval(function () { if (!document.hidden) { sincronizar(); } }, 60000);

    formulario.elements.fecha.value = fechaDeHoy();
    if (!HorasCola.disponible) {
        pintarDatos(null);
        parte("explicacion").textContent = "No hay cobertura ahora mismo. Vuelve a intentarlo cuando tengas señal.";
        return;
    }
    HorasCola.datos().then(pintarDatos).then(sincronizar);
})();
