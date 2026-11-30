# Gregal Trace

Aplicación web con Django para **Instalaciones Gregal**. Registra el material y las horas que se gastan en cada obra,
intervención, mantenimiento y urgencia, y con esos datos calcula lo que cuesta cada trabajo, lo que deja y cómo va
la empresa mes a mes.

Proyecto Integrado de 2.º DAW (IES Polígono Sur) · David Ríos Valencia.

## Tecnologías

- Python 3.12 y Django 5.1
- SQLite en desarrollo y PostgreSQL 16 en Docker
- django-environ para leer la configuración secreta del archivo `.env`
- reportlab para generar los PDF y Chart.js para las gráficas
- Docker y Docker Compose, con Gunicorn como servidor de la aplicación y Nginx delante
- HTML, CSS y JavaScript propios, sin frameworks de estilos, con diseño adaptado a móvil

## Lo que se pide en el TFG y dónde está

| Requisito | Dónde está |
|---|---|
| Funcionalidades para cada tipo de usuario | Tabla de abajo. Permisos con grupos de Django (`@permission_required` y `perms` en las plantillas) |
| Documentación en PDF con la plantilla de la empresa | Ficha del trabajo → **Parte (PDF)**. `gestion/documentos.py` |
| Login y registro con la cuenta corporativa | Login → **Entrar con Microsoft**. `gestion/microsoft.py` y `gestion/views/microsoft.py` |
| Estadísticas de los pedidos, con gráficas | **Estadísticas → Pedidos de material**. `gestion/pedidos.py` y `static/js/estadisticas_pedidos.js` |
| Calendario sincronizado con el correo de la empresa | **Calendario**: el calendario de Outlook (enlace `.ics`) junto a las citas. `gestion/calendario.py` |

## Usuarios y qué puede hacer cada uno

| | Oficial / Peón (grupo `Operarios`) | Oficina (grupo `Oficina`) | Administrador |
|---|---|---|---|
| Entrar con usuario y contraseña o con Microsoft | ✔ | ✔ | ✔ |
| Ver obras, intervenciones, mantenimientos y urgencias | ✔ | ✔ | ✔ |
| Abrir urgencias | ✔ | ✔ | ✔ |
| Apuntar sus horas (con su puesto fijo) | ✔ | ✔ (cualquier puesto) | ✔ |
| Notas, albaranes y fotos en un trabajo | ✔ | ✔ | ✔ |
| Descargar el parte de trabajo en PDF (sin precios) | ✔ | ✔ | ✔ |
| Ver las citas en el calendario | ✔ | ✔ | ✔ |
| Ver precios, costes y la pestaña Economía | | ✔ | ✔ |
| Apuntar material | | ✔ | ✔ |
| Crear, editar, terminar y eliminar trabajos | | ✔ | ✔ |
| Certificaciones, subcontratas, presupuesto e ingreso | | ✔ | ✔ |
| PDF interno con importes | | ✔ | ✔ |
| Catálogo de materiales, familias, tipos y precios de las horas | | ✔ | ✔ |
| Citas, calendario de Outlook y albaranes de todos los trabajos | | ✔ | ✔ |
| Empleados (alta, edición y baja) | | ✔ | ✔ |
| Estadísticas (economía y pedidos de material) | | ✔ | ✔ |
| Panel de administración de Django (`/admin/`) | | | ✔ |

## Funcionalidades

**Trabajos.** Obras, intervenciones y mantenimientos con su listado (buscador y filtro por estado), ficha, alta,
edición, cambio de estado y borrado. Las urgencias las abre cualquiera e indican en qué se convertirán; cuando
Oficina las termina pasan solas a su apartado con todos sus apuntes.

**Apuntes.** En la ficha de cada trabajo: horas (puesto + oficio decide el precio de la hora, que se guarda en el apunte),
material (con buscador por familia y tipo; el precio también se congela en el apunte), notas, albaranes y fotos, y citas.

