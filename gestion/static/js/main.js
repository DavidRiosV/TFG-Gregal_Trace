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

// Avisos («Apuntado…», «Proyecto creado»...): se cierran solos a los 4 segundos; los de «Deshacer», a los 10.
// Si el ratón está encima, esperan; la X los cierra al momento.
function prepararAviso(aviso) {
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
        temporizador = setTimeout(ocultar, aviso.querySelector("[data-deshacer]") ? 10000 : 4000);
    }
    cerrar.addEventListener("click", ocultar);
    aviso.addEventListener("mouseenter", function () { clearTimeout(temporizador); });
    aviso.addEventListener("mouseleave", programar);
    programar();
}
document.querySelectorAll(".avisos .aviso").forEach(prepararAviso);

// Aviso nuevo sin recargar la página (acciones.js). Solo queda a la vista el último
function avisar(texto, tipo) {
    var lista = document.querySelector(".avisos");
    if (!lista) {
        lista = document.createElement("ul");
        lista.className = "avisos";
        document.getElementById("contenido").prepend(lista);
    }
    lista.querySelectorAll("[data-avisado]").forEach(function (otro) { otro.remove(); });
    var aviso = document.createElement("li");
    aviso.className = "aviso aviso--" + tipo;
    aviso.setAttribute("role", tipo === "error" ? "alert" : "status");
    aviso.dataset.avisado = "1";
    aviso.textContent = texto;
    lista.appendChild(aviso);
    prepararAviso(aviso);
}

// ---------------------------------------------------------------------------
// Selector deslizable de horas y minutos.
// Apartado «Horas de trabajo»: dos ruedas, horas de 0 a 24 y minutos 00, 15, 30 y 45.
// Lo elegido se escribe en el campo «cantidad» en horas con decimales (2 h 30 min = 2.50),
// que es lo que guarda Django.
// ---------------------------------------------------------------------------
var ALTO_OPCION = 40; // alto en píxeles de cada número de la rueda (igual que en el CSS)

function crearRueda(rueda, valores, alCambiar) {
    var elegido = 0;
    var espera = null;

    valores.forEach(function (valor, indice) {
        var opcion = document.createElement("div");
        opcion.className = "reloj__opcion";
        opcion.setAttribute("role", "option");
        opcion.textContent = valor < 10 && valores.length < 10 ? "0" + valor : valor;
        // Al pulsar un número, la rueda se desliza hasta él
        opcion.addEventListener("click", function () { elegir(indice, true); });
        rueda.appendChild(opcion);
    });

    function marcar(indice) {
        elegido = Math.max(0, Math.min(valores.length - 1, indice));
        rueda.querySelectorAll(".reloj__opcion").forEach(function (opcion, i) {
            opcion.classList.toggle("reloj__opcion--elegida", i === elegido);
            opcion.setAttribute("aria-selected", i === elegido ? "true" : "false");
        });
    }

    function elegir(indice, suave) {
        marcar(indice);
        rueda.scrollTo({ top: elegido * ALTO_OPCION, behavior: suave ? "smooth" : "auto" });
        alCambiar();
    }

    // Al deslizar con el dedo o la rueda del ratón: cuando se para, se queda con el número del centro
    rueda.addEventListener("scroll", function () {
        clearTimeout(espera);
        espera = setTimeout(function () {
            var indice = Math.round(rueda.scrollTop / ALTO_OPCION);
            if (indice !== elegido) {
                marcar(indice);
                alCambiar();
            }
        }, 90);
    });

    // Con el teclado: flechas arriba y abajo
    rueda.addEventListener("keydown", function (evento) {
        if (evento.key === "ArrowDown") { evento.preventDefault(); elegir(elegido + 1, true); }
        if (evento.key === "ArrowUp") { evento.preventDefault(); elegir(elegido - 1, true); }
    });

    return {
        valor: function () { return valores[elegido]; },
        elegir: elegir
    };
}

