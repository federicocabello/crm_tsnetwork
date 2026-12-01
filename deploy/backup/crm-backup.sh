#!/bin/bash
# Daily backup of the CRM database and uploads folder.
# Installed at /usr/local/sbin/crm-backup.sh, run by crm-backup.timer.
set -euo pipefail
umask 077

APP_DIR=/home/crm_tsnetwork/backend
DEST=/var/backups/crm
KEEP_DAYS=${KEEP_DAYS:-14}
STAMP=$(date +%Y%m%d-%H%M%S)

mkdir -p "$DEST"
chmod 700 "$DEST"

# Read DB settings from the app's .env without echoing them.
env_value() { grep -E "^$1=" "$APP_DIR/.env" | head -n 1 | cut -d= -f2- || true; }
DB_USER=$(env_value DB_USER)
DB_PASSWORD=$(env_value DB_PASSWORD)
DB_HOST=$(env_value DB_HOST)
DB_PORT=$(env_value DB_PORT)
DB_NAME=$(env_value DB_NAME)

CNF=$(mktemp)
trap 'rm -f "$CNF"' EXIT
printf '[client]\nuser=%s\npassword=%s\nhost=%s\nport=%s\n' \
  "$DB_USER" "$DB_PASSWORD" "${DB_HOST:-127.0.0.1}" "${DB_PORT:-3306}" > "$CNF"

SQL="$DEST/db-$STAMP.sql.gz"
mariadb-dump --defaults-extra-file="$CNF" --single-transaction --quick \
  --routines --triggers --no-tablespaces "$DB_NAME" | gzip -9 > "$SQL.part"
gzip -t "$SQL.part"
zcat "$SQL.part" | tail -n 1 | grep -q 'Dump completed' || { echo "dump incomplete" >&2; exit 1; }
mv "$SQL.part" "$SQL"

UP="$DEST/uploads-$STAMP.tar.gz"
tar -czf "$UP.part" -C "$APP_DIR" uploads
tar -tzf "$UP.part" > /dev/null
mv "$UP.part" "$UP"

( cd "$DEST" && sha256sum "db-$STAMP.sql.gz" "uploads-$STAMP.tar.gz" > "sha256-$STAMP.txt" )

find "$DEST" -maxdepth 1 -type f \( -name 'db-*' -o -name 'uploads-*' -o -name 'sha256-*' \) -mtime +"$KEEP_DAYS" -delete
find "$DEST" -maxdepth 1 -type f -name '*.part' -delete

echo "backup ok: $SQL $(du -h "$SQL" | cut -f1), $UP $(du -h "$UP" | cut -f1)"

# Off-site copy to Google Drive (rclone remote "gdrive", scope drive.file).
# Skipped if the remote is not configured; a failed upload keeps the local copy
# and exits 3 so systemd marks the run as failed.
REMOTE="${CRM_BACKUP_REMOTE:-gdrive:Backups-CRM}"
export RCLONE_CONFIG=/root/.config/rclone/rclone.conf
REMOTES="$(rclone listremotes 2>/dev/null || true)"
if command -v rclone >/dev/null && grep -qx "${REMOTE%%:*}:" <<<"$REMOTES"; then
  # Copy every backup still kept locally (already-uploaded files are skipped),
  # so days missed by a failed upload are backfilled on the next run.
  if ! rclone copy "$DEST" "$REMOTE" --include "db-*" --include "uploads-*" --include "sha256-*" --retries 3; then
    echo "drive upload FAILED: local copy kept in $DEST" >&2
    exit 3
  fi
  if ! rclone delete "$REMOTE" --min-age "$((KEEP_DAYS + 1))d" --drive-use-trash=false \
       --include "db-*" --include "uploads-*" --include "sha256-*"; then
    echo "drive cleanup FAILED (upload was ok)" >&2
    exit 3
  fi
  echo "drive ok: $REMOTE"
elif [ -f "$RCLONE_CONFIG" ]; then
  echo "drive FAILED: $RCLONE_CONFIG exists but remote ${REMOTE%%:*} is missing" >&2
  exit 3
else
  echo "drive skipped: rclone remote not configured"
fi
