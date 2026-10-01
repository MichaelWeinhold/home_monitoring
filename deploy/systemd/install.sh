#!/usr/bin/env bash
set -euo pipefail

UNIT="briefing-agent.service"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
SERVICE_USER="briefing"
STATE_DIR="/var/lib/briefing-agent"
LOG_DIR="/var/log/briefing-agent"
ENTRY_POINT="$ROOT/.venv/bin/briefing-agent"
NOLOGIN="/usr/sbin/nologin"
STEPS='docs/MANUAL_STEPS.md, "Raspberry Pi host"'

fail() {
    echo "install failed: $*" >&2
    exit 1
}

note() {
    echo "install: $*"
}

as_service() {
    sudo -u "$SERVICE_USER" "$@"
}

is_login_home() {
    getent passwd | cut -d: -f6 | grep -qxF "$1"
}

first_unreachable() {
    local rest="${1#/}" path="" component
    while [ -n "$rest" ]; do
        component="${rest%%/*}"
        if [ "$component" = "$rest" ]; then rest=""; else rest="${rest#*/}"; fi
        path="$path/$component"
        if ! as_service test -x "$path"; then
            echo "$path"
            return 0
        fi
    done
    return 1
}

command -v uv >/dev/null 2>&1 || fail "uv is not on PATH"
UV="$(command -v uv)"

[ -f "$ROOT/config.toml" ] || fail "$ROOT/config.toml is missing — copy config.example.toml"
[ -f "$ROOT/.env" ] || fail "$ROOT/.env is missing — copy .env.example"

OWNER="$(stat -c %U "$ROOT")"

if ! id "$SERVICE_USER" >/dev/null 2>&1; then
    note "creating the service account $SERVICE_USER"
    sudo useradd --system --user-group --no-create-home --shell "$NOLOGIN" "$SERVICE_USER" \
        || fail "could not create the service account $SERVICE_USER"
fi

as_service true || fail "cannot run a command as $SERVICE_USER, so nothing below can be
proven about the account the unit runs as. See $STEPS"

if ! as_service test -x "$ROOT"; then
    if is_login_home "$ROOT"; then
        fail "$ROOT is a login user's home directory. This script will not widen one —
move the deployment checkout somewhere the service account may be let into. See $STEPS"
    fi
    BLOCKED="$(first_unreachable "$ROOT" || true)"
    if [ -n "$BLOCKED" ] && [ "$BLOCKED" != "$ROOT" ]; then
        fail "$SERVICE_USER cannot traverse $BLOCKED, which is a parent of $ROOT and is
$(stat -c '%U:%G %a' "$BLOCKED"). This script repairs $ROOT and refuses to widen anything
above it: opening a home directory so a service account can reach a checkout inside it is
the workaround, not the fix. Move the checkout instead. See $STEPS"
    fi
    note "letting $SERVICE_USER into $ROOT — group $SERVICE_USER, mode 750"
    sudo chgrp "$SERVICE_USER" "$ROOT" || fail "could not set the group of $ROOT"
    sudo chmod 750 "$ROOT" || fail "could not set the mode of $ROOT"
fi

note "setting $ROOT/.env to $OWNER:$SERVICE_USER 640"
sudo chown "$OWNER:$SERVICE_USER" "$ROOT/.env" || fail "could not set the owner of $ROOT/.env"
sudo chmod 640 "$ROOT/.env" || fail "could not set the mode of $ROOT/.env"

if ! as_service test -r "$ROOT/config.toml"; then
    note "letting $SERVICE_USER read $ROOT/config.toml"
    sudo chgrp "$SERVICE_USER" "$ROOT/config.toml" || fail "could not set the group of $ROOT/config.toml"
    sudo chmod g+r "$ROOT/config.toml" || fail "could not set the mode of $ROOT/config.toml"
fi

as_service test -x "$ROOT" \
    || fail "$SERVICE_USER still cannot traverse $ROOT after repairing it, so the unit would
be enabled and never start. See $STEPS"

for name in config.toml .env; do
    as_service test -r "$ROOT/$name" \
        || fail "$SERVICE_USER still cannot read $ROOT/$name after repairing it. Existence is
not enough — the owner and the mode have to let $SERVICE_USER in. See $STEPS"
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
uv sync built it as $OWNER, and $SERVICE_USER has to be able to run it. See $STEPS"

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