// Cada selector de horas de la página: escribe en el campo oculto «cantidad» del mismo formulario
document.querySelectorAll("[data-reloj]").forEach(function (reloj) {
    var cantidad = reloj.closest("form").querySelector("input[name=cantidad]");
    var listaHoras = [];
    for (var h = 0; h <= 24; h++) { listaHoras.push(h); }
    var listaMinutos = [0, 15, 30, 45];

    var horas = crearRueda(reloj.querySelector("[data-reloj-horas]"), listaHoras, escribir);
    var minutos = crearRueda(reloj.querySelector("[data-reloj-minutos]"), listaMinutos, escribir);

    function escribir() {
        var h = horas.valor();
        var m = minutos.valor();
        // Como mucho 24 h justas
        if (h === 24 && m !== 0) { minutos.elegir(0, true); m = 0; }
        cantidad.value = (h + m / 60).toFixed(2);
    }

    // Botones de tiempos habituales (½ h, 1 h, 4 h, 8 h...): mueven las ruedas
    reloj.closest(".campo").querySelectorAll("[data-tiempo]").forEach(function (boton) {
        boton.addEventListener("click", function () {
            var tiempo = parseFloat(boton.dataset.tiempo);
            horas.elegir(Math.floor(tiempo), true);
            minutos.elegir(Math.round((tiempo - Math.floor(tiempo)) * 4), true);
            escribir();
        });
    });

    // Coloca las ruedas en lo que ya hubiera (1 h al empezar, o el valor al editar)
    var valor = parseFloat(String(cantidad.value).replace(",", ".")) || 1;
    var horaInicial = Math.min(24, Math.floor(valor));
    horas.elegir(horaInicial, false);
    minutos.elegir(Math.round((valor - horaInicial) * 4) % 4, false);
    escribir();
});

// Al elegir un material de la lista, se escribe su unidad junto a la cantidad (m, ud, kg...)
document.querySelectorAll("[data-opciones-material]").forEach(function (formulario) {
    var unidad = formulario.querySelector("[data-unidad-cantidad]");
    var almacen = formulario.querySelector("[data-casilla-almacen]");
    function poner() {
        var elegido = formulario.querySelector("input[name=material]:checked");
        unidad.textContent = elegido ? elegido.dataset.unidad : "";
        // «Sale del almacén»: cuánto queda del elegido; si no queda, no se puede marcar
        if (!almacen) { return; }
        var casilla = almacen.querySelector("input");
        var queda = elegido ? elegido.dataset.stock : "";
        casilla.disabled = !queda;
        if (elegido && !queda) { casilla.checked = false; }
        almacen.classList.toggle("casilla--apagada", !queda);
        almacen.querySelector("[data-almacen-queda]").textContent = !elegido ? "Elige antes el material."
            : queda ? "Hay " + queda + ". Lo que apuntes se descuenta." : "No queda de este material en el almacén.";
    }
    formulario.addEventListener("change", poner);
    poner();
});

// En el móvil los botones de familia y tipo van en una fila que se desliza:
// se coloca la fila para que se vea el botón elegido.
document.querySelectorAll(".familias, .segmentos--desliza").forEach(function (fila) {
    var activo = fila.querySelector(".familia--activa, .segmento--activo");
    if (activo && fila.scrollWidth > fila.clientWidth) {
        fila.scrollLeft = activo.offsetLeft - fila.offsetLeft - 16;
    }
});

// Desplegables de familia, tipo y orden (Precios, Almacén y Tipos): al elegir se actualiza la lista.
// Al cambiar de familia se quita el tipo, que era de la otra.
document.querySelectorAll("select[data-filtro]").forEach(function (lista) {
    lista.addEventListener("change", function () {
        var tipo = lista.form.elements.tipo;
        if (lista.name === "categoria" && tipo) { tipo.value = ""; }
        // Comparar proveedores: el material elegido era de la otra familia o tipo
        var material = lista.form.elements.material;
        if (lista.name !== "material" && material) { material.value = ""; }
        lista.form.submit();
    });
});

