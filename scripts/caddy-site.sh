#!/usr/bin/env bash
# Writes Diablo's site block into the gateway's Caddy and reloads Caddy. Run on the VM from anywhere:
#   scripts/caddy-site.sh
# scripts/deploy.sh runs it after a good deploy. Safe to run again.
# Reads DIABLO_ADDRESS from .env (or the environment). Where things are:
#   GATEWAY_DIR      the gateway checkout, default /srv/gateway
#   CADDY_SITES_DIR  the folder Caddy imports *.caddy from, default $GATEWAY_DIR/caddy-sites
#   CADDY_CONTAINER  the Caddy container, default: the caddy service of compose project GATEWAY_PROJECT
#                    (default gateway)
# The new file is checked with `caddy validate` before the reload, and the old one is put back if the
# check or the reload fails, because a broken file here would also stop the gateway's Caddy from
# starting again.
set -euo pipefail

die() { printf 'caddy-site: %s\n' "$*" >&2; exit 1; }

env_get() {
  { grep -E "^$1=" .env || true; } | tail -n1 | cut -d= -f2- | sed -e 's/^"//' -e 's/"$//' -e "s/^'//" -e "s/'\$//"
}

cd "$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"

setting() {
  local value=${!1:-}
  if [ -z "$value" ] && [ -f .env ]; then value=$(env_get "$1"); fi
  printf '%s' "${value:-${2:-}}"
}

address=$(setting DIABLO_ADDRESS)
gateway_dir=$(setting GATEWAY_DIR /srv/gateway)
sites_dir=$(setting CADDY_SITES_DIR "$gateway_dir/caddy-sites")
caddy=$(setting CADDY_CONTAINER)
project=$(setting GATEWAY_PROJECT gateway)

[ -n "$address" ] || die "DIABLO_ADDRESS is not set (.env or environment)"
[[ "$address" =~ ^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?(:[0-9]+)?$ ]] || die "DIABLO_ADDRESS must be a plain host name, no scheme or path"
[ -d "$sites_dir" ] || die "$sites_dir does not exist (is the gateway cloned at $gateway_dir?)"

if [ -z "$caddy" ]; then
  caddy=$(docker ps -q \
    --filter "label=com.docker.compose.project=$project" \
    --filter "label=com.docker.compose.service=caddy" | head -n1)
fi
[ -n "$caddy" ] || die "no running Caddy container in project $project: deploy the gateway first"

target=$sites_dir/diablo.caddy
staged=$sites_dir/diablo.caddy.new   # not *.caddy, so Caddy does not import it
backup=$sites_dir/diablo.caddy.old
sed "s|__ADDRESS__|$address|" caddy-sites/diablo.caddy.template >"$staged"

if [ -f "$target" ] && cmp -s "$staged" "$target"; then
  rm -f "$staged"
  echo "site block for $address is already in place"
  exit 0
fi

restore() {
  if [ -f "$backup" ]; then mv -f "$backup" "$target"; else rm -f "$target"; fi
}

if [ -f "$target" ]; then cp -p "$target" "$backup"; fi
mv -f "$staged" "$target"

if ! docker exec "$caddy" caddy validate --config /etc/caddy/Caddyfile >/dev/null 2>&1; then
  restore
  die "caddy validate rejected the new site block; the old state is back"
fi
if ! docker exec "$caddy" caddy reload --config /etc/caddy/Caddyfile >/dev/null 2>&1; then
  restore
  docker exec "$caddy" caddy reload --config /etc/caddy/Caddyfile >/dev/null 2>&1 || true
  die "caddy reload failed; the old state is back"
fi
rm -f "$backup"
echo "site block for $address written to $target and Caddy reloaded"
