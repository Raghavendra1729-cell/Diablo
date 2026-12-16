#!/usr/bin/env bash
# Deploy one commit on the VM. Run from anywhere inside the repo folder:
#   scripts/deploy.sh <commit> [--allow-empty-index] [--check-proxy]
# <commit> is a full or short sha that exists on origin.
# --allow-empty-index: /ready answers 503 while the Qdrant collection is empty, which is the case until
#   scripts/first-index.sh has run. With this flag that one reason is a warning, not a failure. Use it
#   for the very first deploy only; every later deploy needs /ready to be 200.
# --check-proxy: also asks Caddy on this machine for /health (200) and /metrics (404). It needs
#   DIABLO_ADDRESS to be a plain host name that resolves to a certificate, so leave it off for tests.
# The whole script sits in main() so that the checkout below can replace this file while it runs.
set -euo pipefail

COMPOSE_BIN=(docker compose -f docker-compose.prod.yml)
WAIT_SECONDS="${WAIT_SECONDS:-180}"
ALLOW_EMPTY=0
CHECK_PROXY=0

say() { printf '%s\n' "$*"; }
die() { printf 'deploy: %s\n' "$*" >&2; exit 1; }

compose() { "${COMPOSE_BIN[@]}" "$@"; }

# Reads one value from .env without sourcing it and without printing it.
env_get() {
  { grep -E "^$1=" .env || true; } | tail -n1 | cut -d= -f2- | sed -e 's/^"//' -e 's/"$//' -e "s/^'//" -e "s/'\$//"
}

file_mode() { stat -c '%a' "$1" 2>/dev/null || stat -f '%Lp' "$1"; }

app_container() { compose ps -q diablo 2>/dev/null | head -n1 || true; }

# Healthy, running container -> prints its image tag. Anything else prints nothing.
running_tag() {
  local cid health image
  cid=$(app_container)
  [ -n "$cid" ] || return 0
  health=$(docker inspect -f '{{.State.Health.Status}}' "$cid" 2>/dev/null || true)
  [ "$health" = healthy ] || return 0
  image=$(docker inspect -f '{{.Config.Image}}' "$cid")
  printf '%s' "${image##*:}"
}

ensure_network() {
  local name=${1:-$2}
  docker network inspect "$name" >/dev/null 2>&1 || docker network create "$name" >/dev/null
}

wait_healthy() {
  local deadline=$((SECONDS + WAIT_SECONDS)) cid state health
  while [ "$SECONDS" -lt "$deadline" ]; do
    cid=$(app_container)
    if [ -n "$cid" ]; then
      state=$(docker inspect -f '{{.State.Status}}' "$cid")
      health=$(docker inspect -f '{{.State.Health.Status}}' "$cid")
      [ "$health" = healthy ] && return 0
      case "$state" in
        exited | dead | restarting) say "diablo container is $state"; return 1 ;;
      esac
    fi
    sleep 2
  done
  say "diablo was not healthy after ${WAIT_SECONDS}s"
  return 1
}

# Runs inside the app container, because the prod file publishes no port. Modes:
#   get <path>   exit 0 on 200
#   ready        exit 0 when /ready is 200, 3 when it is 503 only because the collection is empty, else 1
#   version      prints the version /v1/status reports
PROBE='
import json, sys, urllib.error, urllib.request as u
mode = sys.argv[1]
base = "http://localhost:8200"
if mode == "get":
    u.urlopen(base + sys.argv[2], timeout=5)
elif mode == "version":
    print(json.load(u.urlopen(base + "/v1/status", timeout=10))["version"])
else:
    try:
        u.urlopen(base + "/ready", timeout=10)
    except urllib.error.HTTPError as e:
        checks = json.load(e).get("checks", {})
        sys.exit(3 if checks.get("postgres") and checks.get("chunks") == 0 else 1)
'

probe() { compose exec -T diablo python -c "$PROBE" "$@"; }