// Pestañas de abajo en el detalle del proyecto: Apuntes, Notas y Albaranes.
// Sin JavaScript se ven las tres seguidas; con él, solo la elegida. La elegida se guarda
// en la dirección (#notas) para que al recargar o volver de guardar siga abierta.
document.querySelectorAll("[data-pestanas]").forEach(function (bloque) {
    var botones = bloque.querySelectorAll("[data-pestana]");
    var nombres = Array.prototype.map.call(botones, function (b) { return b.dataset.pestana; });
    bloque.classList.add("pestanas-proyecto--activas");

    function abrir(nombre, moverPantalla) {
        botones.forEach(function (boton) {
            var elegida = boton.dataset.pestana === nombre;
            boton.classList.toggle("pestana-proyecto--activa", elegida);
            boton.setAttribute("aria-selected", elegida ? "true" : "false");
            document.getElementById(boton.dataset.pestana).hidden = !elegida;
        });
        if (moverPantalla) {
            bloque.scrollIntoView({ block: "start" });
        }
    }

    botones.forEach(function (boton) {
        boton.addEventListener("click", function (evento) {
            evento.preventDefault();
            abrir(boton.dataset.pestana, false);
            history.replaceState(null, "", "#" + boton.dataset.pestana);
        });
    });

    // Pestaña inicial: la de la dirección (#albaranes), la que manda Django si hay errores, o Apuntes
    var desdeDireccion = location.hash.slice(1);
    if (nombres.indexOf(desdeDireccion) !== -1) {
        abrir(desdeDireccion, true);
    } else {
        // Solo se baja hasta las pestañas si se vuelve de enviar un formulario con errores
        abrir(nombres.indexOf(bloque.dataset.pestanaInicial) !== -1 ? bloque.dataset.pestanaInicial : nombres[0],
              bloque.dataset.mover === "1");
    }

    // Enlaces de la cabecera que llevan a una pestaña (p. ej. «Próxima cita»)
    document.querySelectorAll("[data-ir-pestana]").forEach(function (enlace) {
        enlace.addEventListener("click", function (evento) {
            if (nombres.indexOf(enlace.dataset.irPestana) === -1) { return; }
            evento.preventDefault();
            abrir(enlace.dataset.irPestana, true);
            history.replaceState(null, "", "#" + enlace.dataset.irPestana);
        });
    });
});

// Subir albaranes: muestra los archivos elegidos (uno o varios) y deja soltarlos arrastrándolos encima
document.querySelectorAll("[data-zona-pdf]").forEach(function (zona) {
    var entrada = zona.querySelector("input[type=file]");
    var texto = zona.querySelector("[data-zona-pdf-nombre]");
    var textoSiempre = texto.textContent;
    var textoInicial = textoSiempre;
    var demasiado = false;
    var enviar = entrada.form.querySelector("[data-zona-pdf-enviar]");
    var formatos = zona.querySelector("[data-zona-pdf-formatos]");
    var formatosInicial = formatos && formatos.innerHTML;
    var acepta = entrada.accept;

    // Los informes solo pueden ser PDF: el selector de archivos no ofrece fotos
    function segunTipo() {
        var tipo = entrada.form.querySelector("input[name=tipo]:checked");
        var informe = Boolean(tipo) && tipo.value === "INF";
        entrada.accept = informe ? "application/pdf,.pdf" : acepta;
        if (formatos) { formatos.innerHTML = informe ? "Solo PDF, hasta 10 MB cada uno" : formatosInicial; }
        textoInicial = informe ? "Elige uno o varios PDF" : textoSiempre;
        mostrar();
    }

    function mostrar() {
        var archivos = Array.prototype.slice.call(entrada.files);
        var megas = archivos.reduce(function (suma, a) { return suma + a.size; }, 0) / 1048576;
        // Cloudflare no deja pasar envíos de más de 100 MB: se avisa antes de intentarlo
        demasiado = archivos.length > 20 || megas > 95;
        if (demasiado) {
            texto.textContent = "Máximo 20 archivos y 95 MB";
        } else if (archivos.length > 1) {
            texto.textContent = archivos.length + " archivos: " + archivos.map(function (a) { return a.name; }).join(", ");
        } else {
            texto.textContent = archivos.length ? archivos[0].name : textoInicial;
        }
        zona.classList.toggle("zona-pdf--elegido", archivos.length > 0);
        zona.classList.toggle("zona-pdf--error", demasiado);
        // En gris mientras no haya nada que subir
        if (enviar) { enviar.disabled = !archivos.length || demasiado; }
    }
    entrada.form.addEventListener("submit", function (evento) {
        if (demasiado) { evento.preventDefault(); }
    });
    entrada.addEventListener("change", mostrar);
    entrada.form.querySelectorAll("input[name=tipo]").forEach(function (opcion) { opcion.addEventListener("change", segunTipo); });
    segunTipo();
    // Al volver con «Atrás» el navegador puede haber conservado o quitado el archivo
    window.addEventListener("pageshow", segunTipo);

    ["dragenter", "dragover"].forEach(function (tipo) {
        zona.addEventListener(tipo, function (evento) {
            evento.preventDefault();
            zona.classList.add("zona-pdf--encima");
        });
    });
    ["dragleave", "drop"].forEach(function (tipo) {
        zona.addEventListener(tipo, function () { zona.classList.remove("zona-pdf--encima"); });
    });
    zona.addEventListener("drop", function (evento) {
        evento.preventDefault();
        if (evento.dataTransfer.files.length) {
            entrada.files = evento.dataTransfer.files;
            mostrar();
        }
    });
});