**Economía de cada trabajo (Oficina).** Pestaña Economía de la ficha:
- Cifras: ingresos (lo certificado o el ingreso escrito), gastos (materiales + trabajadores + subcontratas), beneficio y margen.
- Barra de cuánto se ha gastado del presupuesto.
- Página **Año**: ingresos y gastos acumulados, evolución económica mensual, margen de cada mes y resumen mensual en tabla.
- Página **Presupuesto**: reparto del presupuesto, avance de la obra y estructura de gastos.
- Página **Material**: material principal, accesorios y soportes, con su porcentaje.
- Certificaciones (ingresos) y gastos de subcontrata, que se apuntan y se borran desde la misma pestaña.

**Estadísticas (Oficina).** Economía de todos los trabajos del año (gráfico mes a mes, margen y tabla por trabajo)
y **pedidos de material** (mes a mes por clase, por familia, los 10 materiales con más gasto, los trabajos con más
material y los proveedores).

**Parte de trabajo en PDF.** Con el logo y los datos de Gregal, los datos del trabajo, el material agrupado, las horas,
las observaciones y un espacio para las firmas. La versión para el cliente no lleva precios; Oficina tiene además
una interna con importes y resumen económico.

**Calendario.** Las citas de los trabajos y, para Oficina, el calendario de Outlook de la empresa, de 14 en 14 días.

**Buscador global** (botón Buscar o Ctrl+K): trabajos, y para Oficina también materiales y empleados. Responde en JSON.

**Móvil.** La misma web adaptada, con barra inferior: Oficina tiene sus grupos (Trabajos, Gestión, Herramientas);
oficiales y peones, Inicio · Trabajos · Urgencia · Calendario.

## Puesta en marcha (en local, sin Docker)

    python -m venv myvenv
    myvenv\Scripts\activate          (Linux: source myvenv/bin/activate)
    pip install -r requirements.txt

Crea un archivo `.env` junto a `manage.py` con al menos:

    SECRET_KEY=una-clave-larga-y-aleatoria
    DEBUG=True

y después:

    python manage.py migrate
    python manage.py loaddata grupos datos_prueba
    python manage.py runserver

- `grupos` crea los grupos `Operarios` y `Oficina` con sus permisos.
- `datos_prueba` carga un catálogo de ejemplo, trabajos, apuntes, citas, certificaciones y subcontratas inventados, y estos usuarios:

| Rol | Usuario | Contraseña |
|---|---|---|
| Oficina | `oficina` | `Gregal-Oficina-26` |
| Oficiales y peones | `joan`, `miquel`, `aina`, `tomeu`, `xisco`, `laura` | `Prueba2026` |

Los datos reales de la empresa no se publican en el repositorio: todo lo de `datos_prueba` es inventado.

Variables opcionales del `.env`:

| Variable | Para qué | Por defecto |
|---|---|---|
| `ALLOWED_HOSTS` | Direcciones desde las que se abre la web, separadas por comas | `127.0.0.1,localhost,davidrv.pythonanywhere.com` |
| `CSRF_TRUSTED_ORIGINS` | Webs de confianza para los formularios cuando hay Nginx o HTTPS | vacío |
| `DATABASE_URL` | Base de datos | `sqlite:///db.sqlite3` |
| `OUTLOOK_ICS_URL` | Enlace `.ics` del calendario de Outlook publicado | vacío (solo citas) |
| `MICROSOFT_CLIENT_ID`, `MICROSOFT_CLIENT_SECRET`, `MICROSOFT_TENANT_ID` | Aplicación registrada en Azure para «Entrar con Microsoft» | vacíos (no sale el botón) |
| `MICROSOFT_DOMINIO` | Dominio de las cuentas que pueden entrar | `instalacionesgregal.com` |

## Pruebas

    python manage.py test gestion

Cubren permisos de cada rol, apuntes de horas y material, citas, albaranes, empleados, buscador, barra del móvil,
economía y estadísticas, pedidos de material, el PDF y el inicio de sesión con Microsoft (sin llamar a Microsoft: `mock`).

## Entrar con Microsoft 365

En el login sale el botón **Entrar con Microsoft** si están en el `.env` los datos de una aplicación
registrada en Azure. Quien entra con una cuenta `@instalacionesgregal.com`:

- si ya tiene usuario con ese correo, entra con él;
- si no, se le crea uno de operario (Oficina le puede cambiar el puesto después).

