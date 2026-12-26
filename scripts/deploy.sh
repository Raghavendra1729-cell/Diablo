#!/usr/bin/env bash
# Deploy one image of Diablo on the VM. CI builds and scans the image once and pushes it to GHCR; this
# script only pulls it by reference and swaps the container. Normally it is started by
# /usr/local/bin/vm-deploy (the ssh forced command), which has already checked the commit out. Run by hand:
#   scripts/deploy.sh <commit> --image <ref> [--allow-older] [--allow-empty-index] [--check-proxy]
# <commit> is a full or short sha that exists on origin. <ref> is ghcr.io/raghavendra1729-cell/diablo with
# @sha256:<64 hex> or :sha-<40 hex>. A local diablo-app:<sha7> image from the old build-on-the-VM
# days is accepted too, but only together with --allow-older (it is a rollback target).
# --allow-older: deploy a commit that is older than the one running (a rollback). Without it that is refused.
# --allow-empty-index: /ready answers 503 while the Qdrant collection is empty, which is the case until
#   scripts/first-index.sh has run. With this flag that one reason is a warning, not a failure. Use it
#   for the very first deploy only; every later deploy needs /ready to be 200.
# --check-proxy: also asks Caddy on this machine for /health (200) and /metrics (404). It needs
#   DIABLO_ADDRESS to be a plain host name that resolves to a certificate, so leave it off for tests.
# Exit codes: 0 deployed; 1 failed and rolled back to the version that ran before; 2 failed and the
#   rollback failed too (or there was nothing to roll back to); 3 refused, nothing was touched;
#   4 deployed and healthy, but the step after it (Caddy site, proxy check) failed; no rollback.
# State is kept in $STATE_DIR (default /srv/deploy): diablo.state (current= and previous= lines, each
#   "<sha> <image ref>"), deploy.lock (shared with the gateway's deploy, so the two never overlap) and
#   deploys.log. $BACKUP_DIR (default /srv/backups) is where scripts/backup.sh writes.
# The whole script sits in main() so that a checkout can replace this file while it runs.
set -euo pipefail
trap '' HUP

STATE_DIR="${STATE_DIR:-/srv/deploy}"
BACKUP_DIR="${BACKUP_DIR:-/srv/backups}"
export BACKUP_DIR
LOCK_WAIT="${LOCK_WAIT:-900}"
APP=diablo
IMAGE_REPO=ghcr.io/raghavendra1729-cell/diablo
LEGACY_REPO=diablo-app
KEEP_IMAGES=3
MIGRATIONS_DIR=backend/src/db/migrations
STATE_FILE="$STATE_DIR/$APP.state"

COMPOSE_BIN=(docker compose -f docker-compose.prod.yml)
WAIT_SECONDS="${WAIT_SECONDS:-180}"
ALLOW_EMPTY=0
ALLOW_OLDER=0
CHECK_PROXY=0

say() { printf '%s\n' "$*"; }
# Used only before anything on the host has been changed: exit 3 means "refused, nothing touched".
die() { printf 'deploy: %s\n' "$*" >&2; exit 3; }

compose() { "${COMPOSE_BIN[@]}" "$@"; }

# Reads one value from .env without sourcing it and without printing it.
env_get() {
  { grep -E "^$1=" .env || true; } | tail -n1 | cut -d= -f2- | sed -e 's/^"//' -e 's/"$//' -e "s/^'//" -e "s/'\$//"
}

file_mode() { stat -c '%a' "$1" 2>/dev/null || stat -f '%Lp' "$1"; }

app_container() { compose ps -q diablo 2>/dev/null | head -n1 || true; }