// Horas: varias líneas en el mismo apunte (Oficial · Electricidad 4 h + Peón · Fontanería 6 h).
// «Añadir a la lista» guarda lo elegido como una línea con campos ocultos linea_material,
// linea_campo y linea_cantidad; la vista las lee con request.POST.getlist(). Si la lista está
// vacía, se apunta solo lo elegido, como siempre.
document.querySelectorAll("[data-lineas-horas]").forEach(function (zona) {
    var formulario = zona.closest("form");
    var lista = zona.querySelector("[data-lineas-lista]");
    var ayuda = zona.querySelector("[data-lineas-ayuda]");
    var enviar = formulario.querySelector("[data-lineas-enviar]");
    var textoAyuda = ayuda.textContent;
    zona.hidden = false;

    function elegido(nombre) { return formulario.querySelector("input[name=" + nombre + "]:checked"); }
    function nombreDe(opcion) { return opcion ? opcion.closest("label").textContent.trim() : ""; }
    function horasTexto(valor) {
        var minutos = Math.round(valor * 60);
        var h = Math.floor(minutos / 60), m = minutos % 60;
        if (h && m) { return h + " h " + m + " min"; }
        return m ? m + " min" : h + " h";
    }
    function oculto(nombre, valor) {
        var campo = document.createElement("input");
        campo.type = "hidden"; campo.name = nombre; campo.value = valor;
        return campo;
    }
    function actualizar() {
        var n = lista.children.length;
        enviar.textContent = n ? "Apuntar " + n + (n === 1 ? " línea" : " líneas") : "Apuntar horas";
        zona.classList.toggle("lineas-horas--con-lineas", n > 0);
    }

    zona.querySelector("[data-lineas-anadir]").addEventListener("click", function () {
        // Oficiales y peones: el puesto va en un campo oculto (el de su rol)
        var puestoFijo = formulario.querySelector("[data-puesto-fijo]");
        var puesto = puestoFijo ? formulario.querySelector("input[type=hidden][name=material]") : elegido("material");
        var campo = elegido("campo");
        var hayCampos = formulario.querySelector("input[name=campo]") !== null;
        var cantidad = parseFloat(formulario.querySelector("input[name=cantidad]").value) || 0;
        if (!puesto || (hayCampos && !campo) || cantidad <= 0) {
            ayuda.textContent = "Elige puesto" + (hayCampos ? ", campo" : "") + " y un tiempo mayor que 0 antes de añadir.";
            ayuda.classList.add("lineas-horas__ayuda--error");
            return;
        }
        ayuda.textContent = textoAyuda;
        ayuda.classList.remove("lineas-horas__ayuda--error");

        var linea = document.createElement("li");
        linea.className = "linea-horas";
        var texto = document.createElement("span");
        texto.className = "linea-horas__texto";
        var titulo = document.createElement("strong");
        // Con el puesto fijo solo se enseña el campo (el puesto no lo ve el empleado)
        titulo.textContent = puestoFijo ? (campo ? nombreDe(campo) : "Horas") : nombreDe(puesto) + (campo ? " · " + nombreDe(campo) : "");
        texto.appendChild(titulo);
        texto.appendChild(document.createTextNode(horasTexto(cantidad)));
        var quitar = document.createElement("button");
        quitar.type = "button";
        quitar.className = "linea-horas__quitar";
        quitar.setAttribute("aria-label", "Quitar " + titulo.textContent + " de la lista");
        quitar.textContent = "×";
        quitar.addEventListener("click", function () { linea.remove(); actualizar(); });

        linea.appendChild(texto);
        linea.appendChild(quitar);
        linea.appendChild(oculto("linea_material", puesto.value));
        linea.appendChild(oculto("linea_campo", campo ? campo.value : ""));
        linea.appendChild(oculto("linea_cantidad", cantidad.toFixed(2)));
        lista.appendChild(linea);
        actualizar();
    });
});

