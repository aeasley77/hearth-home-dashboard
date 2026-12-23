#!/usr/bin/env bash
set -euo pipefail
# Run this AFTER starting server.py. May require a graphical desktop session.
URL="http://127.0.0.1:${DASHBOARD_PORT:-5000}"
if command -v chromium >/dev/null 2>&1; then BROWSER=chromium
elif command -v chromium-browser >/dev/null 2>&1; then BROWSER=chromium-browser
elif command -v google-chrome >/dev/null 2>&1; then BROWSER=google-chrome
else echo "Install Chromium or Google Chrome first." >&2; exit 1; fi
exec "$BROWSER" --kiosk --no-first-run --disable-session-crashed-bubble "$URL"
