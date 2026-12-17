#!/usr/bin/env bash
# Copia de seguridad de Gregal Trace en el servidor.
#   - la base de datos PostgreSQL (pg_dump en formato comprimido de PostgreSQL)
#   - los PDF de los albaranes (volumen «media»)
# Guarda una carpeta por día en ~/copias y borra las de más de DIAS_GUARDAR días.
#
# Uso a mano:      bash ~/gregal-trace/docker/copia_seguridad.sh
# Automática:      crontab -e  ->  30 2 * * * bash /home/david/gregal-trace/docker/copia_seguridad.sh >> /home/david/copias/registro.log 2>&1
#
# Restaurar una copia (¡sustituye los datos actuales!):
#   cd ~/gregal-trace
#   docker compose exec -T db pg_restore -U <POSTGRES_USER> -d <POSTGRES_DB> --clean --if-exists < ~/copias/AAAA-MM-DD_HHMM/base.dump
#   docker compose exec -T web tar xzf - -C /app < ~/copias/AAAA-MM-DD_HHMM/albaranes.tar.gz
# Si el servidor se ha perdido, primero se bajan de OneDrive (descifradas) con:
#   rclone copy copias-cifradas:AAAA-MM-DD_HHMM ~/copias/AAAA-MM-DD_HHMM
set -euo pipefail

PROYECTO="$(cd "$(dirname "$0")/.." && pwd)"
DESTINO="${DESTINO:-$HOME/copias}"
DIAS_GUARDAR="${DIAS_GUARDAR:-30}"

cd "$PROYECTO"
# Usuario y nombre de la base, del mismo .env.docker que usan los contenedores
POSTGRES_USER="$(grep -E '^POSTGRES_USER=' .env.docker | cut -d= -f2-)"
POSTGRES_DB="$(grep -E '^POSTGRES_DB=' .env.docker | cut -d= -f2-)"

CARPETA="$DESTINO/$(date +%Y-%m-%d_%H%M)"
mkdir -p "$CARPETA"
chmod 700 "$DESTINO" "$CARPETA"

echo "$(date '+%F %T') Copia en $CARPETA"
docker compose exec -T db pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc > "$CARPETA/base.dump"
docker compose exec -T web tar czf - -C /app media > "$CARPETA/albaranes.tar.gz"
chmod 600 "$CARPETA"/*

# Comprobación: el volcado tiene que poder leerse (si no, el script falla y se ve en el registro)
docker compose exec -T db pg_restore --list < "$CARPETA/base.dump" > /dev/null

# Copia fuera del servidor: si existe el remoto de rclone «copias-cifradas» (OneDrive de la empresa,
# cifrado con rclone crypt), se sube allí la carpeta de hoy y se borran las de más de DIAS_FUERA días.
REMOTO="${REMOTO:-copias-cifradas}"
DIAS_FUERA="${DIAS_FUERA:-90}"
if command -v rclone > /dev/null && rclone listremotes | grep -qx "$REMOTO:"; then
    rclone copy "$CARPETA" "$REMOTO:$(basename "$CARPETA")"
    rclone delete "$REMOTO:" --min-age "${DIAS_FUERA}d" --rmdirs
    echo "$(date '+%F %T') Subida a $REMOTO"
else
    echo "$(date '+%F %T') AVISO: sin copia fuera del servidor (no está configurado el remoto $REMOTO de rclone)"
fi

# Borrar las copias antiguas del servidor
find "$DESTINO" -mindepth 1 -maxdepth 1 -type d -mtime +"$DIAS_GUARDAR" -exec rm -rf {} +

echo "$(date '+%F %T') Hecho: $(du -sh "$CARPETA" | cut -f1)"