// Botón de modo claro / oscuro (menú lateral y barra del móvil). La elección se guarda en este
// navegador; mientras no se toque, se sigue el modo del sistema (script en principal.html).
(function () {
    var raiz = document.documentElement;
    var botones = document.querySelectorAll("[data-cambiar-tema]");
    var barra = document.querySelector('meta[name="theme-color"]');

    function poner(tema) {
        raiz.dataset.tema = tema;
        var oscuro = tema === "oscuro";
        botones.forEach(function (boton) {
            boton.setAttribute("aria-label", oscuro ? "Activar modo claro" : "Activar modo oscuro");
            boton.title = oscuro ? "Modo claro" : "Modo oscuro";
            boton.setAttribute("aria-pressed", oscuro ? "true" : "false");
            var texto = boton.querySelector("[data-texto-tema]");
            if (texto) { texto.textContent = oscuro ? "Modo claro" : "Modo oscuro"; }
        });
        if (barra) { barra.content = oscuro ? "#0F1C0A" : "#1E3B14"; }
    }

    botones.forEach(function (boton) {
        boton.addEventListener("click", function () {
            var nuevo = raiz.dataset.tema === "oscuro" ? "claro" : "oscuro";
            try { localStorage.setItem("tema", nuevo); } catch (e) {}
            poner(nuevo);
        });
    });

    // Si nunca se ha pulsado el botón, sigue los cambios del sistema
    var sistema = window.matchMedia("(prefers-color-scheme: dark)");
    sistema.addEventListener("change", function (evento) {
        var guardado = null;
        try { guardado = localStorage.getItem("tema"); } catch (e) {}
        if (!guardado) { poner(evento.matches ? "oscuro" : "claro"); }
    });

    poner(raiz.dataset.tema === "oscuro" ? "oscuro" : "claro");
})();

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

// App instalable: registra el service worker (/sw.js). Si el navegador no lo admite, no pasa nada.
if ("serviceWorker" in navigator) {
    window.addEventListener("load", function () {
        navigator.serviceWorker.register("/sw.js");
    });
}

// Nuevo o editar material: en «Tipo» solo salen los tipos de la familia elegida.
// (El servidor también lo comprueba; esto evita tener que enviar para ver el error.)
(function () {
    var datos = document.getElementById("familia-de-tipo");
    var familia = document.getElementById("id_categoria");
    var tipo = document.getElementById("id_tipo");
    if (!datos || !familia || !tipo) { return; }
    var familiaDe = JSON.parse(datos.textContent);
    function filtrar() {
        Array.prototype.forEach.call(tipo.options, function (opcion) {
            if (!opcion.value) { return; }   // «Sin tipo» siempre se ve
            var suya = String(familiaDe[opcion.value]) === familia.value;
            opcion.hidden = !suya;
            opcion.disabled = !suya;
            if (!suya && opcion.selected) { tipo.value = ""; }
        });
    }
    familia.addEventListener("change", filtrar);
    filtrar();
})();

