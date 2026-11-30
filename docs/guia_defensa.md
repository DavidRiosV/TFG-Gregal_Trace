# Guía para la defensa

Lo que más probablemente te pregunten, dónde está en el código y cómo explicarlo en pocas frases.
(Este archivo es para preparar la defensa; puedes no subirlo al repositorio.)

## 1. Permisos por tipo de usuario
- **Dónde:** `gestion/fixtures/grupos.json`, los decoradores `@permission_required(...)` de `gestion/views/` y `{% if perms.gestion.... %}` en las plantillas.
- **Cómo explicarlo:** cada usuario está en un grupo (`Operarios` u `Oficina`) y el grupo tiene permisos de Django (`add_`, `change_`, `view_`, `delete_` de cada modelo). La vista comprueba el permiso (si no lo tiene, va al login) y la plantilla solo enseña los botones que puede usar. Doble protección: aunque alguien mande el formulario a mano, la vista lo rechaza.
- **Ejemplo:** en la ficha, solo Oficina puede apuntar material (`views/apuntes.py`, `puede_apuntar_material`); si un operario manda el formulario a mano, la vista lo rechaza con un aviso.

## 2. Modelos y relaciones
- **Dónde:** `gestion/models.py`.
- **Clave:** `Proyecto` tiene muchos `Consumo` (apuntes), `Certificacion`, `GastoSubcontrata`, `Cita`, `Nota` y `Albaran` (`ForeignKey` con `related_name`). `Consumo` apunta a un `Material`; las horas son materiales con unidad «H».
- **Pregunta típica:** «¿Por qué guardas el precio en el apunte?» → Para que si mañana cambia el precio del catálogo, los apuntes pasados no cambien (se «congela»).
- **`on_delete`:** `CASCADE` si al borrar el trabajo deben irse sus apuntes; `PROTECT` en el material, para no poder borrar uno que ya se ha usado.

## 3. Cálculos de la economía con el ORM
- **Dónde:** `gestion/economia.py` → `con_importes()` y `completar()`.
- **Cómo explicarlo:** `annotate()` añade a cada proyecto columnas calculadas en una sola consulta: `Sum(cantidad × precio)` separando horas y material con `filter=`, y `Coalesce(..., 0)` para que un trabajo sin apuntes dé 0 y no `None`. Las certificaciones y subcontratas van en una `Subquery` para que no se multipliquen al juntar tablas (si se juntaran con los apuntes, cada certificación se sumaría una vez por apunte).
- **Fórmulas:** gastado = material + trabajadores + subcontratas; ingreso = lo certificado o, si no hay certificaciones, el ingreso escrito; beneficio = ingreso − gastado; margen = beneficio ÷ ingreso.

## 4. Gráficas (Chart.js)
- **Dónde:** las vistas calculan los datos; la plantilla los escribe con `{{ datos|json_script:"id" }}` y el JavaScript (`static/js/grafico_trabajo.js`, `estadisticas.js`, `estadisticas_pedidos.js`) los lee con `JSON.parse` y crea el `new Chart(...)`.
- **Por qué `json_script`:** escribe los datos como JSON dentro de un `<script type="application/json">` de forma segura (escapa los caracteres peligrosos), sin mezclar plantillas de Django dentro del JavaScript.

## 5. Parte de trabajo en PDF
- **Dónde:** `gestion/documentos.py` (y la vista `parte_pdf` en `views/apuntes.py`).
- **Cómo explicarlo:** reportlab construye el PDF por código. `SimpleDocTemplate` coloca bloques (`Paragraph`, `Table`, `Spacer`) uno detrás de otro y pasa de página solo; la cabecera con el logo y el pie se dibujan en cada página con la función `cabecera_y_pie`. La vista devuelve un `HttpResponse` con `content_type='application/pdf'`.
- **Seguridad:** los importes solo salen si el usuario tiene permiso de Oficina, aunque alguien añada `?importes=1` a mano.

## 6. Entrar con Microsoft (OAuth 2.0)
- **Dónde:** `gestion/microsoft.py` y `gestion/views/microsoft.py`.
- **El flujo, en 5 pasos:**
  1. El botón lleva a la página de Microsoft con el id de la aplicación y un `state` al azar guardado en la sesión.
  2. La persona entra con su cuenta de empresa y Microsoft vuelve a `/accounts/microsoft/vuelta/` con un `code`.
  3. La web comprueba que el `state` es el mismo (evita que otra web «cuele» una vuelta) y cambia el `code` por un token llamando a Microsoft desde el servidor (con el secreto, que nunca llega al navegador).
  4. Con el token pregunta a Microsoft Graph (`/me`) el nombre y el correo.
  5. Si el correo es `@instalacionesgregal.com`, busca el usuario con ese correo o lo crea (operario) y hace `login()`.
- **Por qué no una librería:** se usa solo `urllib` y `json` de Python, igual que el calendario; así se ve cada paso.
- **Pruebas:** `tests/test_microsoft.py` usa `mock` para no llamar a Microsoft de verdad.

## 7. Calendario de Outlook
- **Dónde:** `gestion/calendario.py`.
- **Cómo explicarlo:** Outlook publica el calendario como un archivo `.ics` (texto con un bloque `BEGIN:VEVENT … END:VEVENT` por evento). La web lo descarga, saca el título, el lugar y las fechas, convierte la zona horaria y lo junta con las citas. Se guarda 10 minutos en la caché para no descargarlo en cada visita. Es sincronización de **solo lectura**.

## 8. Formularios y validación
- **Dónde:** `gestion/forms.py`.
- **Ejemplos:** `clean()` de `ProyectoForm` (la fecha de fin no puede ser anterior a la de inicio), `clean_importe()` de las certificaciones (mayor que 0), el desplegable de horas (`TypedChoiceField`: solo acepta una de las opciones y la convierte a `Decimal`).

## 9. Despliegue
- **Dónde:** `Dockerfile`, `docker-compose.yml`, `docker/nginx.conf`.
- **Cómo explicarlo:** tres contenedores (PostgreSQL, Django con Gunicorn y Nginx). Los secretos van en `.env.docker`, que no se sube.

## Preguntas que te pueden hacer
- ¿Qué pasa si un operario escribe a mano la URL de Estadísticas? → El decorador lo manda al login: no tiene `change_material`.
- ¿Cómo evitas que se borre un material ya usado? → `on_delete=PROTECT` en el apunte y, antes de borrar, la vista cuenta sus apuntes y avisa si tiene alguno (`views/catalogo.py`, `material_eliminar`).
- ¿Qué harías después? → Registro de jornada (fichaje), parte firmado por el cliente en el móvil, conexión con la facturación (Quipu) y avisos al móvil.
