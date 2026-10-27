#!/usr/bin/env bash
set -euo pipefail

UNIT="briefing-agent.service"
UI_UNIT="platform-ui.service"
NOTIFIER_UNIT="platform-notifier.service"
SENTINEL_UNIT="platform-sentinel.service"
METRICS_UNIT="platform-metrics.service"
SLEEP_UNIT="pi-sleep.service"
SLEEP_TIMER="pi-sleep.timer"
UPDATES_UNIT="platform-updates.service"
UPDATES_TIMER="platform-updates.timer"
ARCHIVE_UNIT="journal-archive.service"
TARGET="home-monitoring.target"
POLKIT_RULE="50-home-monitoring.rules"
POLKIT_DIR="/etc/polkit-1/rules.d"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
SERVICE_USER="briefing"
STATE_DIR="/var/lib/briefing-agent"
JOURNAL_DIR="/var/lib/home-platform-journal"
JOURNAL_GROUP="systemd-journal"
ENTRY_POINT="$ROOT/.venv/bin/briefing-agent"
UI_ENTRY_POINT="$ROOT/.venv/bin/platform-ui"
NOTIFIER_ENTRY_POINT="$ROOT/.venv/bin/platform-notifier"
SENTINEL_ENTRY_POINT="$ROOT/.venv/bin/platform-sentinel"
METRICS_ENTRY_POINT="$ROOT/.venv/bin/platform-metrics"
SLEEP_ENTRY_POINT="$ROOT/.venv/bin/pi-sleep"
UPDATES_ENTRY_POINT="$ROOT/.venv/bin/platform-updates"
ARCHIVE_ENTRY_POINT="$ROOT/.venv/bin/journal-archive"
STAGE_DIR="$HOME/.cache/briefing-agent-deploy"
STAGED_UNIT="$STAGE_DIR/$UNIT"
STAGED_UI_UNIT="$STAGE_DIR/$UI_UNIT"
STAGED_NOTIFIER_UNIT="$STAGE_DIR/$NOTIFIER_UNIT"
STAGED_SENTINEL_UNIT="$STAGE_DIR/$SENTINEL_UNIT"
STAGED_METRICS_UNIT="$STAGE_DIR/$METRICS_UNIT"
STAGED_SLEEP_UNIT="$STAGE_DIR/$SLEEP_UNIT"
STAGED_SLEEP_TIMER="$STAGE_DIR/$SLEEP_TIMER"
STAGED_UPDATES_UNIT="$STAGE_DIR/$UPDATES_UNIT"
STAGED_UPDATES_TIMER="$STAGE_DIR/$UPDATES_TIMER"
STAGED_ARCHIVE_UNIT="$STAGE_DIR/$ARCHIVE_UNIT"
STAGED_TARGET="$STAGE_DIR/$TARGET"
STAGED_POLKIT_RULE="$STAGE_DIR/$POLKIT_RULE"
VENV_PYTHON="$ROOT/.venv/bin/python"
PYTHON_DIR="/opt/uv/python"
NOLOGIN="/usr/sbin/nologin"
STEPS='docs/MANUAL_STEPS.md, "Raspberry Pi host"'
ALLOWLIST='docs/MANUAL_STEPS.md, "SSH and sudo on the Pi"'
BROKER='docs/MANUAL_STEPS.md, "The credential every platform service carries"'

fail() {
    echo "install failed: $*" >&2
    exit 1
}

note() {
    echo "install: $*"
}

stage() {
    sed -e "s|__ROOT__|$ROOT|g" -e "s|__STATE_DIR__|$STATE_DIR|g" -e "s|__JOURNAL_DIR__|$JOURNAL_DIR|g" "$HERE/$1" >"$2"
    if grep -qE '__[A-Z_]+__' "$2"; then
        rm -f "$2"
        fail "$1 still holds a placeholder this script does not substitute"
    fi
}

