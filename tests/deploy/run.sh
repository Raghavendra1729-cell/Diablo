#!/usr/bin/env bash
# Tests for scripts/deploy.sh and scripts/caddy-site.sh without a VM.
#
#   tests/deploy/run.sh
#
# Runs with bash 3.2 or newer and git, on Ubuntu and on macOS (which has no flock, so a small one in
# fake-bin takes its place there).
# What is real: git (a small throwaway repo with three commits and an origin), the two scripts as they
# are in this tree, the state file, deploys.log and the Caddy site file they write.
# What is fake: docker, sudo, curl and sleep (tests/deploy/fake-bin).
# So this checks the decisions the scripts make, not that Docker or Caddy do what they are told.
# shellcheck disable=SC2317,SC2329  # the small check functions are called through check()
set -euo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
SRC=$(cd "$HERE/../.." && pwd)
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

# Nothing from the caller's shell may change what the scripts do.
unset DIABLO_ADDRESS DIABLO_IMAGE GATEWAY_DIR CADDY_SITES_DIR CADDY_CONTAINER GATEWAY_PROJECT
unset LOCK_WAIT WAIT_SECONDS
export FAKE="$WORK/fake"
export STATE_DIR="$WORK/state"
export BACKUP_DIR="$WORK/backups"
export GIT_AUTHOR_NAME=test GIT_AUTHOR_EMAIL=test@example.com
export GIT_COMMITTER_NAME=test GIT_COMMITTER_EMAIL=test@example.com
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1

mkdir -p "$WORK/bin"
for tool in docker sleep sudo curl; do ln -s "$HERE/fake-bin/$tool" "$WORK/bin/$tool"; done
command -v flock >/dev/null || ln -s "$HERE/fake-bin/flock" "$WORK/bin/flock"
export PATH="$WORK/bin:$PATH"

APP_DIR="$WORK/srv/diablo"
GATEWAY="$WORK/srv/gateway"
SITE="$GATEWAY/caddy-sites/diablo.caddy"
TOKEN="$GATEWAY/monitoring/diablo_token"
REPO=ghcr.io/raghavendra1729-cell/diablo
FAILED=0
OUT="$WORK/out"
CODE=0

# --- a throwaway origin with three commits, and the "VM" clone of it -------------------------

commit_tree() { # message
  git -C "$WORK/origin" add -A
  git -C "$WORK/origin" commit --quiet -m "$1"
  git -C "$WORK/origin" rev-parse HEAD
}

mkdir -p "$WORK/origin/scripts" "$WORK/origin/caddy-sites" "$FAKE" "$STATE_DIR" \
  "$GATEWAY/caddy-sites" "$GATEWAY/monitoring"
git -C "$WORK/origin" init --quiet
cp "$SRC/scripts/deploy.sh" "$SRC/scripts/caddy-site.sh" "$WORK/origin/scripts/"
cp "$SRC/caddy-sites/diablo.caddy.template" "$WORK/origin/caddy-sites/"
echo "services: {}" >"$WORK/origin/docker-compose.prod.yml"
A=$(commit_tree "A")
echo "second" >"$WORK/origin/notes.txt"
B=$(commit_tree "B")
echo "third" >"$WORK/origin/notes.txt"
C=$(commit_tree "C")

git clone --quiet "$WORK/origin" "$APP_DIR"
git -C "$APP_DIR" checkout --quiet --detach "$A"
# Made-up values, only long enough to pass the checks in deploy.sh.
METRICS=metrics-token-for-tests-0123456789abcdef
cat >"$APP_DIR/.env" <<ENV
ADMIN_KEY=admin-key-for-tests-0123456789abcdef
METRICS_TOKEN=$METRICS
POSTGRES_PASSWORD=testpassword
VISITOR_ID_SALT=test-salt
GATEWAY_KEY=test-gateway-key
DIABLO_ADDRESS=diablo.example.com
GATEWAY_DIR=$GATEWAY
ENV
chmod 600 "$APP_DIR/.env"

# One image per commit, by digest, the way CI hands them to the VM.
digest() { printf '%s@sha256:%064d' "$REPO" "$1"; }
IMG_A=$(digest 1) IMG_B=$(digest 2) IMG_C=$(digest 3)
{
  echo "$IMG_A ${A:0:7}"
  echo "$IMG_B ${B:0:7}"
  echo "$IMG_C ${C:0:7}"
} >"$FAKE/registry"
: >"$FAKE/calls"
: >"$FAKE/bad"

# --- helpers ----------------------------------------------------------------------------------