# Healthy, running container -> prints its image reference. Anything else prints nothing.
running_image() {
  local cid health
  cid=$(app_container)
  [ -n "$cid" ] || return 0
  health=$(docker inspect -f '{{.State.Health.Status}}' "$cid" 2>/dev/null || true)
  [ "$health" = healthy ] || return 0
  docker inspect -f '{{.Config.Image}}' "$cid"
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
  local dir file prom
  dir="$(env_get GATEWAY_DIR)"
  dir=${dir:-/srv/gateway}/monitoring
  file=$dir/diablo_token
  if [ -d "$dir" ]; then
    # The new version is already running here, so nothing in this function may end the script: WARN and go on.
    if ! { rm -f "$file" && (umask 077; env_get METRICS_TOKEN | tr -d '\n' >"$file") && chmod 600 "$file"; }; then
      say "WARN could not write $file, Prometheus may not be able to scrape Diablo"
      return 0
    fi
    # The Prometheus image runs as the user nobody (65534) and could not read a mode 600 file that
    # belongs to us. The owner changes, the mode stays 600. Needs sudo without a password (the
    # Oracle Ubuntu image has it). Prometheus mounts the file by itself, so it is restarted to read the new copy.
    sudo -n chown 65534:65534 "$file" 2>/dev/null ||
      say "WARN could not change the owner of $file (needs sudo without a password), Prometheus may not read it"
    say "wrote the metrics token for Prometheus to the gateway's monitoring folder (mode 600)"
    prom=$(docker ps -q --filter "label=com.docker.compose.service=prometheus" | head -n1 || true)
    if [ -n "$prom" ]; then
      if docker restart "$prom" >/dev/null; then
        say "restarted prometheus so it reads the token"
      else
        say "WARN could not restart prometheus, restart it by hand so it reads the token"
      fi
    fi
  else
    say "no $dir, so no Prometheus token written"
  fi
}


# ---- image and state helpers ----

image_id() { docker image inspect -f '{{.Id}}' "$1" 2>/dev/null || true; }

# The GIT_SHA the image was built with (the Dockerfile bakes it in as an env var).
image_version() {
  docker image inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$1" 2>/dev/null | sed -n 's/^GIT_SHA=//p' | head -n1
}

valid_ref() {
  [[ "$1" =~ ^ghcr\.io/raghavendra1729-cell/diablo(@sha256:[0-9a-f]{64}|:sha-[0-9a-f]{40})$ ]] && return 0
  [[ "$1" =~ ^diablo-app:[0-9a-f]{7}$ ]]
}

# fetch_image <ref> [sha]. Makes the image available on this host. A registry image is pulled. If the pull
# fails the deploy is refused, except for a rollback (--allow-older), which may use a copy that is
# already on the disk. A local diablo-app image has to be there already.
fetch_image() {
  local ref=$1 sha=${2:-}
  case "$ref" in
    "$IMAGE_REPO"*)
      if docker pull --quiet "$ref" >/dev/null; then
        say "pulled $ref"
        return 0
      fi
      if [ "$ALLOW_OLDER" = 1 ] && [ -n "$(image_id "$ref")" ]; then
        say "WARN could not pull $ref, using the copy on this host"
        return 0
      fi
      return 1
      ;;
    *) [ -n "$(image_id "$ref")" ] ;;
  esac
}

# tag_checked <ref> <full sha>. An image pulled by digest has no tag, so give it one: that keeps it listed under
# its repository and out of the way of "docker image prune". Only when its baked-in GIT_SHA is that commit,
# so a local sha- tag never names an image that was built from something else.
tag_checked() {
  [[ "$1" == *@sha256:* ]] || return 0
  [ "$(image_version "$1")" = "${2:0:7}" ] || return 0
  docker tag "$1" "$IMAGE_REPO:sha-$2"
}

state_get() {
  [ -f "$STATE_FILE" ] || return 0
  { grep -E "^$1=" "$STATE_FILE" || true; } | tail -n1 | cut -d= -f2-
}