// ---------- Horas sin cobertura (horas_cola.js) ----------
// En todas las páginas: envía lo que quedó pendiente y avisa. En la ficha del trabajo: si al apuntar horas
// no hay red, se guardan en el móvil en vez de perderse.
(function () {
    if (typeof HorasCola === "undefined" || !HorasCola.disponible) { return; }
    var usuario = Number(document.body.dataset.horasUsuario) || null;   // solo si ha entrado y puede apuntar
    var enAcceso = document.body.classList.contains("pagina-acceso");
    if (!usuario && !enAcceso) { return; }

    // Franja encima del contenido con los pendientes, los rechazados o lo que se acaba de enviar
    function franja(texto, enlace, clase) {
        var vieja = document.querySelector("[data-horas-franja]");
        if (vieja) { vieja.remove(); }
        if (!texto) { return; }
        var nueva = document.createElement("div");
        nueva.className = "aviso horas-franja" + (clase ? " " + clase : "");
        nueva.setAttribute("role", "status");
        nueva.dataset.horasFranja = "";
        nueva.appendChild(document.createTextNode(texto + " "));
        if (enlace) {
            var a = document.createElement("a");
            a.href = "/sin-conexion/";
            a.textContent = "Ver";
            nueva.appendChild(a);
        }
        var zona = enAcceso ? document.querySelector(".acceso__formulario") : document.getElementById("contenido");
        zona.insertBefore(nueva, zona.firstChild);
    }
    function cuantos(n) { return n === 1 ? "1 apunte de horas" : n + " apuntes de horas"; }

    function avisar(enviados) {
        return HorasCola.todos().then(function (lista) {
            var pendientes = lista.filter(function (a) { return a.estado === "pendiente"; });
            if (enAcceso) {
                // En la página de entrar: de quién son, por si el móvil lo usan varios
                var nombres = pendientes.map(function (a) { return a.nombre; }).filter(function (n, i, todos) { return todos.indexOf(n) === i; });
                franja(pendientes.length ? "Hay " + cuantos(pendientes.length) + " sin enviar de " + nombres.join(" y ") + ". Se envía al entrar con su usuario." : "", false, "aviso--info");
                return;
            }
            var mios = pendientes.filter(function (a) { return a.usuario === usuario; });
            var rechazados = lista.filter(function (a) { return a.usuario === usuario && a.estado === "rechazado"; });
            if (rechazados.length) { franja("No se ha podido guardar " + cuantos(rechazados.length) + " de los que hiciste sin cobertura.", true, "aviso--error"); }
            else if (mios.length) { franja(cuantos(mios.length) + " sin enviar. Se enviará al volver la cobertura.", true, "aviso--info"); }
            else if (enviados) { franja("Enviado: " + cuantos(enviados) + " que hiciste sin cobertura.", true); }
        });
    }

    if (enAcceso) { avisar(0).catch(function () {}); return; }

    function sincronizar() {
        HorasCola.enviar().then(function (r) { return avisar(r.enviados); }).catch(function () {});
    }
    sincronizar();
    window.addEventListener("online", sincronizar);

    // Al cerrar sesión se olvida la lista de trabajos (el móvil puede ser de varios).
    // Los apuntes pendientes se quedan hasta que entre su dueño
    document.querySelectorAll('form[action$="/logout/"]').forEach(function (formulario) {
        formulario.addEventListener("submit", function (evento) {
            evento.preventDefault();
            HorasCola.olvidarDatos().catch(function () {}).then(function () { formulario.submit(); });
        });
    });

    // Ficha del trabajo: antes de enviar las horas se comprueba que hay red de verdad
    var formulario = document.querySelector("form[data-horas-proyecto]");
    if (!formulario) { return; }
    var boton = formulario.querySelector("[data-lineas-enviar]");
    window.addEventListener("pageshow", function () { boton.disabled = false; });
    formulario.addEventListener("submit", function (evento) {
        evento.preventDefault();
        if (boton.disabled) { return; }
        boton.disabled = true;
        (navigator.onLine ? HorasCola.actualizar(6) : Promise.resolve({ estado: "sin_red" })).then(function (r) {
            if (r.estado !== "sin_red") { formulario.submit(); return; }
            return guardarEnElMovil();
        }).catch(function () {
            // Si el móvil no deja guardar nada, se envía como siempre
            formulario.submit();
        });
    });

    function guardarEnElMovil() {
        var datos = new FormData(formulario);
        var campos = formulario.querySelectorAll("input[name=campo]");
        var materiales = datos.getAll("linea_material");
        var lineas = materiales.map(function (material, i) {
            return { material: material, campo: datos.getAll("linea_campo")[i], cantidad: datos.getAll("linea_cantidad")[i] };
        });
        if (!lineas.length) { lineas = [{ material: datos.get("material"), campo: datos.get("campo"), cantidad: datos.get("cantidad") }]; }
        var valido = datos.get("fecha") && lineas.every(function (l) { return l.material && (l.campo || !campos.length) && parseFloat(l.cantidad) > 0; });
        if (!valido) {
            boton.disabled = false;
            franja("Elige el campo, un tiempo mayor que 0 y la fecha.", false, "aviso--error");
            window.scrollTo(0, 0);
            return;
        }
        function nombreDe(nombre, valor) {
            var opcion = formulario.querySelector('input[type=radio][name="' + nombre + '"][value="' + valor + '"]');
            return opcion ? opcion.closest("label").textContent.trim() : "";
        }
        return lineas.reduce(function (anterior, linea) {
            return anterior.then(function () {
                return HorasCola.apuntar({
                    usuario: usuario,
                    nombre: document.body.dataset.horasNombre,
                    proyecto: Number(formulario.dataset.horasProyecto),
                    trabajo: formulario.dataset.horasTrabajo,
                    material: Number(linea.material),
                    campo: linea.campo ? Number(linea.campo) : null,
                    detalle: [nombreDe("material", linea.material), nombreDe("campo", linea.campo)].filter(Boolean).join(" · "),
                    cantidad: linea.cantidad,
                    fecha: datos.get("fecha")
                });
            });
        }, Promise.resolve()).then(function () {
            formulario.querySelectorAll(".linea-horas__quitar").forEach(function (quitar) { quitar.click(); });
            boton.disabled = false;
            franja("No hay cobertura. Tus horas están guardadas en el móvil y se enviarán solas al volver.", true, "aviso--info");
            window.scrollTo(0, 0);
        });
    }
})();

