#!/bin/bash
# Daily MongoDB backup with rotation.
#   backup.sh daemon            run forever: one backup a day at BACKUP_TIME
#   backup.sh now               take a backup immediately
#   backup.sh list              list stored backups
#   backup.sh verify [FILE]     validate an archive (default: newest) without restoring
#   backup.sh restore FILE      restore into MONGO_DB, replacing existing collections (asks to confirm; --yes skips)
set -uo pipefail

BACKUP_DIR="${BACKUP_DIR:-/backups}"
RETENTION="${BACKUP_RETENTION:-30}"
MIN_FREE_GB="${BACKUP_MIN_FREE_GB:-5}"
BACKUP_TIME="${BACKUP_TIME:-02:30}"
PREFIX="mathub"
log() { echo "$(date '+%Y-%m-%d %H:%M:%S') [backup] $*"; }

archives() { ls -1 "$BACKUP_DIR"/${PREFIX}-*.archive.gz 2>/dev/null | sort; }

free_gb() { df -Pk "$BACKUP_DIR" | awk 'NR==2 {printf "%d", $4/1024/1024}'; }

rotate() {
  local n; n=$(archives | wc -l)
  if [ "$n" -gt "$RETENTION" ]; then
    archives | head -n $((n - RETENTION)) | while read -r f; do
      log "rotating out $(basename "$f")"; rm -f -- "$f" "$f.sha256"
    done
  fi
}

verify_file() {
  local f="$1"
  [ -s "$f" ] || { log "ERROR: $f missing or empty"; return 1; }
  if [ -f "$f.sha256" ]; then
    (cd "$(dirname "$f")" && sha256sum -c --quiet "$(basename "$f").sha256") || { log "ERROR: checksum mismatch for $f"; return 1; }
  fi
  gzip -t "$f" || { log "ERROR: $f is not a valid gzip stream"; return 1; }
  # parses the whole archive without writing anything
  mongorestore --uri="$MONGO_URI" --archive="$f" --gzip --dryRun --quiet >/dev/null 2>&1 \
    || { log "ERROR: mongorestore could not read $f"; return 1; }
}

do_backup() {
  mkdir -p "$BACKUP_DIR"
  local free; free=$(free_gb)
  if [ "$free" -lt "$MIN_FREE_GB" ]; then
    log "ERROR: only ${free} GB free in $BACKUP_DIR (need >= ${MIN_FREE_GB}); skipping so old copies are not lost"
    return 1
  fi
  local stamp out tmp
  stamp=$(date '+%Y-%m-%d_%H%M'); out="$BACKUP_DIR/${PREFIX}-${stamp}.archive.gz"; tmp="$out.partial"
  log "dumping ${MONGO_DB:-all databases} -> $(basename "$out")"
  if ! mongodump --uri="$MONGO_URI" --archive="$tmp" --gzip --quiet; then
    log "ERROR: mongodump failed"; rm -f -- "$tmp"; return 1
  fi
  mv -- "$tmp" "$out"
  (cd "$BACKUP_DIR" && sha256sum "$(basename "$out")" > "$(basename "$out").sha256")
  if ! verify_file "$out"; then mv -- "$out" "$out.CORRUPT"; return 1; fi
  touch "$BACKUP_DIR/.last_ok"
  rotate
  log "ok: $(du -h "$out" | cut -f1), $(archives | wc -l) copies kept (retention $RETENTION), $(free_gb) GB free"
}

seconds_until() {   # seconds until the next HH:MM
  local now target
  now=$(date +%s); target=$(date -d "today $1" +%s)
  [ "$target" -le "$now" ] && target=$(date -d "tomorrow $1" +%s)
  echo $((target - now))
}

case "${1:-daemon}" in
  daemon)
    log "started: daily at $BACKUP_TIME, keeping $RETENTION copies in $BACKUP_DIR"
    while true; do
      sleep "$(seconds_until "$BACKUP_TIME")"
      do_backup || log "backup FAILED - will retry tomorrow (check the logs above)"
      sleep 61
    done ;;
  now)    do_backup ;;
  list)   archives | while read -r f; do printf '%s  %s\n' "$(du -h "$f" | cut -f1)" "$(basename "$f")"; done ;;
  verify)
    f="${2:-$(archives | tail -n 1)}"; [ -n "$f" ] || { log "no backups found"; exit 1; }
    [ -f "$f" ] || f="$BACKUP_DIR/$f"
    verify_file "$f" && log "verified $(basename "$f")" ;;
  restore)
    f="${2:-}"; [ -n "$f" ] || { echo "usage: restore FILE [--yes]"; exit 2; }
    [ -f "$f" ] || f="$BACKUP_DIR/$f"
    verify_file "$f" || exit 1
    if [ "${3:-}" != "--yes" ]; then
      read -r -p "Replace ALL data in '${MONGO_DB}' with $(basename "$f")? Type RESTORE to continue: " ans
      [ "$ans" = "RESTORE" ] || { echo "aborted"; exit 1; }
    fi
    log "restoring $(basename "$f") into ${MONGO_DB}"
    mongorestore --uri="$MONGO_URI" --archive="$f" --gzip --drop --nsInclude="${MONGO_DB}.*" \
      && log "restore complete - restart the api container so it reloads the dataset: docker compose restart api" ;;
  *) echo "usage: $0 {daemon|now|list|verify [FILE]|restore FILE [--yes]}"; exit 2 ;;
esac
