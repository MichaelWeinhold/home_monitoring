#!/usr/bin/env bash
set -euo pipefail

UNIT="briefing-agent.service"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
SERVICE_USER="briefing"
STATE_DIR="/var/lib/briefing-agent"
LOG_DIR="/var/log/briefing-agent"
ENTRY_POINT="$ROOT/.venv/bin/briefing-agent"
STEPS='docs/MANUAL_STEPS.md, "Raspberry Pi host"'

fail() {
    echo "install failed: $*" >&2
    exit 1
}

as_service() {
    sudo -u "$SERVICE_USER" "$@"
}

command -v uv >/dev/null 2>&1 || fail "uv is not on PATH"
UV="$(command -v uv)"

[ -f "$ROOT/config.toml" ] || fail "$ROOT/config.toml is missing — copy config.example.toml"
[ -f "$ROOT/.env" ] || fail "$ROOT/.env is missing — copy .env.example"

id "$SERVICE_USER" >/dev/null 2>&1 || fail "user $SERVICE_USER does not exist — see $STEPS"

as_service true || fail "cannot run a command as $SERVICE_USER, so nothing below can be
proven about the account the unit runs as. See $STEPS"

as_service test -x "$ROOT" \
    || fail "$SERVICE_USER cannot traverse $ROOT, so the unit would be enabled and never
start. A deployment checkout inside a login user's home is the usual cause. See $STEPS"

for name in config.toml .env; do
    as_service test -r "$ROOT/$name" \
        || fail "$SERVICE_USER cannot read $ROOT/$name, which the unit reads at startup.
Existence is not enough — the owner and the mode have to let $SERVICE_USER in. See $STEPS"
done

grep -qx "Environment=HOME_PLATFORM_PROFILE=production" "$HERE/$UNIT" \
    || fail "$UNIT does not set HOME_PLATFORM_PROFILE=production"

grep -q "^ExecStart=__ROOT__/.venv/bin/briefing-agent " "$HERE/$UNIT" \
    || fail "$UNIT does not start the entry point this script builds at $ENTRY_POINT"

"$UV" sync --project "$ROOT" --frozen || fail "uv sync"
HOME_PLATFORM_PROFILE=production "$UV" run --project "$ROOT" --frozen briefing-agent \
    --config "$ROOT/config.toml" --env-file "$ROOT/.env" check-config || fail "configuration rejected"

as_service test -x "$ENTRY_POINT" \
    || fail "$SERVICE_USER cannot execute $ENTRY_POINT, which is what ExecStart names.
uv sync built it as $(id -un), and $SERVICE_USER has to be able to run it. See $STEPS"

sudo install -d -o "$SERVICE_USER" -g "$SERVICE_USER" -m 750 "$STATE_DIR" "$LOG_DIR"

sed -e "s|__ROOT__|$ROOT|g" "$HERE/$UNIT" >"/tmp/$UNIT"
if grep -qE '__[A-Z]+__' "/tmp/$UNIT"; then
    rm -f "/tmp/$UNIT"
    fail "$UNIT still holds a placeholder this script does not substitute"
fi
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