# run <script> [args]: output goes to $OUT, the exit code to $CODE, docker calls to $FAKE/calls.
run() {
  local script=$1
  shift
  : >"$FAKE/calls"
  CODE=0
  "$APP_DIR/scripts/$script" "$@" >"$OUT" 2>&1 || CODE=$?
}
deploy() { run deploy.sh "$@"; }

ok() { echo "ok   $1"; }
fail() {
  echo "FAIL $1 (exit code $CODE)"
  sed 's/^/     | /' "$OUT"
  FAILED=1
}
check() { # name, then a command that must succeed
  local name=$1
  shift
  if "$@"; then ok "$name"; else fail "$name"; fi
}

exit_is() { [ "$CODE" = "$1" ]; }
running_is() { [ "$(cat "$FAKE/running" 2>/dev/null)" = "$1" ]; }
state_is() { # current sha, current image, previous sha and image (or none)
  local want="current=$1 $2"
  [ "$3" = none ] || want="$want"$'\n'"previous=$3 $4"
  [ "$(cat "$STATE_DIR/diablo.state" 2>/dev/null)" = "$want" ]
}
tree_is() { [ "$(git -C "$APP_DIR" rev-parse HEAD)" = "$1" ]; }
called() { grep -qF -- "$1" "$FAKE/calls"; }
not_called() { ! grep -qF -- "$1" "$FAKE/calls"; }
started() { [ "$(sed -n 's/^up //p' "$FAKE/calls")" = "$(printf '%s\n' "$@")" ]; }
last_result_is() { [ "$(tail -n1 "$STATE_DIR/deploys.log" | cut -f3,4,5)" = "$1"$'\t'"$2"$'\t'"$3" ]; }
output_has() { grep -qF -- "$1" "$OUT"; }
site_for() { grep -qF -- "$1 {" "$SITE"; }
no_leftovers() { [ ! -e "$SITE.new" ] && [ ! -e "$SITE.old" ]; }

# --- deploys -----------------------------------------------------------------------------------

echo "# first deploy"
deploy "$A" --image "$IMG_A"
check "exit 0" exit_is 0
check "the image was pulled by digest and started" started "$IMG_A"
check "state file: current A, no previous" state_is "$A" "$IMG_A" none
check "deploys.log says ok" last_result_is "$A" "$IMG_A" ok
check "the Caddy site block is written" site_for diablo.example.com
check "the Prometheus token file holds the metrics token" test "$(cat "$TOKEN")" = "$METRICS"
check "the token file is mode 600" test -n "$(find "$TOKEN" -perm 600)"
check "prometheus is restarted" called "restart prometheus-container"

echo "# next commit"
deploy "$B" --image "$IMG_B"
check "exit 0" exit_is 0
check "B runs" running_is "$IMG_B"
check "state file: current B, previous A" state_is "$B" "$IMG_B" "$A" "$IMG_A"
check "the tree is on B" tree_is "$B"

echo "# an older commit without --allow-older"
deploy "$A" --image "$IMG_A"
check "refused with exit 3" exit_is 3
check "nothing was pulled" not_called "pull "
check "nothing was started" not_called "up "
check "B still runs" running_is "$IMG_B"
check "the tree is still on B" tree_is "$B"
check "state file unchanged" state_is "$B" "$IMG_B" "$A" "$IMG_A"
check "deploys.log says refused" last_result_is "$A" "$IMG_A" refused

echo "# an image that was built from another commit"
deploy "$C" --image "$IMG_A"
check "refused with exit 3" exit_is 3
check "nothing was started" not_called "up "
check "the tree is still on B" tree_is "$B"
check "state file unchanged" state_is "$B" "$IMG_B" "$A" "$IMG_A"
check "deploys.log says refused" last_result_is "$C" "$IMG_A" refused

echo "# an image that cannot be pulled"
deploy "$C" --image "$(digest 404)"
check "refused with exit 3" exit_is 3
check "the pull was tried" called "pull $(digest 404)"
check "nothing was started" not_called "up "
check "B still runs" running_is "$IMG_B"
check "the tree is still on B" tree_is "$B"
check "state file unchanged" state_is "$B" "$IMG_B" "$A" "$IMG_A"

echo "# a new image that never becomes healthy"
echo "$IMG_C" >"$FAKE/bad"
deploy "$C" --image "$IMG_C"
check "exit 1 (failed and rolled back)" exit_is 1
check "C was tried, then B started again" started "$IMG_C" "$IMG_B"
check "B runs" running_is "$IMG_B"
check "the tree is back on B" tree_is "$B"
check "state file unchanged" state_is "$B" "$IMG_B" "$A" "$IMG_A"
check "deploys.log says rolled-back" last_result_is "$C" "$IMG_C" rolled-back

