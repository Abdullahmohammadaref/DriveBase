#!/bin/bash
# DriveBase backup: database + uploaded files
#
# Daily, by cron (the deploy installs this line if it is missing):
#   0 3 * * * bash /home/ubuntu/drivebase/scripts/backup.sh >> /home/ubuntu/backups/backup.log 2>&1
# Before every deploy (deploy.yml runs it before the database migrations):
#   bash /home/ubuntu/drivebase/scripts/backup.sh pre-deploy
#
# 27 Nov 2026 (full app check A4):
# - daily database copies are kept 30 days, daily media copies 7 days;
# - the first copy of each month goes to monthly/. Monthly database copies are never deleted
#   automatically: invoices and e-invoices live inside the database and must be kept 8 years.
#   Monthly media copies are kept 13 months;
# - pre-deploy database copies are kept 90 days;
# - every database copy is checked (PRAGMA integrity_check) before it counts;
# - copy to another place: install rclone, set it up, and put
#     BACKUP_RCLONE_REMOTE="yourremote:drivebase-backups"
#   into /home/ubuntu/drivebase-backup.env (server only, not in git). Without it the copies stay on
#   this server only, and the script prints a warning.

set -euo pipefail

KIND="${1:-daily}"   # daily | pre-deploy
APP_DIR="/home/ubuntu/drivebase"
BACKUP_DIR="/home/ubuntu/backups"
DB_PATH="$APP_DIR/backend/db.sqlite3"
MEDIA_PATH="$APP_DIR/backend/media"
DATE=$(date +%Y-%m-%d_%H-%M)
MONTH=$(date +%Y-%m)

if [ -f /home/ubuntu/drivebase-backup.env ]; then
  # shellcheck disable=SC1091
  . /home/ubuntu/drivebase-backup.env
fi

mkdir -p "$BACKUP_DIR/monthly" "$BACKUP_DIR/pre-deploy"

echo "[$(date)] Starting $KIND backup..."

if [ ! -f "$DB_PATH" ]; then
  echo "[$(date)] ERROR: no database at $DB_PATH"
  exit 1
fi

if [ "$KIND" = "pre-deploy" ]; then
  DB_COPY="$BACKUP_DIR/pre-deploy/db_$DATE.sqlite3"
else
  DB_COPY="$BACKUP_DIR/db_$DATE.sqlite3"
fi

# SQLite online backup (safe while the app runs). python3 is always on Ubuntu; sqlite3 may not be.
python3 - "$DB_PATH" "$DB_COPY" <<'PY'
import sqlite3, sys
src = sqlite3.connect(sys.argv[1])
dst = sqlite3.connect(sys.argv[2])
src.backup(dst)
dst.close()
src.close()
PY

CHECK=$(python3 - "$DB_COPY" <<'PY'
import sqlite3, sys
print(sqlite3.connect(sys.argv[1]).execute('PRAGMA integrity_check').fetchone()[0])
PY
)
if [ "$CHECK" != "ok" ]; then
  echo "[$(date)] ERROR: the database copy failed its check: $CHECK"
  exit 1
fi
echo "[$(date)] Database copied and checked: $DB_COPY"

if [ "$KIND" = "daily" ]; then
  MEDIA_COPY="$BACKUP_DIR/media_$DATE.tar.gz"
  tar -czf "$MEDIA_COPY" -C "$(dirname "$MEDIA_PATH")" "$(basename "$MEDIA_PATH")"
  echo "[$(date)] Media copied"

  # The first backup of each month is kept
  if [ ! -f "$BACKUP_DIR/monthly/db_$MONTH.sqlite3" ]; then
    cp "$DB_COPY" "$BACKUP_DIR/monthly/db_$MONTH.sqlite3"
    cp "$MEDIA_COPY" "$BACKUP_DIR/monthly/media_$MONTH.tar.gz"
    echo "[$(date)] Monthly copy kept: $MONTH"
  fi

  find "$BACKUP_DIR" -maxdepth 1 -name "db_*.sqlite3" -mtime +30 -delete
  find "$BACKUP_DIR" -maxdepth 1 -name "media_*.tar.gz" -mtime +7 -delete
  find "$BACKUP_DIR/monthly" -name "media_*.tar.gz" -mtime +400 -delete
fi

find "$BACKUP_DIR/pre-deploy" -name "db_*.sqlite3" -mtime +90 -delete

# Copy to another place (a failure here does not stop a deploy, but it is printed)
if [ -n "${BACKUP_RCLONE_REMOTE:-}" ] && command -v rclone >/dev/null 2>&1; then
  if rclone copy "$BACKUP_DIR" "$BACKUP_RCLONE_REMOTE" --exclude "backup.log"; then
    echo "[$(date)] Copied to $BACKUP_RCLONE_REMOTE"
  else
    echo "[$(date)] WARNING: the copy to $BACKUP_RCLONE_REMOTE failed"
  fi
else
  echo "[$(date)] WARNING: this script made no copy outside this server (set BACKUP_RCLONE_REMOTE and install rclone)."
  echo "[$(date)] WARNING: unless another job uploads $BACKUP_DIR (for example to Backblaze), a lost server loses these backups too."
fi

echo "[$(date)] Done. Backup size: $(du -sh "$BACKUP_DIR" | cut -f1)"