Las cuentas de otros dominios no pueden entrar. El código está en `gestion/microsoft.py`
(flujo OAuth 2.0 «authorization code» con la biblioteca estándar de Python) y `gestion/views/microsoft.py`.

### Registrar la aplicación en Azure (una vez, con la cuenta de administrador)

1. Entra en <https://entra.microsoft.com> con la cuenta de administrador de Microsoft 365.
2. **Aplicaciones > Registros de aplicaciones > Nuevo registro**.
   - Nombre: `Gregal Trace`.
   - Tipos de cuenta: *Solo las cuentas de este directorio organizativo*.
   - URI de redirección: plataforma **Web** y la dirección de la web acabada en
     `/accounts/microsoft/vuelta/`. En local: `http://localhost:8000/accounts/microsoft/vuelta/`.
     Se pueden añadir más (la del servidor) en **Autenticación**.
3. En **Información general** copia el *Id. de aplicación (cliente)* → `MICROSOFT_CLIENT_ID`
   y el *Id. de directorio (inquilino)* → `MICROSOFT_TENANT_ID`.
4. **Certificados y secretos > Nuevo secreto de cliente**: copia el *Valor* (solo se ve una vez)
   → `MICROSOFT_CLIENT_SECRET`.
5. **Permisos de API**: deja `Microsoft Graph > User.Read` (viene por defecto).
6. Pon los tres valores en el `.env` y reinicia el servidor.

Para `localhost`, Microsoft permite `http`; en el servidor la dirección tiene que ser `https`.

## Despliegue con Docker

La aplicación se despliega en tres contenedores, siguiendo la misma arquitectura del despliegue en la nube de los apuntes (Ubuntu + PostgreSQL + Gunicorn + Nginx), pero con cada pieza en su contenedor:

    Navegador ──► nginx (puerto 8080) ──► web: Django + Gunicorn (puerto 8000) ──► db: PostgreSQL 16
                    └─ sirve /static/ directamente

| Contenedor | Imagen | Qué hace |
|---|---|---|
| `db` | `postgres:16` | Base de datos. Sus datos se guardan en el volumen `datos_db` |
| `web` | se construye con el `Dockerfile` | Al arrancar hace `migrate` y `collectstatic` y lanza Gunicorn con 3 procesos |
| `nginx` | `nginx:1.27` | Recibe las peticiones en el puerto 8080, sirve los estáticos y pasa el resto a Gunicorn |

Archivos del despliegue:

| Archivo | Contenido |
|---|---|
| `Dockerfile` | Imagen de la web: Python 3.12, instala `requirements.txt`, copia el proyecto y arranca Gunicorn |
| `docker-compose.yml` | Los tres contenedores, sus volúmenes (`datos_db`, `estaticos`, `media`) y el orden de arranque (la web espera a que PostgreSQL esté listo) |
| `docker/nginx.conf` | Configuración de Nginx como proxy inverso |
| `.dockerignore` | Lo que no entra en la imagen: entorno virtual, `.env`, base de datos local y datos reales de la empresa |
| `.env.docker.example` | Plantilla de las variables de Docker |

### Requisitos