# write_state <current "sha ref"> <previous "sha ref", or empty>. Written to a temp file and moved over.
write_state() {
  local tmp
  tmp=$(mktemp "$STATE_FILE.XXXXXX")
  printf 'current=%s\n' "$1" >"$tmp"
  [ -z "$2" ] || printf 'previous=%s\n' "$2" >>"$tmp"
  chmod 644 "$tmp"
  mv -f "$tmp" "$STATE_FILE"
}

# log_result <result>. One TSV line: utc app sha ref result seconds commit_time.
log_result() {
  local ctime
  ctime=$(git show -s --format=%cI "$COMMIT" 2>/dev/null || echo -)
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$APP" "$COMMIT" "$TARGET_REF" "$1" \
    "$((SECONDS - START))" "${ctime:--}" >>"$STATE_DIR/deploys.log" || say "WARN could not write $STATE_DIR/deploys.log"
}

# Keeps the newest $KEEP_IMAGES images of each repository, and never the images given as arguments (the one
# that runs and the ones a rollback would use). Then drops untagged leftovers.
prune_images() {
  local protect="" ref repo id n
  for ref in "$@"; do [ -z "$ref" ] || protect="$protect $(image_id "$ref")"; done
  for repo in "$IMAGE_REPO" "$LEGACY_REPO"; do
    n=0
    while read -r id; do
      [ -n "$id" ] || continue
      n=$((n + 1))
      [ "$n" -gt "$KEEP_IMAGES" ] || continue
      case "$protect " in *" $id "*) continue ;; esac
      if docker rmi -f "$id" >/dev/null 2>&1; then say "removed old image $id"; fi
    done < <(docker images --no-trunc --format '{{.ID}}' "$repo" 2>/dev/null | awk '!seen[$0]++')
  done
  docker image prune -f >/dev/null 2>&1 || true
}

# ---- start and roll back ----

# start_image <ref> <sha7>: replaces the container with the image, waits for health, runs the smoke test.
start_image() {
  export DIABLO_IMAGE=$1
  # An old diablo-app:<sha7> image runs from its own commit's compose file, which reads DIABLO_TAG.
  case "$1" in "$LEGACY_REPO":*) export DIABLO_TAG=${1##*:} ;; esac
  compose up -d --no-build --pull never --remove-orphans || return 1
  wait_healthy || return 1
  smoke_test "$2"
}

# roll_back <sha> <ref>. The checkout goes back too, so the compose file is the one that version used.
roll_back() {
  local sha=$1 ref=$2
  if [ -z "$ref" ]; then
    say "nothing to roll back to: no healthy diablo was running before this deploy"
    return 1
  fi
  say "rolling back to ${sha:0:7} ($ref)"
  if [ -n "$sha" ] && git cat-file -e "$sha^{commit}" 2>/dev/null; then
    git checkout --quiet --detach "$sha" || return 1
  fi
  ALLOW_OLDER=1
  fetch_image "$ref" "$sha" || { say "the image $ref is not on this host and could not be pulled"; return 1; }
  if [[ "$ref" == "$IMAGE_REPO"* ]] && [ "$(image_version "$ref")" != "${sha:0:7}" ]; then
    say "the image $ref says it was built from '$(image_version "$ref")', not ${sha:0:7}"
    return 1
  fi
  start_image "$ref" "${sha:0:7}"
}