// Subcontratas: con «Precio por unidad» se piden unidades y precio en vez del importe, y se ve el total
document.querySelectorAll("[data-unidades]").forEach(function (zona) {
    var formulario = zona.closest("form");
    var casilla = formulario.querySelector('[name="por_unidades"]');
    var importe = formulario.querySelector("[data-importe-total]");
    var total = zona.querySelector("[data-unidades-total]");
    function pintar() {
        zona.style.display = casilla.checked ? "" : "none";
        importe.style.display = casilla.checked ? "none" : "";
        var cuenta = Number(formulario.elements.unidades.value) * Number(formulario.elements.precio_unidad.value);
        total.textContent = cuenta > 0 ? "Importe: " + cuenta.toLocaleString("es-ES", { style: "currency", currency: "EUR", useGrouping: "always" }) : "";
    }
    formulario.addEventListener("input", pintar);
    formulario.addEventListener("change", pintar);
    pintar();
});

// Almacén: el precio total de cada material, la suma de su tipo y el valor del almacén cambian mientras se escriben unidades
(function () {
    var resumen = document.querySelector("[data-valor-almacen]");
    if (!resumen) { return; }
    // Empieza plegado, para que se vean materiales nada más entrar; luego, como se dejó la última vez
    var CLAVE = "almacen-valor-2";
    var guardado = null;
    try { guardado = localStorage.getItem(CLAVE); } catch (error) { /* sin memoria */ }
    resumen.open = guardado === "abierto";
    resumen.querySelector("summary").addEventListener("click", function () {
        try { localStorage.setItem(CLAVE, resumen.open ? "plegado" : "abierto"); } catch (error) { /* sin memoria */ }
    });

    var tabla = document.querySelector(".tabla--almacen");
    if (!tabla) { return; }
    function euros(importe) { return importe.toLocaleString("es-ES", { minimumFractionDigits: 2, maximumFractionDigits: 2, useGrouping: "always" }) + " €"; }
    var filas = Array.from(tabla.querySelectorAll("[data-valor]")).map(function (celda) {
        var casilla = celda.parentNode.querySelector("input[name='stock']");
        return { celda: celda, casilla: casilla, precio: Number(celda.dataset.precio) || 0, tipo: celda.dataset.tipo };
    });
    function unidades(valor) { return Math.max(0, Number(valor) || 0); }
    var suma = resumen.querySelector("[data-valor-total]");
    function pintar() {
        // En la página solo están 50: a la suma de todo, que viene del servidor, se le añade lo que cambia aquí
        var cambio = 0, tipos = {}, cambiadas = false;
        filas.forEach(function (fila) {
            var valor = fila.precio * unidades(fila.casilla.value);
            var suyo = valor - fila.precio * unidades(fila.casilla.defaultValue);
            cambio += suyo;
            tipos[fila.tipo] = (tipos[fila.tipo] || 0) + suyo;
            var cambiada = fila.casilla.value !== fila.casilla.defaultValue;
            cambiadas = cambiadas || cambiada;
            if (cambiada || fila.celda.classList.contains("tabla__valor--sin-guardar")) {
                fila.celda.textContent = fila.precio ? euros(valor) : "—";
                fila.celda.classList.toggle("tabla__valor--sin-guardar", cambiada);
                fila.celda.title = cambiada ? "Sin guardar: pulsa ✓" : "";
            }
        });
        suma.textContent = euros(Number(suma.dataset.valorTotal) + cambio);
        resumen.querySelectorAll("[data-valor-tipo]").forEach(function (tipo) {
            tipo.textContent = euros(Number(tipo.dataset.importe) + (tipos[tipo.dataset.valorTipo] || 0));
        });
        resumen.querySelector("[data-valor-aviso]").hidden = !cambiadas;
    }
    tabla.addEventListener("input", function (evento) { if (evento.target.name === "stock") { pintar(); } });
    // Guardada sin recargar (acciones.js): lo que era un cambio pasa a contar en las sumas del servidor
    tabla.addEventListener("casilla-guardada", function (evento) {
        var fila = filas.find(function (f) { return f.casilla === evento.detail.casilla; });
        if (!fila) { return; }
        var cambio = fila.precio * (unidades(evento.detail.datos.valor) - unidades(fila.casilla.defaultValue));
        suma.dataset.valorTotal = Number(suma.dataset.valorTotal) + cambio;
        var tipo = resumen.querySelector('[data-valor-tipo="' + fila.tipo + '"]');
        if (tipo) { tipo.dataset.importe = Number(tipo.dataset.importe) + cambio; }
    });
    // Al volver atrás, el navegador puede devolver lo que se había escrito
    window.addEventListener("pageshow", function () {
        if (filas.some(function (fila) { return fila.casilla.value !== fila.casilla.defaultValue; })) { pintar(); }
    });
})();

