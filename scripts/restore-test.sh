#!/usr/bin/env bash
# Restore the newest Diablo dump into a throwaway Postgres and compare row counts with the live database.
#   scripts/restore-test.sh [--exact] [path/to/file.dump]
# Without a path it takes the newest file in $BACKUP_DIR/diablo (BACKUP_DIR defaults to /srv/backups).
# The throwaway container has no network and is removed at the end, pass or fail.
#
# The live database moves on after the dump was taken, so counts are compared like this:
#   repos, index_jobs   rows are never deleted by the app, so the restore may have fewer rows than live
#                       but never more, and it must not be empty when live is not
#   traces, webhook_events   the app prunes old rows, so these only have to be readable
# --exact wants the same count in every table; use it right after a backup, when nothing has changed.
# PG_CONTAINER is only for tests; normally the live container is found by its compose labels.
# Exit codes: 0 restored and counts fine; 1 anything wrong.
set -euo pipefail

APP=diablo
BACKUP_DIR="${BACKUP_DIR:-/srv/backups}"
POSTGRES_IMAGE="${POSTGRES_IMAGE:-postgres:16.16-alpine}"
GROWING_TABLES=(repos index_jobs)
PRUNED_TABLES=(traces webhook_events)
EXACT=0
DUMP=""
SCRATCH=""

die() { printf 'restore-test: %s\n' "$*" >&2; exit 1; }

while [ $# -gt 0 ]; do
  case "$1" in
    --exact) EXACT=1; shift ;;
    -*) die "unknown argument: $1" ;;
    *) DUMP="$1"; shift ;;
  esac
done

if [ -z "$DUMP" ]; then
  DUMP=$(find "$BACKUP_DIR/$APP" -maxdepth 1 -type f -name "$APP-*.dump" 2>/dev/null | sort | tail -n1)
  [ -n "$DUMP" ] || die "no dump found in $BACKUP_DIR/$APP"
fi
[ -s "$DUMP" ] || die "$DUMP is missing or empty"

live_container() {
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

container_env() {
  docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$1" | sed -n "s/^$2=//p" | head -n1
}

cleanup() {
  [ -z "$SCRATCH" ] || docker rm -f "$SCRATCH" > /dev/null 2>&1 || true
}
trap cleanup EXIT

LIVE=$(live_container)
LIVE_USER=$(container_env "$LIVE" POSTGRES_USER)
LIVE_DB=$(container_env "$LIVE" POSTGRES_DB)
[ -n "$LIVE_USER" ] || die "POSTGRES_USER is not set in the live container"
[ -n "$LIVE_DB" ] || LIVE_DB="$LIVE_USER"

live_count() { docker exec "$LIVE" psql -U "$LIVE_USER" -d "$LIVE_DB" -Atc "select count(*) from $1"; }
scratch_count() { docker exec "$SCRATCH" psql -U postgres -d restore_test -Atc "select count(*) from $1"; }

printf 'restore-test: dump %s\n' "$DUMP"
SCRATCH=$(docker run -d --network none \
  -e POSTGRES_PASSWORD=throwaway -e POSTGRES_DB=restore_test "$POSTGRES_IMAGE")

# The image starts a temporary server to run its init, stops it, then starts the real one.
# The second "ready" line in the log means the real one is up.
ready=0
for _ in $(seq 1 60); do
  if [ "$(docker logs "$SCRATCH" 2>&1 | grep -c 'ready to accept connections')" -ge 2 ]; then
    ready=1
    break
  fi
  sleep 1
done
[ "$ready" -eq 1 ] || die "the throwaway postgres did not start"

if ! docker exec -i "$SCRATCH" pg_restore --no-owner -U postgres -d restore_test < "$DUMP"; then
  die "pg_restore failed, so the dump is damaged or incomplete"
fi

failed=0
printf '%-16s %10s %10s\n' table restored live
for t in "${GROWING_TABLES[@]}" "${PRUNED_TABLES[@]}"; do
  if ! r=$(scratch_count "$t" 2>/dev/null); then
    printf '%-16s %10s %10s  MISSING in the restore\n' "$t" - -
    failed=1
    continue
  fi
  l=$(live_count "$t")
  note=ok
  if [ "$EXACT" -eq 1 ]; then
    [ "$r" -eq "$l" ] || note="MISMATCH (exact wanted)"
  else
    case " ${GROWING_TABLES[*]} " in
      *" $t "*)
        if [ "$r" -gt "$l" ]; then note="MISMATCH (more rows than live)"; fi
        if [ "$r" -eq 0 ] && [ "$l" -gt 0 ]; then note="MISMATCH (restore is empty)"; fi
        ;;
    esac
  fi
  [ "$note" = ok ] || failed=1
  printf '%-16s %10s %10s  %s\n' "$t" "$r" "$l" "$note"
done

[ "$failed" -eq 0 ] || die "FAILED"
printf 'restore-test: OK\n'