echo "# the rollback has nothing healthy to go back to"
printf '%s\n%s\n' "$IMG_C" "$IMG_B" >"$FAKE/bad"
deploy "$C" --image "$IMG_C"
check "exit 2 (rollback failed)" exit_is 2
check "both were tried" started "$IMG_C" "$IMG_B"
check "state file unchanged" state_is "$B" "$IMG_B" "$A" "$IMG_A"
check "deploys.log says rollback-failed" last_result_is "$C" "$IMG_C" rollback-failed
: >"$FAKE/bad"
# B is healthy again (the fake keeps it as the running image), so the next cases start from B.

echo "# the Caddy site fails after a good deploy"
rm "$SITE"
touch "$FAKE/fail_validate"
deploy "$C" --image "$IMG_C"
check "exit 4 (deployed, a later step failed)" exit_is 4
check "only C was started, no rollback" started "$IMG_C"
check "C runs" running_is "$IMG_C"
check "the tree is on C" tree_is "$C"
check "state file: current C, previous B" state_is "$C" "$IMG_C" "$B" "$IMG_B"
check "deploys.log says ok" last_result_is "$C" "$IMG_C" ok
check "it says what to run next" output_has "then run scripts/caddy-site.sh"
rm "$FAKE/fail_validate"

echo "# rollback with --allow-older"
deploy "$B" --image "$IMG_B" --allow-older
check "exit 0" exit_is 0
check "B runs" running_is "$IMG_B"
check "the tree is on B" tree_is "$B"
check "state file: current B, previous C" state_is "$B" "$IMG_B" "$C" "$IMG_C"

echo "# prometheus cannot be restarted"
touch "$FAKE/fail_restart"
deploy "$B" --image "$IMG_B"
check "exit 0" exit_is 0
check "it warns" output_has "WARN could not restart prometheus"
check "it still finishes" output_has "deployed diablo ${B:0:7}"
rm "$FAKE/fail_restart"

echo "# --check-proxy"
deploy "$B" --image "$IMG_B" --check-proxy
check "exit 0 when Caddy answers" exit_is 0
echo 502 >"$FAKE/proxy_health"
deploy "$C" --image "$IMG_C" --check-proxy
check "exit 4 when Caddy does not" exit_is 4
check "no rollback" started "$IMG_C"
check "state file: current C, previous B" state_is "$C" "$IMG_C" "$B" "$IMG_B"
rm "$FAKE/proxy_health"

# --- one deploy at a time ----------------------------------------------------------------------

echo "# another process holds the host lock"
exec 7>"$STATE_DIR/deploy.lock"
flock 7
export LOCK_WAIT=1
deploy "$B" --image "$IMG_B" --allow-older
check "refused with exit 3" exit_is 3
check "docker was not touched" test ! -s "$FAKE/calls"
check "C still runs" running_is "$IMG_C"
check "state file unchanged" state_is "$C" "$IMG_C" "$B" "$IMG_B"
exec 7>&-
deploy "$B" --image "$IMG_B" --allow-older
check "it deploys once the lock is free" exit_is 0
unset LOCK_WAIT

# --- caddy-site.sh on its own --------------------------------------------------------------------

echo "# caddy-site.sh"
rm "$SITE"
run caddy-site.sh
check "exit 0" exit_is 0
check "the block is written for the host in .env" site_for diablo.example.com
check "it keeps a request for 15 seconds during a deploy" grep -q "lb_try_duration 15s" "$SITE"
check "it is validated" called "caddy validate"
check "Caddy is reloaded" called "caddy reload"
check "no .new or .old file is left" no_leftovers
cp "$SITE" "$WORK/good.caddy"

run caddy-site.sh
check "a second run exits 0" exit_is 0
check "and changes nothing" cmp -s "$SITE" "$WORK/good.caddy"
check "and does not touch Caddy" test ! -s "$FAKE/calls"

for step in validate reload; do
  touch "$FAKE/fail_$step"
  DIABLO_ADDRESS=other.example.com run caddy-site.sh
  check "$step failure: exit 1" exit_is 1
  check "$step failure: the new block was tried" called "caddy $step"
  check "$step failure: the old file is back" cmp -s "$SITE" "$WORK/good.caddy"
  check "$step failure: no .new or .old file is left" no_leftovers
  rm "$FAKE/fail_$step"
done

echo
if [ "$FAILED" = 0 ]; then
  echo "all deploy script checks passed"
else
  echo "some deploy script checks FAILED"
fi
exit "$FAILED"
