#!/usr/bin/env bash
# ============================================================================
# backup.sh — Strategi Backup 3-2-1 PostgreSQL/PostGIS di VPS (R3)
# 3 Salinan : 1) DB aktif, 2) Arsip lokal VPS, 3) Salinan eksternal/offline
# 2 Media   : Disk SSD VPS + Media/Storage terpisah (USB/Object Storage/Laptop)
# 1 Offline : Salinan yang diunduh ke laptop/drive luar VPS secara berkala
# ============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

if [[ -f "${ROOT_DIR}/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "${ROOT_DIR}/.env"
  set +a
fi

DB_HOST="${FOG_DB_HOST:-localhost}"
DB_PORT="${FOG_DB_PORT:-5432}"
DB_NAME="${FOG_DB_NAME:-kapuas_fog}"
DB_USER="${FOG_DB_USER:-ews_user}"

BACKUP_DIR="${BACKUP_DIR:-/var/backups/kapuas_ews}"
SECONDARY_DIR="${SECONDARY_DIR:-${ROOT_DIR}/backup/mirror_local}"
RETENTION_DAYS="${RETENTION_DAYS:-14}"
TIMESTAMP="$(date -u +%Y%m%d_%H%M%SZ)"
OUT_DUMP="${BACKUP_DIR}/${DB_NAME}_${TIMESTAMP}.dump"
OUT_SQL_GZ="${BACKUP_DIR}/${DB_NAME}_${TIMESTAMP}.sql.gz"

mkdir -p "${BACKUP_DIR}" "${SECONDARY_DIR}"

echo "[BACKUP] Memulai pg_dump untuk database '${DB_NAME}' (${TIMESTAMP})..."
PGPASSWORD="${FOG_DB_PASSWORD:-}" pg_dump \
  -h "${DB_HOST}" -p "${DB_PORT}" -U "${DB_USER}" \
  -Fc -f "${OUT_DUMP}" "${DB_NAME}"

PGPASSWORD="${FOG_DB_PASSWORD:-}" pg_dump \
  -h "${DB_HOST}" -p "${DB_PORT}" -U "${DB_USER}" \
  --clean --if-exists "${DB_NAME}" | gzip > "${OUT_SQL_GZ}"

sha256sum "${OUT_DUMP}" "${OUT_SQL_GZ}" > "${OUT_DUMP}.sha256"

# Salinan ke media kedua lokal / direktori sinkronisasi eksternal
cp "${OUT_DUMP}" "${OUT_DUMP}.sha256" "${SECONDARY_DIR}/"

# Rotasi arsip lama
find "${BACKUP_DIR}" -type f -mtime +"${RETENTION_DAYS}" -delete

echo "[BACKUP] Selesai:"
echo "  - Salinan #2 (Primary dump) : ${OUT_DUMP}"
echo "  - Salinan #2b (SQL gzip)    : ${OUT_SQL_GZ}"
echo "  - Salinan media sekunder    : ${SECONDARY_DIR}/$(basename "${OUT_DUMP}")"
echo "  - Untuk salinan #3 (Offline), unduh berkala dari laptop via:"
echo "    scp user@VPS_IP:${OUT_DUMP} ./backup_offline/"

