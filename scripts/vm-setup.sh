#!/usr/bin/env bash
# One-time Diablo setup on the VM, after the gateway's scripts/vm-setup.sh (which installs Docker and
# creates the shared networks). Run as the normal user, not root:
#   REPO_URL=https://github.com/<owner>/<repo>.git bash vm-setup.sh
# It clones Diablo into /srv/diablo and makes sure the networks edge and monitor exist. Safe to run again.
set -euo pipefail

REPO_URL="${REPO_URL:?set REPO_URL to the public clone URL of the Diablo repo}"
APP_DIR=/srv/diablo

[ "$(id -u)" -ne 0 ] || { echo "run as the normal user, not root" >&2; exit 1; }
docker compose version >/dev/null 2>&1 || { echo "docker is missing or not usable by $USER: run the gateway's scripts/vm-setup.sh first, then log in again" >&2; exit 1; }

for net in edge monitor; do
  docker network inspect "$net" >/dev/null 2>&1 || docker network create "$net" >/dev/null
  echo "docker network $net is there"
done

sudo mkdir -p "$APP_DIR"
sudo chown "$USER":"$USER" "$APP_DIR"
if [ -d "$APP_DIR/.git" ]; then
  echo "$APP_DIR is already a clone"
else
  git clone "$REPO_URL" "$APP_DIR"
fi

cat <<MSG

Done. Still to do by hand:
  1. cp $APP_DIR/.env.example $APP_DIR/.env, fill it in, chmod 600 $APP_DIR/.env
     (docs/DEPLOY.md lists the values)
  2. Deploy the gateway first (Caddy has to be running), then:
     cd $APP_DIR && scripts/deploy.sh <commit sha> --allow-empty-index
  3. scripts/first-index.sh
MSG
