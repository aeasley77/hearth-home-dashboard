#!/bin/sh
set -eu

if [ "$(id -u)" -ne 0 ]; then
  echo "Run this installer as root (for example: sudo ./deploy/install-service.sh)." >&2
  exit 1
fi

APP_DIR=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
if [ ! -x /usr/bin/python3 ]; then
  echo "Python 3 is missing. Install it first with: apt update && apt install -y python3" >&2
  exit 1
fi

if ! getent passwd hearth >/dev/null 2>&1; then
  useradd --system --user-group --home-dir /var/lib/hearth --shell /usr/sbin/nologin hearth
fi

install -d -o root -g root -m 0755 /opt/hearth
install -d -o hearth -g hearth -m 0750 /var/lib/hearth
install -d -o root -g root -m 0750 /etc/hearth

# Preserve the starter database and OAuth token when they exist in the copied project.
if [ -f "$APP_DIR/data/dashboard.sqlite3" ] && [ ! -f /var/lib/hearth/dashboard.sqlite3 ]; then
  install -o hearth -g hearth -m 0600 "$APP_DIR/data/dashboard.sqlite3" /var/lib/hearth/dashboard.sqlite3
fi
if [ -f "$APP_DIR/data/google-calendar-token.json" ] && [ ! -f /var/lib/hearth/google-calendar-token.json ]; then
  install -o hearth -g hearth -m 0600 "$APP_DIR/data/google-calendar-token.json" /var/lib/hearth/google-calendar-token.json
fi

install -o root -g root -m 0644 "$APP_DIR/deploy/hearth.service" /etc/systemd/system/hearth.service
systemctl daemon-reload
systemctl enable --now hearth.service
systemctl --no-pager --full status hearth.service
