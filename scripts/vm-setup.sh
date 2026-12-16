#!/usr/bin/env bash
# One-time Diablo setup on the VM, after the gateway's scripts/vm-setup.sh (which installs Docker and
# creates the shared networks). Run as the normal user, not root:
#   REPO_URL=https://github.com/<owner>/<repo>.git bash vm-setup.sh
# It clones Diablo into /srv/diablo, makes sure the networks edge and monitor exist, and creates the two
# folders the deploy scripts use (/srv/deploy for state, lock and log, /srv/backups for database dumps; the
# gateway's setup makes the same ones). It installs nothing else: the last lines print the commands for
# the ssh deploy user. Safe to run again.
set -euo pipefail

REPO_URL="${REPO_URL:?set REPO_URL to the public clone URL of the Diablo repo}"
APP_DIR=/srv/diablo
GATEWAY_DIR=/srv/gateway

[ "$(id -u)" -ne 0 ] || { echo "run as the normal user, not root" >&2; exit 1; }
docker compose version >/dev/null 2>&1 || { echo "docker is missing or not usable by $USER: run the gateway's scripts/vm-setup.sh first, then log in again" >&2; exit 1; }

for net in edge monitor; do
  docker network inspect "$net" >/dev/null 2>&1 || docker network create "$net" >/dev/null
  echo "docker network $net is there"
done

for dir in /srv/deploy /srv/backups; do
  sudo mkdir -p "$dir"
  sudo chown "$USER":"$USER" "$dir"
  sudo chmod 750 "$dir"
  echo "$dir is there (owner $USER, mode 750)"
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
     (docs/DEPLOYMENT.md lists the values)
  2. Deploy the gateway first (Caddy has to be running), then the first Diablo deploy by hand. It needs
     --allow-empty-index, which the ssh deploy command does not take. The GHCR package has to be public,
     or docker has to be logged in to ghcr.io on this machine:
     cd $APP_DIR && scripts/deploy.sh <full commit sha> --image ghcr.io/raghavendra1729-cell/diablo:sha-<full commit sha> --allow-empty-index
  3. scripts/first-index.sh

For deploys from GitHub Actions (the dispatcher lives in the gateway repo, so install it from there):
  sudo install -m 755 -o root -g root $GATEWAY_DIR/ops/vm-deploy /usr/local/bin/vm-deploy
  Then make a key pair just for this repo (ssh-keygen -t ed25519 -f diablo-deploy -C gh-deploy-diablo), keep
  the private half as the repo's deploy secret, and add this one line to ~/.ssh/authorized_keys on this machine:
  restrict,command="/usr/local/bin/vm-deploy diablo" <contents of diablo-deploy.pub> gh-deploy-diablo
MSG
