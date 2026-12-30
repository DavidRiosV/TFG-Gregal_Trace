// Selectores de fecha y de hora propios: los mismos en el ordenador y en el móvil, con los colores de la aplicación.
// Al pulsar el campo se abren; también se puede escribir (fechas: «3/1», «03-01-27», «hoy», «ayer», «mañana»;
// horas: «9», «930», «9:30») o usar las flechas.
// El campo del navegador (<input type="date"> o "time") sigue ahí, escondido, y es lo que se envía.
// Sin JavaScript queda ese mismo campo, que también funciona.
(function () {
    var MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"];
    var DIAS = ["domingo", "lunes", "martes", "miércoles", "jueves", "viernes", "sábado"];
    var ICONOS = {
        fecha: '<rect x="3" y="4" width="18" height="17" rx="2"/><path d="M8 2v4M16 2v4M3 10h18"/>',
        hora: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
        anterior: '<path d="m15 6-6 6 6 6"/>',
        siguiente: '<path d="m9 6 6 6-6 6"/>',
    };
    var abierto = null;   // { nativo, entrada, tipo, panel, fondo, ... } del que está abierto (solo hay uno a la vez)
    var contador = 0;

    function crear(etiqueta, clase, texto) {
        var elemento = document.createElement(etiqueta);
        elemento.className = clase;
        if (texto) { elemento.textContent = texto; }
        return elemento;
    }
    function icono(nombre) {
        return '<svg class="icono" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + ICONOS[nombre] + '</svg>';
    }
    // Los botones del panel no cogen el foco: se queda en el campo, y con él las flechas
    function boton(clase, texto, alPulsar) {
        var elemento = crear("button", clase, texto);
        elemento.type = "button";
        elemento.tabIndex = -1;
        elemento.addEventListener("click", alPulsar);
        return elemento;
    }
    function dos(numero) { return String(numero).padStart(2, "0"); }

    // ---------- Fechas ----------
    // Se trabaja a mediodía: así el cambio de hora de marzo y octubre no se come un día al sumar
    function dia(ano, mes, numero) { return new Date(ano, mes, numero, 12); }
    function hoy() { var ahora = new Date(); return dia(ahora.getFullYear(), ahora.getMonth(), ahora.getDate()); }
    function sumarDias(fecha, dias) { return dia(fecha.getFullYear(), fecha.getMonth(), fecha.getDate() + dias); }
    // Mes arriba o abajo sin saltarse ninguno: del 31 de enero se pasa al 28 de febrero
    function sumarMeses(fecha, meses) {
        var ultimo = dia(fecha.getFullYear(), fecha.getMonth() + meses + 1, 0);
        return dia(ultimo.getFullYear(), ultimo.getMonth(), Math.min(fecha.getDate(), ultimo.getDate()));
    }
    function aISO(fecha) { return fecha.getFullYear() + "-" + dos(fecha.getMonth() + 1) + "-" + dos(fecha.getDate()); }
    function deISO(texto) {
        var partes = /^(\d{4})-(\d\d)-(\d\d)$/.exec(texto);
        return partes ? dia(+partes[1], partes[2] - 1, +partes[3]) : null;
    }

    var FECHA = {
        icono: "fecha",
        ayuda: "dd/mm/aaaa",
        mostrar: function (valor) {
            var fecha = deISO(valor);
            return fecha ? DIAS[fecha.getDay()].slice(0, 3) + " " + dos(fecha.getDate()) + "/" + dos(fecha.getMonth() + 1) + "/" + fecha.getFullYear() : "";
        },
        // Lo escrito a mano, como «2026-12-23»; null si no es una fecha. Sin año, el de ahora
        leer: function (texto) {
            var palabra = texto.trim().toLowerCase();
            var cerca = { ayer: -1, hoy: 0, "mañana": 1, manana: 1 }[palabra];
            if (cerca !== undefined) { return aISO(sumarDias(hoy(), cerca)); }
            var partes = palabra.match(/\d+/g) || [];
            if (partes.length === 1 && /^(\d{4}|\d{6}|\d{8})$/.test(partes[0])) {   // 0301, 030127, 03012027
                partes = [partes[0].slice(0, 2), partes[0].slice(2, 4)].concat(partes[0].slice(4) || []);
            }
            if (partes.length < 2 || partes.length > 3) { return null; }
            var ano = partes.length === 3 ? partes[2] : String(hoy().getFullYear());
            if (ano.length === 2) { ano = "20" + ano; }
            if (ano.length !== 4) { return null; }
            var fecha = dia(+ano, partes[1] - 1, +partes[0]);
            return fecha.getMonth() === partes[1] - 1 && fecha.getDate() === +partes[0] ? aISO(fecha) : null;   // nada de 31 de febrero
        },
        abrir: function () {
            abierto.marcada = deISO(abierto.nativo.value) || hoy();
            abierto.meses = false;
        },
        alEscribir: function (valor) { abierto.marcada = deISO(valor); abierto.meses = false; },
        pintar: function (panel) { (abierto.meses ? pintarMeses : pintarDias)(panel); },
        teclas: function (tecla) {
            var dias = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 }[tecla];
            var meses = { PageUp: -1, PageDown: 1 }[tecla];
            if (!dias && !meses) { return false; }
            abierto.marcada = dias ? sumarDias(abierto.marcada, dias) : sumarMeses(abierto.marcada, meses);
            abierto.meses = false;
            return true;
        },
        intro: function () { return aISO(abierto.marcada); },
    };

    function cabecera(panel, titulo, etiqueta, meses, alPulsar) {
        var fila = crear("div", "selector__cabecera");
        function flecha(nombre, sentido) {
            var elemento = boton("selector__flecha", "", function () { abierto.marcada = sumarMeses(abierto.marcada, sentido * meses); pintar(); });
            elemento.innerHTML = icono(nombre);
            elemento.setAttribute("aria-label", (meses === 12 ? "Año " : "Mes ") + nombre);
            return elemento;
        }
        var centro = boton("selector__mes", titulo, alPulsar);
        centro.setAttribute("aria-label", etiqueta);
        fila.append(flecha("anterior", -1), centro, flecha("siguiente", 1));
        panel.appendChild(fila);
    }

    function pintarDias(panel) {
        var marcada = abierto.marcada, ano = marcada.getFullYear(), mes = marcada.getMonth();
        var puesta = abierto.nativo.value, deHoy = aISO(hoy());
        cabecera(panel, MESES[mes] + " " + ano, MESES[mes] + " de " + ano + ". Elegir otro mes", 1, function () { abierto.meses = true; pintar(); });

        var tabla = crear("div", "selector__dias");
        ["L", "M", "X", "J", "V", "S", "D"].forEach(function (letra) {
            var titulo = crear("span", "selector__semana", letra);
            titulo.setAttribute("aria-hidden", "true");
            tabla.appendChild(titulo);
        });
        // Siempre seis semanas, desde el lunes: el calendario no cambia de alto al pasar de mes
        var primero = dia(ano, mes, 1);
        var desde = sumarDias(primero, -((primero.getDay() + 6) % 7));
        for (var i = 0; i < 42; i++) {
            (function (fecha) {
                var valor = aISO(fecha);
                var celda = boton("selector__dia", String(fecha.getDate()), function () { elegir(valor); });
                celda.setAttribute("aria-label", DIAS[fecha.getDay()] + " " + fecha.getDate() + " de " + MESES[fecha.getMonth()] + " de " + fecha.getFullYear());
                celda.classList.toggle("selector__dia--fuera", fecha.getMonth() !== mes);
                celda.classList.toggle("selector__dia--hoy", valor === deHoy);
                celda.setAttribute("aria-pressed", valor === puesta ? "true" : "false");
                if (valor === aISO(marcada)) { marcar(celda); }
                tabla.appendChild(celda);
            })(sumarDias(desde, i));
        }
        panel.appendChild(tabla);

        var pie = crear("div", "selector__pie");
        [["Ayer", -1], ["Hoy", 0], ["Mañana", 1]].forEach(function (atajo) {
            pie.appendChild(boton("tiempo-rapido", atajo[0], function () { elegir(aISO(sumarDias(hoy(), atajo[1]))); }));
        });
        ponerBorrar(pie);
        panel.appendChild(pie);
    }

    // Al pulsar el nombre del mes: los doce, para ir lejos sin pasar de uno en uno (la próxima ITV)
    function pintarMeses(panel) {
        var ano = abierto.marcada.getFullYear();
        cabecera(panel, String(ano), "Volver al calendario", 12, function () { abierto.meses = false; pintar(); });
        var tabla = crear("div", "selector__meses");
        MESES.forEach(function (nombre, numero) {
            var celda = boton("selector__opcion", nombre, function () {
                abierto.marcada = sumarMeses(abierto.marcada, numero - abierto.marcada.getMonth());
                abierto.meses = false;
                pintar();
            });
            celda.setAttribute("aria-pressed", numero === abierto.marcada.getMonth() ? "true" : "false");
            tabla.appendChild(celda);
        });
        panel.appendChild(tabla);
    }

    // ---------- Horas ----------
    // Dos toques: la hora y los minutos. Al tocar la hora ya queda puesta en punto, y los minutos cierran
    var HORA = {
        icono: "hora",
        ayuda: "--:--",
        mostrar: function (valor) { return valor.slice(0, 5); },
        // Lo escrito a mano, como «09:30»; null si no es una hora
        leer: function (texto) {
            var partes = /^(\d{1,2})(?:\s*[:.,h ]\s*(\d{2})?|(\d{2}))?\s*h?$/.exec(texto.trim().toLowerCase());
            if (!partes) { return null; }
            var hora = +partes[1], minutos = +(partes[2] || partes[3] || 0);
            return hora < 24 && minutos < 60 ? dos(hora) + ":" + dos(minutos) : null;
        },
        abrir: function () { abierto.hora = abierto.nativo.value.slice(0, 5); },
        alEscribir: function (valor) { abierto.hora = valor; },
        pintar: pintarHoras,
        // Izquierda y derecha, una hora; arriba y abajo, un cuarto
        teclas: function (tecla) {
            var minutos = { ArrowLeft: -60, ArrowRight: 60, ArrowUp: -15, ArrowDown: 15 }[tecla];
            if (!minutos) { return false; }
            var partes = abierto.hora.split(":");
            var total = abierto.hora ? (partes[0] * 60 + +partes[1] + minutos + 1440) % 1440 : 540;   // sin hora puesta, las 9:00
            abierto.hora = dos(Math.floor(total / 60)) + ":" + dos(total % 60);
            return true;
        },
        intro: function () { return abierto.hora; },
    };

    function pintarHoras(panel) {
        var hora = abierto.hora.slice(0, 2), minutos = abierto.hora.slice(3);
        function grupo(titulo, clase, valores, puesto, etiqueta, alPulsar) {
            panel.appendChild(crear("p", "selector__semana selector__semana--titulo", titulo));
            var tabla = crear("div", clase);
            valores.forEach(function (valor) {
                var celda = boton("selector__opcion", etiqueta(valor), function () { alPulsar(valor); });
                celda.setAttribute("aria-pressed", valor === puesto ? "true" : "false");
                if (valor < "06" && clase === "selector__horas") { celda.classList.add("selector__opcion--noche"); }
                tabla.appendChild(celda);
            });
            panel.appendChild(tabla);
        }
        var horas = [];
        for (var i = 0; i < 24; i++) { horas.push(dos((i + 6) % 24)); }   // de las 6 de la mañana en adelante; la madrugada, al final
        grupo("Hora", "selector__horas", horas, hora, function (v) { return String(+v); }, function (v) {
            var abiertoAhora = abierto;
            abierto.hora = v + ":" + (minutos || "00");
            poner(abierto.nativo, abierto.hora);
            if (abierto === abiertoAhora) { pintar(); }
        });
        grupo("Minutos", "selector__minutos", ["00", "15", "30", "45"], minutos, function (v) { return ":" + v; }, function (v) {
            elegir((hora || "09") + ":" + v);
        });
        var pie = crear("div", "selector__pie");
        pie.appendChild(boton("tiempo-rapido", "Listo", function () { elegir(abierto.hora); }));
        ponerBorrar(pie);
        panel.appendChild(pie);
    }

    // ---------- El panel: igual para todos los tipos ----------
    function ponerBorrar(pie) {
        if (abierto.nativo.required || !abierto.nativo.value) { return; }
        pie.appendChild(boton("selector__borrar", "Borrar", function () { elegir(""); }));
    }

    function marcar(celda) {
        celda.id = abierto.panel.id + "-marcada";
        celda.classList.add("selector__marcada");
        abierto.entrada.setAttribute("aria-activedescendant", celda.id);
    }

    function pintar() {
        abierto.entrada.removeAttribute("aria-activedescendant");
        abierto.panel.textContent = "";
        if (abierto.titulo) { abierto.panel.appendChild(crear("p", "selector__titulo", abierto.titulo)); }
        abierto.tipo.pintar(abierto.panel);
        colocar();
    }

    // En el ordenador, debajo del campo o, si no cabe, encima. En el móvil va pegado abajo (estilos.css)
    function colocar() {
        if (!abierto) { return; }
        var panel = abierto.panel;
        var caja = (abierto.entrada.closest(".entrada") || abierto.entrada).getBoundingClientRect();
        var alto = window.innerHeight, ancho = document.documentElement.clientWidth;
        var subir = alto - caja.bottom < panel.offsetHeight + 12 && caja.top > alto - caja.bottom;
        var arriba = subir ? caja.top - panel.offsetHeight - 4 : caja.bottom + 4;
        panel.style.left = Math.max(8, Math.min(caja.left, ancho - panel.offsetWidth - 8)) + window.scrollX + "px";
        panel.style.top = Math.max(8 + window.scrollY, arriba + window.scrollY) + "px";
    }

    function abrir(nativo, entrada, tipo) {
        if (abierto && abierto.entrada === entrada) { return; }
        cerrar();
        var etiqueta = entrada.labels[0];
        abierto = { nativo: nativo, entrada: entrada, tipo: tipo, titulo: etiqueta ? etiqueta.textContent.trim() : "",
                    panel: crear("div", "selector"), fondo: crear("div", "selector-fondo") };
        abierto.panel.id = "selector-" + (++contador);
        abierto.panel.setAttribute("role", "dialog");
        abierto.panel.setAttribute("aria-label", abierto.titulo || tipo.ayuda);
        abierto.panel.addEventListener("mousedown", function (evento) { evento.preventDefault(); });   // que el campo no pierda el foco
        abierto.fondo.addEventListener("click", cerrar);   // en el móvil: pulsar fuera cierra, sin tocar lo de debajo
        document.body.append(abierto.fondo, abierto.panel);
        entrada.setAttribute("aria-expanded", "true");
        entrada.setAttribute("aria-controls", abierto.panel.id);
        tipo.abrir();
        pintar();
    }

    function cerrar() {
        if (!abierto) { return; }
        abierto.panel.remove();
        abierto.fondo.remove();
        abierto.entrada.setAttribute("aria-expanded", "false");
        abierto.entrada.removeAttribute("aria-controls");
        abierto.entrada.removeAttribute("aria-activedescendant");
        abierto = null;
    }

    function poner(nativo, valor) {
        if (nativo.value === valor) { nativo.value = valor; return; }   // vuelve a escribirlo bien en el campo
        nativo.value = valor;
        nativo.dispatchEvent(new Event("input", { bubbles: true }));
        nativo.dispatchEvent(new Event("change", { bubbles: true }));
    }
    function elegir(valor) {
        var nativo = abierto.nativo;
        cerrar();
        poner(nativo, valor);
    }

    // ---------- Cada campo: delante se pone el que se ve ----------
    function preparar(nativo, tipo) {
        var caja = crear("span", "selector-campo");
        var entrada = document.createElement("input");
        var escrito = false;
        entrada.type = "text";
        entrada.id = "selector-campo-" + (++contador);   // propio: en una ficha hay varios formularios con el mismo «id_fecha»
        entrada.placeholder = tipo.ayuda;
        entrada.autocomplete = "off";
        entrada.inputMode = "none";   // en el móvil no sale el teclado, que taparía el calendario
        entrada.disabled = nativo.disabled;
        entrada.setAttribute("role", "combobox");
        entrada.setAttribute("aria-haspopup", "dialog");
        entrada.setAttribute("aria-expanded", "false");
        if (nativo.getAttribute("aria-label")) { entrada.setAttribute("aria-label", nativo.getAttribute("aria-label")); }
        var suya = nativo.closest(".campo") && nativo.closest(".campo").querySelector("label");
        (suya ? [suya] : Array.prototype.slice.call(nativo.labels)).forEach(function (etiqueta) { etiqueta.htmlFor = entrada.id; });
        nativo.before(caja);
        caja.append(entrada, nativo);
        caja.insertAdjacentHTML("beforeend", icono(tipo.icono));
        nativo.classList.add("selector-campo__nativo");
        nativo.tabIndex = -1;
        nativo.setAttribute("aria-hidden", "true");
        nativo.addEventListener("focus", function () { entrada.focus(); });   // si falta por rellenar al enviar

        function alDia() { escrito = false; entrada.value = tipo.mostrar(nativo.value); }
        // Cuando otro código de la página le pone un valor, también se ve
        var valor = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value");
        Object.defineProperty(nativo, "value", {
            get: function () { return valor.get.call(nativo); },
            set: function (nuevo) { valor.set.call(nativo, nuevo); alDia(); },
        });
        if (nativo.form) { nativo.form.addEventListener("reset", function () { setTimeout(alDia); }); }
        window.addEventListener("pageshow", alDia);   // al volver atrás, el navegador repone lo que había
        alDia();

        // Lo escrito a mano pasa al campo; si no se entiende, vuelve lo que había
        function aceptar() {
            var texto = entrada.value.trim();
            var leido = texto ? tipo.leer(texto) : nativo.required ? null : "";
            cerrar();
            poner(nativo, leido === null ? nativo.value : leido);
        }
        caja.addEventListener("click", function (evento) {
            if (entrada.disabled) { return; }
            if (evento.target !== entrada) { entrada.focus(); }
            if (!escrito) { entrada.select(); }   // para escribir otra encima sin borrar
            abrir(nativo, entrada, tipo);
        });
        entrada.addEventListener("input", function () {
            escrito = true;
            var leido = tipo.leer(entrada.value);
            abrir(nativo, entrada, tipo);
            if (leido) { tipo.alEscribir(leido); pintar(); }   // el calendario acompaña a lo que se escribe
        });
        entrada.addEventListener("blur", function () {
            if (escrito) { aceptar(); } else if (abierto && abierto.entrada === entrada) { cerrar(); alDia(); }
        });
        entrada.addEventListener("keydown", function (evento) {
            var este = abierto && abierto.entrada === entrada;
            if (evento.key === "Enter" && (este || escrito)) {
                evento.preventDefault();   // elige; el formulario se envía con el siguiente Intro
                if (escrito) { aceptar(); } else { elegir(tipo.intro()); }
            } else if (evento.key === "Escape" && este) {
                evento.preventDefault();
                evento.stopPropagation();
                cerrar();
                alDia();
            } else if (!este && evento.key === "ArrowDown") {
                evento.preventDefault();
                abrir(nativo, entrada, tipo);
            } else if (este && !(escrito && /Left|Right/.test(evento.key)) && tipo.teclas(evento.key)) {
                evento.preventDefault();
                escrito = false;   // manda lo marcado con las flechas
                pintar();
            }
        });
    }

    window.addEventListener("resize", colocar);
    document.addEventListener("scroll", colocar, true);
    document.querySelectorAll("input[type=date]").forEach(function (nativo) { preparar(nativo, FECHA); });
    document.querySelectorAll("input[type=time]").forEach(function (nativo) { preparar(nativo, HORA); });
})();