main() {
  local target="" got name arg cur prev
  local cur_sha="" cur_ref="" prev_sha="" prev_ref=""
  TARGET_REF=""
  while [ "$#" -gt 0 ]; do
    arg=$1
    case "$arg" in
      --allow-empty-index) ALLOW_EMPTY=1 ;;
      --allow-older) ALLOW_OLDER=1 ;;
      --check-proxy) CHECK_PROXY=1 ;;
      --image) shift; [ "$#" -gt 0 ] || die "--image needs a value"; TARGET_REF=$1 ;;
      -*) die "unknown option $arg" ;;
      *) [ -z "$target" ] || die "only one commit"; target=$arg ;;
    esac
    shift
  done
  [[ "$target" =~ ^[0-9a-f]{7,40}$ ]] && [ -n "$TARGET_REF" ] ||
    die "usage: scripts/deploy.sh <commit sha> --image <ref> [--allow-older] [--allow-empty-index] [--check-proxy]"
  valid_ref "$TARGET_REF" || die "image reference $TARGET_REF is not one of mine"
  case "$TARGET_REF" in
    "$LEGACY_REPO":*) [ "$ALLOW_OLDER" = 1 ] || die "$TARGET_REF is a local rollback image, it needs --allow-older" ;;
  esac

  cd "$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"

  [ -f .env ] || die ".env is missing"
  [ "$(file_mode .env)" = 600 ] || die ".env must have mode 600 (chmod 600 .env)"
  command -v docker >/dev/null || die "docker is not installed"
  command -v flock >/dev/null || die "flock is not installed"
  git diff --quiet HEAD || die "tracked files have local changes, commit or discard them first"
  [ -d "$STATE_DIR" ] || die "$STATE_DIR does not exist (scripts/vm-setup.sh makes it)"

  for name in ADMIN_KEY METRICS_TOKEN POSTGRES_PASSWORD VISITOR_ID_SALT GATEWAY_KEY DIABLO_ADDRESS; do
    [ -n "$(env_get "$name")" ] || die "$name is empty in .env"
  done
  [ "$(env_get ADMIN_KEY | tr -d '\n' | wc -c)" -ge 32 ] || die "ADMIN_KEY must be at least 32 characters, or /metrics and /admin stay off"
  [ "$(env_get METRICS_TOKEN | tr -d '\n' | wc -c)" -ge 32 ] || die "METRICS_TOKEN must be at least 32 characters, or Diablo ignores it"
  [[ "$(env_get POSTGRES_PASSWORD)" =~ ^[A-Za-z0-9]+$ ]] || die "POSTGRES_PASSWORD must be letters and digits only (it goes into the database URL)"
  ADDRESS=$(env_get DIABLO_ADDRESS)
  HTTPS_PORT=$(env_get CADDY_HTTPS_PORT)
  HTTPS_PORT=${HTTPS_PORT:-443}

  # One deploy at a time on the whole host, gateway or Diablo. The lock goes when this process ends.
  exec 9>"$STATE_DIR/deploy.lock"
  say "waiting for the deploy lock (up to ${LOCK_WAIT}s)"
  flock -w "$LOCK_WAIT" 9 || die "another deploy held the lock for more than ${LOCK_WAIT}s"
  START=$SECONDS

  COMMIT=$(git rev-parse --verify --quiet "$target^{commit}" 2>/dev/null) || {
    git fetch --quiet origin || true
    COMMIT=$(git rev-parse --verify --quiet "$target^{commit}") || die "commit $target not found, even after fetch"
  }

  # What runs now: the state file, or, on the first deploy with this scheme, the container that is running
  # (an old diablo-app:<sha7> image, which stays a valid rollback target).
  cur=$(state_get current)
  prev=$(state_get previous)
  if [ -n "$cur" ]; then cur_sha=${cur%% *}; cur_ref=${cur#* }; fi
  if [ -n "$prev" ]; then prev_sha=${prev%% *}; prev_ref=${prev#* }; fi
  if [ -z "$cur" ]; then
    cur_ref=$(running_image)
    if [[ "$cur_ref" == "$LEGACY_REPO":* ]]; then
      say "no state file; running now: $cur_ref"
      cur_sha=${cur_ref##*:}
      cur_sha=$(git rev-parse --verify --quiet "$cur_sha^{commit}" 2>/dev/null || echo "$cur_sha")
      prev_sha=$cur_sha
      prev_ref=$cur_ref
    else
      cur_ref=""
      say "no state file and no recognised diablo is running (first deploy), so there is nothing to roll back to"
    fi
  fi
  # The next "previous" is what runs now. Deploying the same commit again leaves the old "previous" alone,
  # so that a rollback never points at the version it just replaced.
  if [ -n "$cur_ref" ] && [ "$cur_sha" != "$COMMIT" ]; then
    prev_sha=$cur_sha
    prev_ref=$cur_ref
  fi

  if [ -n "$cur_sha" ] && [ "$cur_sha" != "$COMMIT" ] && git cat-file -e "$cur_sha^{commit}" 2>/dev/null &&
    git merge-base --is-ancestor "$COMMIT" "$cur_sha"; then
    if [ "$ALLOW_OLDER" != 1 ]; then
      log_result refused
      die "${COMMIT:0:7} is older than the running ${cur_sha:0:7}; use --allow-older for a rollback"
    fi
  fi

  say "deploying ${COMMIT:0:7} ($TARGET_REF)"
  # Nothing on the host has changed up to here, so a failure in this block is a plain refusal.
  if ! fetch_image "$TARGET_REF" "$COMMIT"; then
    log_result refused
    die "could not get $TARGET_REF, nothing was changed"
  fi
  got=$(image_version "$TARGET_REF")
  if [ "$got" != "${COMMIT:0:7}" ]; then
    log_result refused
    die "the image says it was built from '${got:-nothing}', not ${COMMIT:0:7}; nothing was changed"
  fi
  tag_checked "$TARGET_REF" "$COMMIT"
  if [ "$(git rev-parse HEAD)" != "$COMMIT" ]; then
    git checkout --quiet --detach "$COMMIT" || die "could not check out ${COMMIT:0:7}"
  fi

  # A migration runs when the new version starts and a rollback does not undo it, so take a dump first.
  if [ -n "$cur_sha" ]; then
    if [ ! -f scripts/backup.sh ]; then
      say "WARN scripts/backup.sh is not there, so no backup before this deploy"
    elif ! git cat-file -e "$cur_sha^{commit}" 2>/dev/null || ! git diff --quiet "$cur_sha" "$COMMIT" -- "$MIGRATIONS_DIR"; then
      say "the migrations changed, taking a backup first"
      if ! bash scripts/backup.sh --tag pre-deploy; then
        log_result refused
        die "the backup failed, nothing was changed"
      fi
    fi
  fi

  ensure_network "$(env_get EDGE_NETWORK)" edge
  ensure_network "$(env_get MONITOR_NETWORK)" monitor

  if ! start_image "$TARGET_REF" "${COMMIT:0:7}"; then
    say "deploy of ${COMMIT:0:7} failed"
    if roll_back "$cur_sha" "$cur_ref"; then
      say "rolled back to ${cur_sha:0:7}, it answers"
      log_result rolled-back
      exit 1
    fi
    say "rollback did not complete, check: docker compose -f docker-compose.prod.yml logs diablo"
    log_result rollback-failed
    exit 2
  fi

  # The new version answers. Tag it, remember it, tidy the old images.
  docker tag "$TARGET_REF" diablo:current
  write_state "$COMMIT $TARGET_REF" "${prev_ref:+$prev_sha $prev_ref}"
  prune_images "$TARGET_REF" "$prev_ref" "$cur_ref"
  log_result ok

  # A failure from here on is about Caddy or Prometheus, not about this version, so it does not roll back.
  # Prometheus only warns. Caddy and the proxy check exit 4: the app is running the new version.
  write_prometheus_token
  if ! scripts/caddy-site.sh; then
    say "diablo ${COMMIT:0:7} is running but its Caddy site is not in place; fix the message above, then run scripts/caddy-site.sh"
    exit 4
  fi
  if [ "$CHECK_PROXY" = 1 ]; then
    proxy_expect /health 200 || exit 4
    proxy_expect /metrics 404 || exit 4
  fi
  say "deployed diablo ${COMMIT:0:7} ($TARGET_REF)"
}

main "$@"; exit 0