as_service() {
    sudo -n -u "$SERVICE_USER" "$@"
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
    sudo -n useradd --system --user-group --no-create-home --shell "$NOLOGIN" "$SERVICE_USER" \
        || fail "could not create the service account $SERVICE_USER. See $ALLOWLIST"
fi

as_service true || fail "cannot run a command as $SERVICE_USER, so nothing below can be
proven about the account the unit runs as. sudo asks for a password unless true and test
as $SERVICE_USER are allowed. See $STEPS and $ALLOWLIST"

if is_login_home "$ROOT"; then
    fail "$ROOT is a login user's home directory. This script will not widen one — move
the deployment checkout somewhere the service account may be let into. See $STEPS"
fi

note "setting $ROOT to group $SERVICE_USER, mode 750 — owner stays $OWNER"
sudo -n chgrp "$SERVICE_USER" "$ROOT" \
    || fail "could not set the group of $ROOT. See $ALLOWLIST"
sudo -n chmod 750 "$ROOT" \
    || fail "could not set the mode of $ROOT. See $ALLOWLIST"

if ! as_service test -x "$ROOT"; then
    BLOCKED="$(first_unreachable "$ROOT" || true)"
    if [ -n "$BLOCKED" ] && [ "$BLOCKED" != "$ROOT" ]; then
        fail "$SERVICE_USER cannot traverse $BLOCKED, which is a parent of $ROOT and is
$(stat -c '%U:%G %a' "$BLOCKED"). This script repairs $ROOT and refuses to widen anything
above it: opening a home directory so a service account can reach a checkout inside it is
the workaround, not the fix. Move the checkout instead. See $STEPS"
    fi
fi

note "setting $ROOT/.env to $OWNER:$SERVICE_USER 640"
sudo -n chown "$OWNER:$SERVICE_USER" "$ROOT/.env" \
    || fail "could not set the owner of $ROOT/.env. See $ALLOWLIST"
sudo -n chmod 640 "$ROOT/.env" \
    || fail "could not set the mode of $ROOT/.env. See $ALLOWLIST"

if ! as_service test -r "$ROOT/config.toml"; then
    note "letting $SERVICE_USER read $ROOT/config.toml"
    sudo -n chgrp "$SERVICE_USER" "$ROOT/config.toml" \
        || fail "could not set the group of $ROOT/config.toml. See $ALLOWLIST"
    sudo -n chmod g+r "$ROOT/config.toml" \
        || fail "could not set the mode of $ROOT/config.toml. See $ALLOWLIST"
fi

as_service test -x "$ROOT" \
    || fail "$SERVICE_USER still cannot traverse $ROOT after repairing it, so the unit would
be enabled and never start. See $STEPS"

for name in config.toml .env; do
    as_service test -r "$ROOT/$name" \
        || fail "$SERVICE_USER still cannot read $ROOT/$name after repairing it. Existence is
not enough — the owner and the mode have to let $SERVICE_USER in. See $STEPS"
done

sudo -n install -d -o "$OWNER" -g "$SERVICE_USER" -m 750 "$(dirname "$PYTHON_DIR")" "$PYTHON_DIR" \
    || fail "sudo refused install -d for $PYTHON_DIR, where a managed interpreter has to
live so that it is not inside a home directory. The allowlist pins it argument for
argument. See $ALLOWLIST"
export UV_PYTHON_INSTALL_DIR="$PYTHON_DIR"

INTERPRETER="$(readlink -f "$VENV_PYTHON" 2>/dev/null || true)"
if [ -n "$INTERPRETER" ] && ! as_service test -x "$INTERPRETER"; then
    note "the environment's interpreter at $INTERPRETER is unreachable for $SERVICE_USER — rebuilding"
    rm -rf "$ROOT/.venv"
fi

for name in "$UNIT" "$UI_UNIT" "$NOTIFIER_UNIT" "$SENTINEL_UNIT" "$METRICS_UNIT" "$SLEEP_UNIT" \
    "$UPDATES_UNIT" "$ARCHIVE_UNIT"; do
    grep -qx "Environment=HOME_PLATFORM_PROFILE=production" "$HERE/$name" \
        || fail "$name does not set HOME_PLATFORM_PROFILE=production"
done

for name in "$UNIT" "$UI_UNIT" "$NOTIFIER_UNIT" "$SENTINEL_UNIT" "$METRICS_UNIT" "$SLEEP_UNIT" "$SLEEP_TIMER" \
    "$UPDATES_UNIT" "$UPDATES_TIMER"; do
    grep -qx "PartOf=$TARGET" "$HERE/$name" \
        || fail "$name is not PartOf=$TARGET, so a stop of the target would leave it running"
done

for name in "$UNIT" "$UI_UNIT" "$NOTIFIER_UNIT" "$SENTINEL_UNIT" "$METRICS_UNIT" "$SLEEP_TIMER" \
    "$UPDATES_TIMER" "$ARCHIVE_UNIT"; do
    grep -qx "WantedBy=$TARGET" "$HERE/$name" \
        || fail "$name is not installed into $TARGET, which ADR 0001 D3 says groups every
platform unit"
done

if grep -q "^\[Install\]" "$HERE/$SLEEP_UNIT"; then
    fail "$SLEEP_UNIT carries an [Install] section, but $SLEEP_TIMER is the only thing that
may trigger it. Enabled, it would run a tick every time $TARGET starts — and a tick inside a
sleep window arms the alarm and halts the board, which is what a deploy must not do."
fi

if grep -q "^User=" "$HERE/$SLEEP_UNIT"; then
    fail "$SLEEP_UNIT names a User=, but writing the RTC alarm and calling halt is root.
ADR 0008 D2 keeps that privilege in a root unit and out of the web process."
fi

if grep -q "^PartOf=" "$HERE/$ARCHIVE_UNIT"; then
    fail "$ARCHIVE_UNIT is PartOf= a target. Its work is in ExecStop=, so stopping that target
would archive the journal then, and the shutdown that follows would find the unit already
stopped and archive nothing."
fi

grep -qx "Unit=$SLEEP_UNIT" "$HERE/$SLEEP_TIMER" \
    || fail "$SLEEP_TIMER does not name $SLEEP_UNIT, so the schedule would never be read"

grep -qx "User=$SERVICE_USER" "$HERE/$UPDATES_UNIT" \
    || fail "$UPDATES_UNIT does not run as $SERVICE_USER. Every reading it takes is readable
by that account — the apt lists, /var/log/apt/history.log, the timer stamp and the device
tree the bootloader timestamps come from — so ADR 0013 D1 gives it no root to hold."

grep -qx "Unit=$UPDATES_UNIT" "$HERE/$UPDATES_TIMER" \
    || fail "$UPDATES_TIMER does not name $UPDATES_UNIT, so the check would never run"
grep -qx "Persistent=true" "$HERE/$UPDATES_TIMER" \
    || fail "$UPDATES_TIMER is not Persistent=true, so a day the Pi spends powered off would
drop the check for that day instead of catching it up at the next boot. ADR 0013 D1 exists
because a missed window that nobody is told about is the failure being fixed."

grep -q "^ExecStart=__ROOT__/.venv/bin/briefing-agent " "$HERE/$UNIT" \
    || fail "$UNIT does not start the entry point this script builds at $ENTRY_POINT"

grep -q "^ExecStart=__ROOT__/.venv/bin/platform-ui " "$HERE/$UI_UNIT" \
    || fail "$UI_UNIT does not start the entry point this script builds at $UI_ENTRY_POINT"
grep -q "^ExecStart=__ROOT__/.venv/bin/platform-notifier " "$HERE/$NOTIFIER_UNIT" \
    || fail "$NOTIFIER_UNIT does not start the entry point this script builds at
$NOTIFIER_ENTRY_POINT"

grep -q "^ExecStart=__ROOT__/.venv/bin/platform-sentinel " "$HERE/$SENTINEL_UNIT" \
    || fail "$SENTINEL_UNIT does not start the entry point this script builds at
$SENTINEL_ENTRY_POINT"

grep -q "^ExecStart=__ROOT__/.venv/bin/platform-metrics " "$HERE/$METRICS_UNIT" \
    || fail "$METRICS_UNIT does not start the entry point this script builds at
$METRICS_ENTRY_POINT"

grep -q "^ExecStart=__ROOT__/.venv/bin/pi-sleep " "$HERE/$SLEEP_UNIT" \
    || fail "$SLEEP_UNIT does not start the entry point this script builds at $SLEEP_ENTRY_POINT"

grep -q "^ExecStart=__ROOT__/.venv/bin/platform-updates " "$HERE/$UPDATES_UNIT" \
    || fail "$UPDATES_UNIT does not start the entry point this script builds at
$UPDATES_ENTRY_POINT"

grep -q "^ExecStop=__ROOT__/.venv/bin/journal-archive " "$HERE/$ARCHIVE_UNIT" \
    || fail "$ARCHIVE_UNIT does not stop through the entry point this script builds at
$ARCHIVE_ENTRY_POINT"

"$UV" sync --project "$ROOT" --frozen || fail "uv sync"
AGENT_CONFIG="$(HOME_PLATFORM_PROFILE=production "$UV" run --project "$ROOT" --frozen briefing-agent \
    --config "$ROOT/config.toml" --env-file "$ROOT/.env" check-config)" || fail "configuration rejected"
printf '%s\n' "$AGENT_CONFIG"
STATE_PATH="$(printf '%s\n' "$AGENT_CONFIG" | sed -n 's|^state  *\(.*\) (schema .*$|\1|p')"
[ -n "$STATE_PATH" ] \
    || fail "check-config printed no state path, so this script cannot tell whether the
state database is a path $UNIT is allowed to write. Its ReadWritePaths= covers $STATE_DIR
and nothing else, because ProtectSystem=strict makes the rest of /var read-only."
case "$STATE_PATH" in
    "$STATE_DIR"/*) ;;
    *) fail "the production state database is $STATE_PATH, which is outside $STATE_DIR.
$UNIT sets ProtectSystem=strict and ReadWritePaths=$STATE_DIR, so the agent would start and
then fail to open its own state. Either drop [general] state_db from $ROOT/config.toml and
let the profile layout choose the path, or point it inside $STATE_DIR." ;;
esac
HOME_PLATFORM_PROFILE=production "$UV" run --project "$ROOT" --frozen platform-ui \
    --config "$ROOT/config.toml" --env-file "$ROOT/.env" check-config \
    || fail "the platform UI rejected its configuration"
HOME_PLATFORM_PROFILE=production "$UV" run --project "$ROOT" --frozen platform-notifier \
    --env-file "$ROOT/.env" check-config || fail "the notifier rejected its configuration.
PLATFORM_BOT_TOKEN and PLATFORM_CHAT_ID are both required in $ROOT/.env, beside the broker
credential. See $STEPS"
HOME_PLATFORM_PROFILE=production "$UV" run --project "$ROOT" --frozen pi-sleep \
    --config "$ROOT/config.toml" check-config || fail "the sleep schedule was rejected. Both
halves read [briefing] send_at from $ROOT/config.toml and refuse a window that would cover it,
per ADR 0008 D4, and the enactor will not sleep at all if that key cannot be read."
HOME_PLATFORM_PROFILE=production "$UV" run --project "$ROOT" --frozen journal-archive \
    check-config || fail "journal-archive could not report its archive at $JOURNAL_DIR"
HOME_PLATFORM_PROFILE=production "$UV" run --project "$ROOT" --frozen platform-updates \
    --env-file "$ROOT/.env" check-config || fail "the update check rejected its configuration.
It carries the same broker credential as every other service and publishes nothing else. See $BROKER"
HOME_PLATFORM_PROFILE=production "$UV" run --project "$ROOT" --frozen platform-metrics \
    --env-file "$ROOT/.env" check-config || fail "the metrics sampler rejected its configuration.
It carries the same broker credential as every other service. See $BROKER"
HOME_PLATFORM_PROFILE=production "$UV" run --project "$ROOT" --frozen python -m home_platform.bus \
    --env-file "$ROOT/.env" check-config || fail "the broker configuration was rejected. Under
the production profile MQTT_USERNAME and MQTT_PASSWORD are both required in $ROOT/.env, and
one without the other is refused in every profile. This check never connects, so it says the
credential is configured and never that the broker accepts it. See $BROKER"

for entry in "$ENTRY_POINT" "$UI_ENTRY_POINT" "$NOTIFIER_ENTRY_POINT" "$SENTINEL_ENTRY_POINT" "$METRICS_ENTRY_POINT" "$UPDATES_ENTRY_POINT"; do
    as_service test -x "$entry" \
        || fail "$SERVICE_USER cannot execute $entry, which is what ExecStart names.
uv sync built it as $OWNER, and $SERVICE_USER has to be able to run it. See $STEPS"
done

INTERPRETER="$(readlink -f "$VENV_PYTHON")" \
    || fail "$VENV_PYTHON does not resolve to an interpreter after uv sync"
as_service test -x "$INTERPRETER" \
    || fail "$SERVICE_USER cannot execute $INTERPRETER, which is the interpreter
$ENTRY_POINT names in its shebang. The console script being executable is not enough: exec
fails with 203/EXEC and systemd reports it as the unit, not as the interpreter. uv keeps a
managed interpreter under \$HOME unless UV_PYTHON_INSTALL_DIR says otherwise, which this
script sets to $PYTHON_DIR. See $STEPS"

sudo -n install -d -o "$SERVICE_USER" -g "$SERVICE_USER" -m 750 "$STATE_DIR" \
    || fail "sudo refused install -d for $STATE_DIR, which the allowlist pins argument for
argument. See $ALLOWLIST"

sudo -n install -d -o root -g "$JOURNAL_GROUP" -m 2750 "$JOURNAL_DIR" \
    || fail "sudo refused install -d for $JOURNAL_DIR, which the allowlist pins argument for
argument. See $ALLOWLIST"

mkdir -p "$STAGE_DIR"
chmod 700 "$STAGE_DIR"
stage "$TARGET" "$STAGED_TARGET"
stage "$UNIT" "$STAGED_UNIT"
stage "$UI_UNIT" "$STAGED_UI_UNIT"
stage "$NOTIFIER_UNIT" "$STAGED_NOTIFIER_UNIT"
stage "$SENTINEL_UNIT" "$STAGED_SENTINEL_UNIT"
stage "$METRICS_UNIT" "$STAGED_METRICS_UNIT"
stage "$SLEEP_UNIT" "$STAGED_SLEEP_UNIT"
stage "$SLEEP_TIMER" "$STAGED_SLEEP_TIMER"
stage "$UPDATES_UNIT" "$STAGED_UPDATES_UNIT"
stage "$UPDATES_TIMER" "$STAGED_UPDATES_TIMER"
stage "$ARCHIVE_UNIT" "$STAGED_ARCHIVE_UNIT"
install -m 600 "$ROOT/deploy/polkit/$POLKIT_RULE" "$STAGED_POLKIT_RULE"

sudo -n install -o root -g root -m 644 "$STAGED_TARGET" "/etc/systemd/system/$TARGET" \
    || fail "sudo refused the install of $STAGED_TARGET into /etc/systemd/system. See $ALLOWLIST"
sudo -n install -o root -g root -m 644 "$STAGED_UNIT" "/etc/systemd/system/$UNIT" \
    || fail "sudo refused the install of $STAGED_UNIT into /etc/systemd/system. The
allowlist pins that exact source path, and it is a directory only the operator can write,
because the file it names becomes a root-owned unit. See $ALLOWLIST"
sudo -n install -o root -g root -m 644 "$STAGED_UI_UNIT" "/etc/systemd/system/$UI_UNIT" \
    || fail "sudo refused the install of $STAGED_UI_UNIT into /etc/systemd/system. See $ALLOWLIST"
sudo -n install -o root -g root -m 644 "$STAGED_SENTINEL_UNIT" "/etc/systemd/system/$SENTINEL_UNIT" \
    || fail "sudo refused the install of $STAGED_SENTINEL_UNIT into /etc/systemd/system. See
$ALLOWLIST"
sudo -n install -o root -g root -m 644 "$STAGED_METRICS_UNIT" "/etc/systemd/system/$METRICS_UNIT" \
    || fail "sudo refused the install of $STAGED_METRICS_UNIT into /etc/systemd/system. See
$ALLOWLIST"

sudo -n install -o root -g root -m 644 "$STAGED_NOTIFIER_UNIT" "/etc/systemd/system/$NOTIFIER_UNIT" \
    || fail "sudo refused the install of $STAGED_NOTIFIER_UNIT into /etc/systemd/system. See
$ALLOWLIST"
sudo -n install -o root -g root -m 644 "$STAGED_SLEEP_UNIT" "/etc/systemd/system/$SLEEP_UNIT" \
    || fail "sudo refused the install of $STAGED_SLEEP_UNIT into /etc/systemd/system. See $ALLOWLIST"
sudo -n install -o root -g root -m 644 "$STAGED_SLEEP_TIMER" "/etc/systemd/system/$SLEEP_TIMER" \
    || fail "sudo refused the install of $STAGED_SLEEP_TIMER into /etc/systemd/system. See $ALLOWLIST"
sudo -n install -o root -g root -m 644 "$STAGED_UPDATES_UNIT" "/etc/systemd/system/$UPDATES_UNIT" \
    || fail "sudo refused the install of $STAGED_UPDATES_UNIT into /etc/systemd/system. See $ALLOWLIST"
sudo -n install -o root -g root -m 644 "$STAGED_UPDATES_TIMER" "/etc/systemd/system/$UPDATES_TIMER" \
    || fail "sudo refused the install of $STAGED_UPDATES_TIMER into /etc/systemd/system. See $ALLOWLIST"
sudo -n install -o root -g root -m 644 "$STAGED_ARCHIVE_UNIT" "/etc/systemd/system/$ARCHIVE_UNIT" \
    || fail "sudo refused the install of $STAGED_ARCHIVE_UNIT into /etc/systemd/system. See $ALLOWLIST"
sudo -n install -o root -g root -m 644 "$STAGED_POLKIT_RULE" "$POLKIT_DIR/$POLKIT_RULE" \
    || fail "sudo refused the install of $STAGED_POLKIT_RULE into $POLKIT_DIR. It is the grant
that lets $SERVICE_USER start, stop and restart its own units, and nothing else; polkit reads it
without a restart. See $ALLOWLIST"
rm -f "$STAGED_TARGET" "$STAGED_UNIT" "$STAGED_UI_UNIT" "$STAGED_NOTIFIER_UNIT" "$STAGED_SENTINEL_UNIT" "$STAGED_SLEEP_UNIT" "$STAGED_SLEEP_TIMER" \
    "$STAGED_METRICS_UNIT" "$STAGED_UPDATES_UNIT" "$STAGED_UPDATES_TIMER" "$STAGED_ARCHIVE_UNIT" "$STAGED_POLKIT_RULE"

sudo -n systemctl daemon-reload \
    || fail "sudo refused systemctl daemon-reload. See $ALLOWLIST"
sudo -n systemctl reenable "$TARGET" \
    || fail "sudo refused systemctl reenable $TARGET. See $ALLOWLIST"
sudo -n systemctl reenable "$UNIT" \
    || fail "sudo refused systemctl reenable $UNIT. Reenable rather than enable, because a
unit that moved from multi-user.target into $TARGET keeps its old symlink otherwise. See $ALLOWLIST"
sudo -n systemctl reenable "$UI_UNIT" \
    || fail "sudo refused systemctl reenable $UI_UNIT. See $ALLOWLIST"
sudo -n systemctl reenable "$NOTIFIER_UNIT" \
    || fail "sudo refused systemctl reenable $NOTIFIER_UNIT. See $ALLOWLIST"

sudo -n systemctl reenable "$SENTINEL_UNIT" \
    || fail "sudo refused systemctl reenable $SENTINEL_UNIT. See $ALLOWLIST"
sudo -n systemctl reenable "$METRICS_UNIT" \
    || fail "sudo refused systemctl reenable $METRICS_UNIT. See $ALLOWLIST"
sudo -n systemctl reenable "$SLEEP_TIMER" \
    || fail "sudo refused systemctl reenable $SLEEP_TIMER. The timer is what gets enabled —
$SLEEP_UNIT is triggered and never enabled, and no verb on it is in the allowlist at all,
because starting it by hand is a halt. See $ALLOWLIST"
sudo -n systemctl reenable "$UPDATES_TIMER" \
    || fail "sudo refused systemctl reenable $UPDATES_TIMER. The timer is what gets enabled —
$UPDATES_UNIT is triggered and never enabled, the same way $SLEEP_UNIT is. See $ALLOWLIST"
sudo -n systemctl reenable "$ARCHIVE_UNIT" \
    || fail "sudo refused systemctl reenable $ARCHIVE_UNIT. See $ALLOWLIST"
sudo -n systemctl start "$TARGET" \
    || fail "sudo refused systemctl start $TARGET. See $ALLOWLIST"
not_ready() {
    systemctl --no-pager --lines=30 status "$1" >&2 || true
    fail "$1 did not report ready. It is Type=notify, so the restart waits for READY=1 and fails
when the unit exits or times out first — read the status above. A restart sudo refused prints
'a password is required' instead; see $ALLOWLIST"
}
sudo -n systemctl restart "$UNIT" || not_ready "$UNIT"
sudo -n systemctl restart "$UI_UNIT" || not_ready "$UI_UNIT"
sudo -n systemctl restart "$NOTIFIER_UNIT" || not_ready "$NOTIFIER_UNIT"
sudo -n systemctl restart "$SENTINEL_UNIT" || not_ready "$SENTINEL_UNIT"
sudo -n systemctl restart "$METRICS_UNIT" || not_ready "$METRICS_UNIT"
sudo -n systemctl start "$SLEEP_TIMER" \
    || fail "sudo refused systemctl start $SLEEP_TIMER. See $ALLOWLIST"
sudo -n systemctl start "$UPDATES_TIMER" \
    || fail "sudo refused systemctl start $UPDATES_TIMER. See $ALLOWLIST"
sudo -n systemctl start "$ARCHIVE_UNIT" \
    || fail "sudo refused systemctl start $ARCHIVE_UNIT. Start and never restart: its work is
in ExecStop=, so a restart would archive the journal in the middle of a boot. See $ALLOWLIST"

for name in "$TARGET" "$UNIT" "$UI_UNIT" "$NOTIFIER_UNIT" "$SENTINEL_UNIT" "$METRICS_UNIT" \
    "$SLEEP_TIMER" "$UPDATES_TIMER" "$ARCHIVE_UNIT"; do
    systemctl is-active --quiet "$name" || {
        systemctl --no-pager --lines=30 status "$name" >&2 || true
        fail "$name is not active"
    }
done

echo "$TARGET, $UNIT, $UI_UNIT, $NOTIFIER_UNIT, $SENTINEL_UNIT, $METRICS_UNIT, $SLEEP_TIMER, $UPDATES_TIMER and $ARCHIVE_UNIT installed from $ROOT and running"