- [Docker Desktop](https://www.docker.com/products/docker-desktop/) (en Windows, con WSL 2) o Docker Engine en Linux.
- Comprobar que funciona: `docker --version`, `docker compose version` y `docker run hello-world`.

### Pasos

1. Descargar el proyecto:

        git clone https://github.com/DavidRiosV/TFG-Gregal_Trace.git
        cd TFG-Gregal_Trace

2. Crear el archivo de variables a partir de la plantilla y **cambiar las claves** (`SECRET_KEY` y la contraseña de PostgreSQL, que debe ser la misma en `POSTGRES_PASSWORD` y en `DATABASE_URL`):

        copy .env.docker.example .env.docker        (Linux: cp .env.docker.example .env.docker)

3. Construir la imagen y arrancar los tres contenedores:

        docker compose up -d --build

4. Comprobar que están en marcha (`db` debe aparecer como *healthy*):

        docker compose ps

5. Cargar los permisos y los datos de prueba:

        docker compose exec web python manage.py loaddata grupos datos_prueba

6. Abrir **http://localhost:8080** y entrar con los usuarios de la tabla anterior.

Opcional, para el panel `/admin/`:

    docker compose exec web python manage.py createsuperuser

### Comandos útiles

| Comando | Para qué |
|---|---|
| `docker compose logs web` | Ver el registro de Django y Gunicorn (errores incluidos) |
| `docker compose ps` | Estado de los contenedores |
| `docker compose up -d --build` | Volver a construir y arrancar tras cambiar el código |
| `docker compose down` | Parar los contenedores (los datos se conservan en los volúmenes) |
| `docker compose down -v` | Parar y **borrar también los datos** para empezar de cero |

### Notas

- En Docker la web funciona con `DEBUG=False`: los estáticos los sirve Nginx, no Django.
- `.env.docker` contiene claves y no se sube a GitHub (está en `.gitignore`). Al contenedor se le pasan las variables con `env_file`, nunca van dentro de la imagen.
- Los archivos subidos (albaranes) se guardan en el volumen `media` y Nginx no los publica: solo se abren desde la aplicación con la sesión iniciada.
- La producción del proyecto sigue en PythonAnywhere (https://davidrv.pythonanywhere.com), que no ejecuta contenedores. Docker sirve para desplegar la aplicación en cualquier servidor propio con un solo comando.


## URLs principales

| URL | Qué hace | Quién |
|---|---|---|
| `/` | Inicio (Oficina: próximas citas; oficial o peón: sus horas y sus trabajos) | Con sesión |
| `/accounts/login/`, `/accounts/logout/` | Iniciar y cerrar sesión | Todos |
| `/accounts/microsoft/` | Entrar con Microsoft (y `/accounts/microsoft/vuelta/`, a donde vuelve) | Todos |
| `/registrar/` | Registro de operarios | Sin sesión |
| `/proyectos/<obras\|intervenciones\|mantenimientos>/` | Listado con buscador y filtro | Con sesión |
| `/proyecto/<id>/` | Ficha del trabajo con sus pestañas | Con sesión |
| `/proyecto/<id>/parte.pdf` | Parte de trabajo en PDF (`?importes=1`: interno, solo Oficina) | Con sesión |
| `/urgencias/` | Abrir urgencias y ver las abiertas | Con sesión |
| `/calendario/` | Citas y calendario de Outlook | Con sesión |
| `/estadisticas/`, `/estadisticas/pedidos/` | Economía de los trabajos y pedidos de material | Oficina |
| `/materiales/`, `/precios-horas/`, `/citas/`, `/empleados/`, `/albaranes/` | Gestión | Oficina |
| `/buscar/?q=` | Buscador global (JSON) | Con sesión |
| `/admin/` | Panel de administración | Superusuario |

## Estructura

    mysite/                configuración (settings, urls)
    gestion/
        models.py          Usuario, Proyecto, Categoria, Tipo, Material, CampoHora, TarifaHora, Consumo,
                           Certificacion, GastoSubcontrata, Cita, Nota, Albaran
        forms.py           formularios de cada apartado
        views/             vistas separadas por apartados (proyectos, apuntes, citas, catálogo, empleados,
                           estadísticas, albaranes, inicio, microsoft)
        economia.py        cálculos de gastos, ingresos, beneficio y margen
        pedidos.py         estadísticas de pedidos de material
        documentos.py      PDF del parte de trabajo (reportlab)
        calendario.py      lectura del calendario de Outlook (.ics)
        microsoft.py       inicio de sesión con Microsoft 365 (OAuth 2.0)
        fixtures/          grupos.json (grupos y permisos) y datos_prueba.json (datos inventados)
        templates/         plantillas (gestion/ y registration/)
        static/            CSS, JavaScript, fuentes e imágenes
        tests/             pruebas automáticas
    docker/                nginx.conf
    Dockerfile             imagen de la aplicación
    docker-compose.yml     contenedores db, web y nginx

## Uso de inteligencia artificial

Durante el desarrollo se ha usado un asistente de IA (Claude, de Anthropic) para resolver dudas, revisar código,
proponer partes concretas y preparar datos de prueba. Todo el código se ha revisado, probado y adaptado al proyecto.
