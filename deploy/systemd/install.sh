#!/usr/bin/env bash
set -euo pipefail

UNIT="briefing-agent.service"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
SERVICE_USER="briefing"
STATE_DIR="/var/lib/briefing-agent"
LOG_DIR="/var/log/briefing-agent"

fail() {
    echo "install failed: $*" >&2
    exit 1
}

command -v uv >/dev/null 2>&1 || fail "uv is not on PATH"
UV="$(command -v uv)"

[ -f "$ROOT/config.toml" ] || fail "$ROOT/config.toml is missing — copy config.example.toml"
[ -f "$ROOT/.env" ] || fail "$ROOT/.env is missing — copy .env.example"

id "$SERVICE_USER" >/dev/null 2>&1 || fail "user $SERVICE_USER does not exist — see docs/MANUAL_STEPS.md"

grep -qx "Environment=HOME_PLATFORM_PROFILE=production" "$HERE/$UNIT" \
    || fail "$UNIT does not set HOME_PLATFORM_PROFILE=production"

uv sync --project "$ROOT" --frozen || fail "uv sync"
HOME_PLATFORM_PROFILE=production uv run --project "$ROOT" --frozen briefing-agent \
    --config "$ROOT/config.toml" --env-file "$ROOT/.env" check-config || fail "configuration rejected"

sudo install -d -o "$SERVICE_USER" -g "$SERVICE_USER" -m 750 "$STATE_DIR" "$LOG_DIR"

sed -e "s|__ROOT__|$ROOT|g" -e "s|__UV__|$UV|g" "$HERE/$UNIT" >"/tmp/$UNIT"
sudo install -o root -g root -m 644 "/tmp/$UNIT" "/etc/systemd/system/$UNIT"
rm -f "/tmp/$UNIT"

sudo systemctl daemon-reload
sudo systemctl enable "$UNIT"
sudo systemctl restart "$UNIT"

sleep 3
systemctl is-active --quiet "$UNIT" || {
    systemctl --no-pager --lines=30 status "$UNIT" >&2 || true
    fail "$UNIT is not active"
}

echo "$UNIT installed from $ROOT and running"
