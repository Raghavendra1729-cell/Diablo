#!/usr/bin/env bash
# The first fill of the index, run once after the first deploy (scripts/deploy.sh <sha> --allow-empty-index):
#   scripts/first-index.sh [--without-token]
# It runs `python -m src.indexing.cli rebuild --now` inside the app container: every repo in
# repos.yaml at its head, rows recorded in Postgres. This can take a long time and the time is not
# measured, so run it where a dropped ssh session does not kill it:
#   nohup scripts/first-index.sh > first-index.log 2>&1 &
# GITHUB_TOKEN must be set in .env: without one GitHub allows 60 requests an hour and the run stops.
# --without-token runs anyway. Safe to run again: files whose blob sha is already stored are skipped.
set -euo pipefail

die() { printf 'first-index: %s\n' "$*" >&2; exit 1; }

env_get() {
  { grep -E "^$1=" .env || true; } | tail -n1 | cut -d= -f2- | sed -e 's/^"//' -e 's/"$//' -e "s/^'//" -e "s/'\$//"
}

without_token=0
for arg in "$@"; do
  case "$arg" in
    --without-token) without_token=1 ;;
    *) die "usage: scripts/first-index.sh [--without-token]" ;;
  esac
done

cd "$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
[ -f .env ] || die ".env is missing"
if [ -z "$(env_get GITHUB_TOKEN)" ] && [ "$without_token" = 0 ]; then
  die "GITHUB_TOKEN is empty in .env (60 GitHub requests an hour is not enough); set it, or pass --without-token"
fi

compose() { docker compose -f docker-compose.prod.yml "$@"; }

[ -n "$(compose ps -q diablo 2>/dev/null | head -n1 || true)" ] || die "the diablo container is not running: deploy first"

echo "indexing, started $(date -u +%H:%M:%SZ)"
compose exec -T diablo python -m src.indexing.cli rebuild --now
echo "indexing finished $(date -u +%H:%M:%SZ)"
compose exec -T diablo python -c "
import json, sys, urllib.error, urllib.request as u
try:
    body = u.urlopen('http://localhost:8200/ready', timeout=10).read()
except urllib.error.HTTPError as e:
    body = e.read()
print('/ready says', json.loads(body)['checks'])
"
