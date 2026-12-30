{% load static %}// Service worker de Gregal Trace: permite instalar la web como app y apuntar horas sin cobertura.
// No guarda las páginas de la aplicación (cambian a cada momento y son privadas de cada usuario):
// solo la página «Sin conexión», que es igual para todos, y los archivos que necesita para funcionar.
// Las horas apuntadas y la lista de trabajos no están aquí: las guarda horas_cola.js.
importScripts('{% static "js/horas_cola.js" %}?v=1');

// Al cambiar sin_conexion.html o el ?v= de un archivo, subir también el número de la caché
const CACHE = 'gregal-trace-v37';
const SIN_CONEXION = '{% url "sin_conexion" %}';
const ARCHIVOS = [
    '{% static "css/estilos.css" %}?v=63',
    '{% static "js/main.js" %}?v=37',
    '{% static "js/desplegables.js" %}?v=4',
    '{% static "js/selectores.js" %}?v=2',
    '{% static "js/horas_cola.js" %}?v=1',
    '{% static "js/horas_sin_conexion.js" %}?v=1',
    '{% static "fonts/manrope-latin.woff2" %}',
    '{% static "img/logo.png" %}',
    '{% static "img/favicon.png" %}',
];

self.addEventListener('install', function (evento) {
    evento.waitUntil(caches.open(CACHE).then(function (cache) {
        // «reload»: siempre del servidor, no de la caché normal del navegador
        return cache.addAll([SIN_CONEXION].concat(ARCHIVOS).map(function (url) { return new Request(url, { cache: 'reload' }); }));
    }));
    self.skipWaiting();
});

self.addEventListener('activate', function (evento) {
    // Borra cachés de versiones anteriores
    evento.waitUntil(caches.keys().then(function (claves) {
        return Promise.all(claves.filter(function (c) { return c !== CACHE; }).map(function (c) { return caches.delete(c); }));
    }));
    self.clients.claim();
});

// Hasta cuándo se da por hecho que no hay red: si la página ha tenido que salir de lo guardado,
// sus archivos salen también de ahí sin volver a esperar por cada uno
let sinRedHasta = 0;

// Pide algo a internet y, si falla o tarda demasiado (una raya de cobertura), usa lo guardado
function redOGuardado(peticion, guardado, segundos) {
    const copia = function () {
        sinRedHasta = Date.now() + 15000;
        return caches.match(guardado).then(function (r) { return r || Response.error(); });
    };
    const red = fetch(peticion);
    if (!segundos) { return red.catch(copia); }
    return new Promise(function (responder) {
        const reloj = setTimeout(function () { copia().then(responder); }, segundos * 1000);
        red.then(responder, function () { copia().then(responder); }).finally(function () { clearTimeout(reloj); });
    });
}

self.addEventListener('fetch', function (evento) {
    const peticion = evento.request;
    const url = new URL(peticion.url);
    if (peticion.mode === 'navigate') {
        // Páginas: si no hay red, «Sin conexión». Los formularios enviados (POST) esperan lo que haga falta:
        // el servidor puede haberlos recibido ya
        evento.respondWith(redOGuardado(peticion, SIN_CONEXION, peticion.method === 'GET' ? 12 : 0));
    } else if (url.origin === self.location.origin && ARCHIVOS.includes(url.pathname + url.search)) {
        evento.respondWith(Date.now() < sinRedHasta
            ? caches.match(peticion.url).then(function (r) { return r || fetch(peticion); })
            : redOGuardado(peticion, peticion.url, 5));
    }
    // El resto va directo a internet
});

// Android: al volver la red, envía las horas pendientes aunque la app esté cerrada
self.addEventListener('sync', function (evento) {
    if (evento.tag === 'enviar-horas') {
        evento.waitUntil(HorasCola.enviar().then(function (r) {
            // Con un error, el navegador lo vuelve a intentar más tarde
            if (r.estado === 'sin_red') { throw new Error('Sin red'); }
        }));
    }
});