// Presupuestar: el total de cada grupo y el de todo cambian mientras se escribe
document.querySelectorAll("[data-estimar]").forEach(function (formulario) {
    function euros(importe) { return importe.toLocaleString("es-ES", { style: "currency", currency: "EUR", useGrouping: "always" }); }
    function pintar() {
        var total = 0;
        formulario.querySelectorAll("fieldset").forEach(function (grupo) {
            var suma = 0;
            grupo.querySelectorAll("input").forEach(function (casilla) { suma += Number(casilla.value) || 0; });
            grupo.querySelector("[data-estimar-grupo]").textContent = euros(suma);
            total += suma;
        });
        formulario.querySelector("[data-estimar-total]").textContent = euros(total);
        var acordado = Number(formulario.dataset.presupuesto);
        if (acordado) {
            var queda = acordado - total;
            formulario.querySelector("[data-estimar-beneficio]").textContent = queda >= 0
                ? "Quedarían " + euros(queda) + " de beneficio" : "Pasa del presupuesto acordado en " + euros(-queda);
        }
    }
    formulario.addEventListener("input", pintar);
    pintar();
});

// Precios de las horas: se marca lo que se ha cambiado, el botón dice cuántos son y el gris sigue al precio base
(function () {
    var formulario = document.querySelector("[data-tarifas]");
    if (!formulario) { return; }
    var boton = formulario.querySelector("button[type=submit]");
    var casillas = Array.from(formulario.querySelectorAll(".tarifas input"));
    function pintar() {
        var cambios = 0;
        casillas.forEach(function (casilla) {
            var cambiada = casilla.value.trim() !== casilla.defaultValue;
            casilla.classList.toggle("tarifas__cambiada", cambiada);
            cambios += cambiada;
            if ("base" in casilla.dataset) {
                casilla.closest("tr").querySelectorAll("input[placeholder]").forEach(function (otra) { otra.placeholder = casilla.value; });
            }
        });
        boton.textContent = cambios ? "Guardar " + cambios + (cambios === 1 ? " cambio" : " cambios") : "Guardar cambios";
    }
    formulario.addEventListener("input", pintar);
    formulario.addEventListener("focusin", function (evento) { if (evento.target.matches(".tarifas input")) { evento.target.select(); } });
    window.addEventListener("pageshow", pintar);
})();
