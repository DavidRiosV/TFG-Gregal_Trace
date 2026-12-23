// Horas apuntadas sin cobertura: se guardan en el móvil (IndexedDB) y se envían al volver la red.
// Lo usan las páginas (main.js y horas_sin_conexion.js) y el service worker (sw.js), que en Android
// puede enviarlas con la app cerrada. En el servidor: views/sin_conexion.py.
//
// En el móvil se guardan dos cosas:
//  - «datos»: el último usuario que entró, los trabajos abiertos y los campos (sin precios).
//  - «apuntes»: cada apunte con su código único, de quién es y su estado: pendiente, enviado o rechazado.
var HorasCola = (function () {
    var DIAS_ENVIADOS = 7;   // cuántos días se siguen viendo los que ya se han enviado
    var enCurso = null;

    var disponible = typeof indexedDB !== "undefined" && typeof crypto !== "undefined" && typeof crypto.randomUUID === "function";

    // ---------- IndexedDB ----------
    function abrir() {
        return new Promise(function (bien, mal) {
            var peticion = indexedDB.open("gregal-trace", 1);
            peticion.onupgradeneeded = function () {
                peticion.result.createObjectStore("datos");
                peticion.result.createObjectStore("apuntes", { keyPath: "codigo" });
            };
            peticion.onsuccess = function () { bien(peticion.result); };
            peticion.onerror = function () { mal(peticion.error); };
        });
    }

    // Hace una operación en un almacén y espera a que quede escrita de verdad
    function operar(almacen, modo, operacion) {
        return abrir().then(function (base) {
            return new Promise(function (bien, mal) {
                var transaccion = base.transaction(almacen, modo);
                var peticion = operacion(transaccion.objectStore(almacen));
                transaccion.oncomplete = function () { base.close(); bien(peticion.result); };
                transaccion.onerror = transaccion.onabort = function () { base.close(); mal(transaccion.error); };
            });
        });
    }

    function datos() { return operar("datos", "readonly", function (a) { return a.get("actual"); }); }
    function guardarDatos(nuevos) { return operar("datos", "readwrite", function (a) { return a.put(nuevos, "actual"); }); }
    function olvidarDatos() { return operar("datos", "readwrite", function (a) { return a.delete("actual"); }); }

    function todos() {
        return operar("apuntes", "readonly", function (a) { return a.getAll(); }).then(function (lista) {
            return lista.sort(function (a, b) { return b.creado - a.creado; });
        });
    }
    function escribir(apunte) { return operar("apuntes", "readwrite", function (a) { return a.put(apunte); }); }
    function quitar(codigo) { return operar("apuntes", "readwrite", function (a) { return a.delete(codigo); }); }

    // Los de un usuario: en un móvil compartido cada uno ve y envía solo los suyos
    function deUsuario(id) {
        return todos().then(function (lista) { return lista.filter(function (a) { return a.usuario === id; }); });
    }

    // Guarda un apunte nuevo como pendiente
    function apuntar(apunte) {
        apunte.codigo = crypto.randomUUID();
        apunte.estado = "pendiente";
        apunte.creado = Date.now();
        return escribir(apunte).then(function () {
            // Que el navegador no lo borre si le falta espacio
            if (navigator.storage && navigator.storage.persist) { navigator.storage.persist().catch(function () {}); }
            avisarAlServiceWorker();
            return apunte;
        });
    }

    function reintentar(apunte) {
        apunte.estado = "pendiente";
        apunte.motivo = "";
        return escribir(apunte).then(avisarAlServiceWorker);
    }

    // Android: el service worker envía los pendientes al volver la red aunque la app esté cerrada.
    // El iPhone no lo permite: allí se envían al volver a abrirla
    function avisarAlServiceWorker() {
        if (!navigator.serviceWorker) { return; }
        navigator.serviceWorker.ready.then(function (registro) {
            if (registro.sync) { return registro.sync.register("enviar-horas"); }
        }).catch(function () {});
    }

    // ---------- Red ----------
    // Con mala cobertura una petición puede quedarse colgada: a los pocos segundos se da por perdida
    function pedir(url, opciones, segundos) {
        var corte = new AbortController();
        var reloj = setTimeout(function () { corte.abort(); }, segundos * 1000);
        opciones.signal = corte.signal;
        opciones.credentials = "same-origin";
        return fetch(url, opciones).then(function (respuesta) {
            return respuesta.json().then(function (cuerpo) { return { codigo: respuesta.status, cuerpo: cuerpo }; });
        }).finally(function () { clearTimeout(reloj); });
    }

    // Trae los trabajos y campos de ahora y los guarda. Devuelve {estado: "ok" | "sin_sesion" | "sin_permiso" | "sin_red"}
    function actualizar(segundos) {
        return pedir("/horas/datos/", {}, segundos || 15).then(function (r) {
            if (r.codigo === 200 && r.cuerpo.usuario) {
                r.cuerpo.actualizado = Date.now();
                return guardarDatos(r.cuerpo).then(function () { return { estado: "ok", datos: r.cuerpo }; });
            }
            if (r.codigo === 401) { return { estado: "sin_sesion" }; }
            if (r.codigo === 403) { return olvidarDatos().then(function () { return { estado: "sin_permiso" }; }); }
            return { estado: "sin_red" };
        }, function () { return { estado: "sin_red" }; });
    }

    // Envía los pendientes del usuario que tiene la sesión abierta. Devuelve {estado, enviados}
    function enviar() {
        if (!enCurso) {
            enCurso = enviarPendientes().finally(function () { enCurso = null; });
        }
        return enCurso;
    }

    function enviarPendientes() {
        var enviados = 0;
        return actualizar().then(function (r) {
            if (r.estado !== "ok") { return { estado: r.estado, enviados: 0 }; }
            return deUsuario(r.datos.usuario.id).then(function (lista) {
                var pendientes = lista.filter(function (a) { return a.estado === "pendiente"; }).reverse();
                // De uno en uno y por orden: si se corta a mitad, los que faltan siguen pendientes
                return pendientes.reduce(function (anterior, apunte) {
                    return anterior.then(function (estado) {
                        if (estado !== "ok") { return estado; }
                        return enviarUno(apunte, r.datos.csrf).then(function (resultado) {
                            if (resultado === "ok" && apunte.estado === "enviado") { enviados += 1; }
                            return resultado;
                        });
                    });
                }, limpiarEnviados(lista).then(function () { return "ok"; }));
            }).then(function (estado) { return { estado: estado, enviados: enviados }; });
        });
    }

    function enviarUno(apunte, csrf) {
        return pedir("/horas/enviar/", {
            method: "POST",
            headers: { "Content-Type": "application/json", "X-CSRFToken": csrf },
            body: JSON.stringify({
                codigo: apunte.codigo, usuario: apunte.usuario, proyecto: apunte.proyecto,
                material: apunte.material, campo: apunte.campo, cantidad: apunte.cantidad, fecha: apunte.fecha
            })
        }, 20).then(function (r) {
            // Solo cuenta como enviado si lo dice la aplicación (una wifi de hotel también responde «200»)
            if (r.codigo === 200 && (r.cuerpo.estado === "apuntado" || r.cuerpo.estado === "repetido")) {
                apunte.estado = "enviado";
                apunte.enviado = Date.now();
            } else if (r.codigo === 422) {
                apunte.estado = "rechazado";
                apunte.motivo = r.cuerpo.motivo;
            } else {
                return r.codigo === 401 ? "sin_sesion" : "sin_red";
            }
            return escribir(apunte).then(function () { return "ok"; });
        }, function () { return "sin_red"; });
    }

    function limpiarEnviados(lista) {
        var limite = Date.now() - DIAS_ENVIADOS * 24 * 60 * 60 * 1000;
        return Promise.all(lista.filter(function (a) { return a.estado === "enviado" && a.enviado < limite; })
            .map(function (a) { return quitar(a.codigo); }));
    }

    // ---------- Textos ----------
    function horasTexto(valor) {
        var minutos = Math.round(valor * 60);
        var h = Math.floor(minutos / 60), m = minutos % 60;
        if (h && m) { return h + " h " + m + " min"; }
        return m ? m + " min" : h + " h";
    }

    return {
        disponible: disponible, datos: datos, olvidarDatos: olvidarDatos, actualizar: actualizar,
        todos: todos, deUsuario: deUsuario, apuntar: apuntar, reintentar: reintentar, quitar: quitar,
        enviar: enviar, horasTexto: horasTexto
    };
})();
