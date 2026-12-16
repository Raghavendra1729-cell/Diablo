#!/usr/bin/env bash
# Dump the Diablo Postgres database to $BACKUP_DIR/diablo/diablo-<UTC time>[-<tag>].dump
#   scripts/backup.sh [--tag pre-deploy]
# BACKUP_DIR defaults to /srv/backups. Exits non-zero if anything fails, so deploy.sh can stop.
#
# Only Postgres is backed up. Qdrant is not: the vectors are rebuilt from GitHub by
# scripts/first-index.sh, so a lost Qdrant volume costs time, not data.
#
# Retention: untagged (nightly) dumps are kept 14 days, tagged ones (pre-deploy) 30 days.
# PG_CONTAINER is only for tests; normally the container is found by its compose labels.
set -euo pipefail
umask 077

APP=diablo
BACKUP_DIR="${BACKUP_DIR:-/srv/backups}"
DEST="$BACKUP_DIR/$APP"
TAG=""

# backups.log, tab separated, the same columns as the gateway's backup.sh:
#   utc app file OK|FAILED detail      (detail is "<size> bytes" or the error)
NAME="-"
log_line() {
  printf '%s\t%s\t%s\t%s\t%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$APP" "$NAME" "$1" "$2" \
    >> "$BACKUP_DIR/backups.log" 2>/dev/null || true
}
die() { printf 'backup: %s\n' "$*" >&2; log_line FAILED "$*"; exit 1; }

while [ $# -gt 0 ]; do
  case "$1" in
    --tag)
      [ $# -ge 2 ] || die "--tag needs a value"
      TAG="$2"
      shift 2
      ;;
    *) die "unknown argument: $1" ;;
  esac
done
if [ -n "$TAG" ] && ! [[ "$TAG" =~ ^[a-z0-9][a-z0-9-]*$ ]]; then
  die "the tag may only have lowercase letters, digits and dashes"
fi

find_container() {
  if [ -n "${PG_CONTAINER:-}" ]; then
    printf '%s' "$PG_CONTAINER"
    return 0
  fi
  local ids
  ids=$(docker ps -q \
    --filter "label=com.docker.compose.project=$APP" \
    --filter "label=com.docker.compose.service=postgres")
  [ -n "$ids" ] || die "no running postgres container for the $APP compose project"
  [ "$(printf '%s\n' "$ids" | wc -l)" -eq 1 ] || die "more than one postgres container matches"
  printf '%s' "$ids"
}

# Reads one variable from the container's environment, without printing the others.
container_env() {
  docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$1" | sed -n "s/^$2=//p" | head -n1
}

CONTAINER=$(find_container)
DB_USER=$(container_env "$CONTAINER" POSTGRES_USER)
DB_NAME=$(container_env "$CONTAINER" POSTGRES_DB)
[ -n "$DB_USER" ] || die "POSTGRES_USER is not set in the container"
[ -n "$DB_NAME" ] || DB_NAME="$DB_USER"

mkdir -p "$DEST"
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
NAME="$APP-$STAMP${TAG:+-$TAG}.dump"
TMP="$DEST/.$NAME.partial"
trap 'rm -f "$TMP"' EXIT

docker exec "$CONTAINER" pg_dump -U "$DB_USER" -d "$DB_NAME" -Fc > "$TMP" || die "pg_dump failed"
[ -s "$TMP" ] || die "the dump is empty"
# A listing that works means the archive has a readable header and table of contents.
docker exec -i "$CONTAINER" pg_restore --list < "$TMP" > /dev/null || die "pg_restore cannot read the new dump"

mv "$TMP" "$DEST/$NAME"
SIZE=$(wc -c < "$DEST/$NAME" | tr -d ' ')

# Old dumps. Untagged names end in Z.dump; tagged ones have the tag after the time.
find "$DEST" -maxdepth 1 -type f -name "$APP-*Z.dump" -mtime +14 -delete
find "$DEST" -maxdepth 1 -type f -name "$APP-*Z-*.dump" -mtime +30 -delete

log_line OK "$SIZE bytes"
printf 'backup: wrote %s (%s bytes)\n' "$DEST/$NAME" "$SIZE"