app_ok() {
  local path=$1
  for _ in 1 2 3 4 5; do
    if probe get "$path" >/dev/null 2>&1; then
      say "ok  $path"
      return 0
    fi
    sleep 2
  done
  say "FAIL $path"
  return 1
}

ready_check() {
  local code=1
  for _ in 1 2 3 4 5; do
    code=0
    probe ready >/dev/null 2>&1 || code=$?
    [ "$code" = 0 ] && break
    sleep 2
  done
  case "$code" in
    0) say "ok  /ready" ;;
    3)
      if [ "$ALLOW_EMPTY" = 1 ]; then
        say "WARN /ready is 503 only because the Qdrant collection is empty; run scripts/first-index.sh"
      else
        say "FAIL /ready: the Qdrant collection is empty (first deploy? use --allow-empty-index, then scripts/first-index.sh)"
        return 1
      fi
      ;;
    *) say "FAIL /ready"; return 1 ;;
  esac
}

version_check() {
  local want=$1 got
  got=$(probe version 2>/dev/null | tr -d '\r\n' || true)
  if [ "$got" = "$want" ]; then
    say "ok  /v1/status version $got"
  else
    say "FAIL /v1/status version is '${got:-none}', wanted $want"
    return 1
  fi
}

smoke_test() {
  app_ok /health || return 1
  ready_check || return 1
  app_ok /v1/status || return 1
  version_check "$1" || return 1
}

proxy_status() {
  curl -sk -o /dev/null -w '%{http_code}' --max-time 5 \
    --resolve "$ADDRESS:$HTTPS_PORT:127.0.0.1" "https://$ADDRESS:$HTTPS_PORT$1" || true
}

proxy_expect() {
  local path=$1 want=$2 got
  for _ in $(seq 1 30); do
    got=$(proxy_status "$path")
    if [ "$got" = "$want" ]; then
      say "ok  caddy $path -> $got"
      return 0
    fi
    sleep 2
  done
  say "FAIL caddy $path -> ${got:-none}, wanted $want"
  return 1
}

# Prometheus reads the metrics token from a file in the gateway checkout. It gets METRICS_TOKEN, which
# opens /metrics only, never the admin key. The file is removed and made again every time, so an old
# one cannot keep looser permissions.
write_prometheus_token() {
  local dir file
  dir="$(env_get GATEWAY_DIR)"
  dir=${dir:-/srv/gateway}/monitoring
  file=$dir/diablo_token
  if [ -d "$dir" ]; then
    rm -f "$file"
    (umask 077; env_get METRICS_TOKEN | tr -d '\n' >"$file")
    chmod 600 "$file"
    # The Prometheus image runs as the user nobody (65534) and could not read a mode 600 file that
    # belongs to us. The owner changes, the mode stays 600. Needs sudo without a password (the
    # Oracle Ubuntu image has it). Prometheus mounts the file by itself, so it is restarted to read the new copy.
    sudo -n chown 65534:65534 "$file" 2>/dev/null ||
      say "WARN could not change the owner of $file (needs sudo without a password), Prometheus may not read it"
    say "wrote the metrics token for Prometheus to the gateway's monitoring folder (mode 600)"
    prom=$(docker ps -q --filter "label=com.docker.compose.service=prometheus" | head -n1 || true)
    if [ -n "$prom" ]; then docker restart "$prom" >/dev/null && say "restarted prometheus so it reads the token"; fi
  else
    say "no $dir, so no Prometheus token written"
  fi
}

start_new() {
  compose build || return 1
  compose up -d --remove-orphans || return 1
  wait_healthy || return 1
  smoke_test "$DIABLO_TAG"
}

roll_back() {
  local previous_tag=$1 previous_rev=$2
  if [ -z "$previous_tag" ]; then
    say "nothing to roll back to: no healthy diablo was running before this deploy"
    return 1
  fi
  say "rolling back to image tag $previous_tag"
  git checkout --quiet --detach "$previous_rev"
  export DIABLO_TAG=$previous_tag
  compose up -d --no-build --remove-orphans || return 1
  wait_healthy || return 1
  smoke_test "$previous_tag"
}

main() {
  local target="" previous_tag="" previous_rev="" commit tag
  for arg in "$@"; do
    case "$arg" in
      --allow-empty-index) ALLOW_EMPTY=1 ;;
      --check-proxy) CHECK_PROXY=1 ;;
      -*) die "unknown option $arg" ;;
      *) [ -z "$target" ] || die "only one commit"; target=$arg ;;
    esac
  done
  [[ "$target" =~ ^[0-9a-f]{7,40}$ ]] || die "usage: scripts/deploy.sh <commit sha> [--allow-empty-index] [--check-proxy]"

  cd "$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"

  [ -f .env ] || die ".env is missing"
  [ "$(file_mode .env)" = 600 ] || die ".env must have mode 600 (chmod 600 .env)"
  command -v docker >/dev/null || die "docker is not installed"
  git diff --quiet HEAD || die "tracked files have local changes, commit or discard them first"

  local name
  for name in ADMIN_KEY METRICS_TOKEN POSTGRES_PASSWORD VISITOR_ID_SALT GATEWAY_KEY DIABLO_ADDRESS; do
    [ -n "$(env_get "$name")" ] || die "$name is empty in .env"
  done
  [ "$(env_get ADMIN_KEY | tr -d '\n' | wc -c)" -ge 32 ] || die "ADMIN_KEY must be at least 32 characters, or /metrics and /admin stay off"
  [ "$(env_get METRICS_TOKEN | tr -d '\n' | wc -c)" -ge 32 ] || die "METRICS_TOKEN must be at least 32 characters, or Diablo ignores it"
  [[ "$(env_get POSTGRES_PASSWORD)" =~ ^[A-Za-z0-9]+$ ]] || die "POSTGRES_PASSWORD must be letters and digits only (it goes into the database URL)"
  ADDRESS=$(env_get DIABLO_ADDRESS)
  HTTPS_PORT=$(env_get CADDY_HTTPS_PORT)
  HTTPS_PORT=${HTTPS_PORT:-443}

  ensure_network "$(env_get EDGE_NETWORK)" edge
  ensure_network "$(env_get MONITOR_NETWORK)" monitor

  previous_rev=$(git rev-parse HEAD)
  previous_tag=$(running_tag)
  if [ -n "$previous_tag" ]; then
    say "running now: diablo-app:$previous_tag"
    # The tag is a commit when this script made it, "local" when someone started it by hand.
    if git rev-parse --verify --quiet "$previous_tag^{commit}" >/dev/null; then
      previous_rev=$(git rev-parse "$previous_tag^{commit}")
    fi
  else
    say "no healthy diablo is running (first deploy), so there is nothing to roll back to"
  fi

  git fetch --quiet origin
  commit=$(git rev-parse --verify --quiet "$target^{commit}") || die "commit $target not found after fetch"
  git checkout --quiet --detach "$commit"
  tag=$(git rev-parse --short=7 "$commit")
  export DIABLO_TAG=$tag
  say "deploying $tag"

  if ! start_new; then
    say "deploy of $tag failed"
    if roll_back "$previous_tag" "$previous_rev"; then
      say "rolled back to $previous_tag, it answers"
    else
      say "rollback did not complete, check: docker compose -f docker-compose.prod.yml logs diablo"
    fi
    exit 1
  fi

  # The app is up. A failure from here on is about Caddy or Prometheus, not about this version, so
  # it does not roll back.
  write_prometheus_token
  if ! scripts/caddy-site.sh; then
    say "diablo $tag is running but its Caddy site is not in place; fix the message above, then run scripts/caddy-site.sh"
    exit 1
  fi
  if [ "$CHECK_PROXY" = 1 ]; then
    proxy_expect /health 200 || exit 1
    proxy_expect /metrics 404 || exit 1
  fi
  say "deployed diablo-app:$tag"
}

main "$@"
