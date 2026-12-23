#!/usr/bin/env bash
set -euo pipefail

UNIT="briefing-agent.service"
UI_UNIT="platform-ui.service"
NOTIFIER_UNIT="platform-notifier.service"
SENTINEL_UNIT="platform-sentinel.service"
METRICS_UNIT="platform-metrics.service"
SLEEP_UNIT="pi-sleep.service"
WIFI_UNIT="pi-wifi.service"
WIFI_TIMER="pi-wifi.timer"
UPDATES_UNIT="platform-updates.service"
UPDATES_TIMER="platform-updates.timer"
ARCHIVE_UNIT="journal-archive.service"
SNAPSHOT_UNIT="journal-snapshot.service"
SNAPSHOT_TIMER="journal-snapshot.timer"
TARGET="home-monitoring.target"
POLKIT_RULE="50-home-monitoring.rules"
POLKIT_DIR="/etc/polkit-1/rules.d"
BROKER_ACL="/etc/mosquitto/acl"
BROKER_GROUP="mosquitto"
BROKER_UNIT="mosquitto.service"
BROKER_DROPIN_DIR="/etc/systemd/system/mosquitto.service.d"
BROKER_DROPIN="/etc/systemd/system/mosquitto.service.d/hardening.conf"
BROKER_LOG="/etc/mosquitto/conf.d/log.conf"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
SERVICE_USER="briefing"
UI_USER="platform-ui"
NOTIFIER_USER="platform-notifier"
SENTINEL_USER="platform-sentinel"
METRICS_USER="platform-metrics"
UPDATES_USER="platform-updates"
WIFI_USER="pi-wifi"
SLEEP_USER="pi-sleep"
ARCHIVE_USER="journal-archive"
UNIT_USERS=("$SERVICE_USER" "$UI_USER" "$NOTIFIER_USER" "$SENTINEL_USER" "$METRICS_USER" "$UPDATES_USER" "$WIFI_USER" "$SLEEP_USER" "$ARCHIVE_USER")
CHECKOUT_GROUP="home-platform"
STATE_DIR="/var/lib/briefing-agent"
MOVED_STATE="metrics.db platform-audit.db notification-rules.json sleep-schedule.json sentinel-cursor.json sentinel-boot.json"
JOURNAL_DIR="/var/lib/home-platform-journal"
JOURNAL_GROUP="systemd-journal"
ENTRY_POINT="$ROOT/.venv/bin/briefing-agent"
UI_ENTRY_POINT="$ROOT/.venv/bin/platform-ui"
NOTIFIER_ENTRY_POINT="$ROOT/.venv/bin/platform-notifier"
SENTINEL_ENTRY_POINT="$ROOT/.venv/bin/platform-sentinel"
METRICS_ENTRY_POINT="$ROOT/.venv/bin/platform-metrics"
SLEEP_ENTRY_POINT="$ROOT/.venv/bin/pi-sleep"
WIFI_ENTRY_POINT="$ROOT/.venv/bin/pi-wifi"
UPDATES_ENTRY_POINT="$ROOT/.venv/bin/platform-updates"
ARCHIVE_ENTRY_POINT="$ROOT/.venv/bin/journal-archive"
STAGE_DIR="$HOME/.cache/briefing-agent-deploy"
STAGED_UNIT="$STAGE_DIR/$UNIT"
STAGED_UI_UNIT="$STAGE_DIR/$UI_UNIT"
STAGED_NOTIFIER_UNIT="$STAGE_DIR/$NOTIFIER_UNIT"
STAGED_SENTINEL_UNIT="$STAGE_DIR/$SENTINEL_UNIT"
STAGED_METRICS_UNIT="$STAGE_DIR/$METRICS_UNIT"
STAGED_SLEEP_UNIT="$STAGE_DIR/$SLEEP_UNIT"
STAGED_WIFI_UNIT="$STAGE_DIR/$WIFI_UNIT"
STAGED_WIFI_TIMER="$STAGE_DIR/$WIFI_TIMER"
STAGED_UPDATES_UNIT="$STAGE_DIR/$UPDATES_UNIT"
STAGED_UPDATES_TIMER="$STAGE_DIR/$UPDATES_TIMER"
STAGED_ARCHIVE_UNIT="$STAGE_DIR/$ARCHIVE_UNIT"
STAGED_SNAPSHOT_UNIT="$STAGE_DIR/$SNAPSHOT_UNIT"
STAGED_SNAPSHOT_TIMER="$STAGE_DIR/$SNAPSHOT_TIMER"
STAGED_TARGET="$STAGE_DIR/$TARGET"
STAGED_POLKIT_RULE="$STAGE_DIR/$POLKIT_RULE"
STAGED_ACL="$STAGE_DIR/mosquitto.acl"
STAGED_DROPIN="$STAGE_DIR/mosquitto-hardening.conf"
STAGED_LOG="$STAGE_DIR/mosquitto-log.conf"
VENV_PYTHON="$ROOT/.venv/bin/python"
PYTHON_DIR="/opt/uv/python"
SERVED_UI="$ROOT/frontend/build"
NODE_VERSION_FILE="$ROOT/frontend/.node-version"
NODE_PIN="$ROOT/frontend/.node-sha256"
NODE_DIST="https://nodejs.org/dist"
NODE_ARCH="linux-arm64"
TOOLCHAIN="$HOME/.local/share/home-platform-ui"
UI_WORK="$TOOLCHAIN/work"
UI_BUILT_FROM="$TOOLCHAIN/built-from"
NPM_CACHE="$TOOLCHAIN/npm-cache"
NOLOGIN="/usr/sbin/nologin"
STEPS='docs/manual-steps/raspberry-pi-host.md, "Raspberry Pi host"'
ALLOWLIST='docs/manual-steps/ssh-and-sudo.md, "SSH and sudo on the Pi"'
BROKER='docs/manual-steps/mqtt-broker.md, "One account per platform unit"'
CREDENTIALS='docs/manual-steps/raspberry-pi-host.md, "Setting a credential"'
SPLIT='docs/manual-steps/unit-users.md, "One user and one state directory per unit"'
LINK='docs/manual-steps/raspberry-pi-host.md, "The link this host is on"'
FRONTEND_STEPS='docs/manual-steps/platform-ui.md, "The frontend build"'

fail() {
    echo "install failed: $*" >&2
    exit 1
}

note() {
    echo "install: $*"
}

stage() {
    sed -e "s|__ROOT__|$ROOT|g" -e "s|__JOURNAL_DIR__|$JOURNAL_DIR|g" "$HERE/$1" >"$2"
    if grep -qE '__[A-Z_]+__' "$2"; then
        rm -f "$2"
        fail "$1 still holds a placeholder this script does not substitute"
    fi
}

as_service() {
    sudo -n -u "$SERVICE_USER" "$@"
}

as_user() {
    local user="$1"
    shift
    sudo -n -u "$user" "$@"
}

is_member() {
    id -nG "$1" | tr ' ' '\n' | grep -qxF "$CHECKOUT_GROUP"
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

fetch_node() {
    local fetch unpacked
    fetch="$(mktemp -d "$TOOLCHAIN/fetch.XXXXXX")"
    unpacked="$fetch/${NODE_TARBALL%.tar.xz}"
    note "fetching $NODE_TARBALL from $NODE_DIST"
    if ! curl --fail --silent --show-error --location --proto '=https' --proto-redir '=https' \
        --output "$fetch/$NODE_TARBALL" "$NODE_DIST/v$NODE_VERSION/$NODE_TARBALL"; then
        rm -rf "$fetch"
        fail "could not download $NODE_DIST/v$NODE_VERSION/$NODE_TARBALL. An install needs
nodejs.org whenever the Node pin changes. Nothing was unpacked and no unit was touched.
See $FRONTEND_STEPS"
    fi
    if ! (cd "$fetch" && sha256sum --check --strict --quiet "$NODE_PIN"); then
        rm -rf "$fetch"
        fail "$NODE_TARBALL does not match the SHA-256 in $NODE_PIN, so it is not the Node the
repository pins. It was deleted without being unpacked, and no unit was touched. See $FRONTEND_STEPS"
    fi
    if ! tar -xJf "$fetch/$NODE_TARBALL" -C "$fetch" --no-same-owner \
        || [ "$("$unpacked/bin/node" --version)" != "v$NODE_VERSION" ]; then
        rm -rf "$fetch"
        fail "$NODE_TARBALL matched its pin but did not unpack into a node that reports
v$NODE_VERSION. See $FRONTEND_STEPS"
    fi
    rm -rf "$NODE_HOME"
    mv "$unpacked" "$NODE_HOME"
    rm -rf "$fetch"
}

build_frontend() {
    [ "$(uname -m)" = "aarch64" ] || fail "this host is $(uname -m), and $NODE_PIN pins Node
for $NODE_ARCH alone, so the frontend cannot be built here"
    mkdir -p "$TOOLCHAIN"
    chmod 700 "$TOOLCHAIN"
    if [ ! -x "$NODE_HOME/bin/node" ]; then
        fetch_node
    fi
    rm -rf "$UI_WORK" "$SERVED_UI.new" "$SERVED_UI.old"
    mkdir "$UI_WORK"
    git -C "$ROOT" archive --format=tar "$UI_TREE" | tar -x -C "$UI_WORK" \
        || fail "could not export the frontend's tree $UI_TREE from $ROOT into $UI_WORK"
    note "building the frontend from tree $UI_TREE with Node $NODE_VERSION, about 30 s at 600 MB"
    (
        cd "$UI_WORK" \
            && export PATH="$NODE_HOME/bin:$PATH" npm_config_cache="$NPM_CACHE" \
                npm_config_update_notifier=false npm_config_fund=false npm_config_audit=false \
            && npm ci --ignore-scripts \
            && npm run build
    ) || fail "the frontend build failed, so $SERVED_UI is as it was and no unit was touched.
npm's output is above, and $UI_WORK is left to read until the next install. An install needs
registry.npmjs.org whenever the frontend changed. See $FRONTEND_STEPS"
    [ -f "$UI_WORK/build/index.html" ] \
        || fail "the frontend build wrote no index.html, so $SERVED_UI is as it was"
    mv "$UI_WORK/build" "$SERVED_UI.new"
    chmod -R u=rwX,go=rX "$SERVED_UI.new"
    UI_NEXT="$SERVED_UI.new"
    rm -rf "$UI_WORK"
    for old in "$TOOLCHAIN"/node-v*; do
        if [ "$old" != "$NODE_HOME" ]; then
            rm -rf "$old"
        fi
    done
    note "built the frontend into $SERVED_UI.new, which replaces $SERVED_UI as $UI_UNIT restarts"
}

swap_frontend() {
    if [ -e "$SERVED_UI" ]; then
        mv "$SERVED_UI" "$SERVED_UI.old"
    fi
    mv "$SERVED_UI.new" "$SERVED_UI"
    printf '%s\n' "$UI_TREE" >"$UI_BUILT_FROM"
    rm -rf "$SERVED_UI.old"
    note "swapped the frontend built from tree $UI_TREE into $SERVED_UI. $UI_UNIT hashes each
page's boot script as it starts, so it restarts next, before it serves a page of this build"
}

command -v uv >/dev/null 2>&1 || fail "uv is not on PATH"
UV="$(command -v uv)"

[ -f "$ROOT/config.toml" ] || fail "$ROOT/config.toml is missing — copy config.example.toml"
if [ -e "$ROOT/.env" ]; then
    note "$ROOT/.env is still there and nothing reads it. Production takes its credentials from
/etc/credstore, so the file is a second copy of every secret; delete it once the units run
from the credstore. See $CREDENTIALS"
fi

OWNER="$(stat -c %U "$ROOT")"

if ! getent group "$CHECKOUT_GROUP" >/dev/null; then
    note "creating the group $CHECKOUT_GROUP, which may read the checkout and nothing else"
    sudo -n groupadd --system "$CHECKOUT_GROUP" \
        || fail "could not create the group $CHECKOUT_GROUP. See $ALLOWLIST"
fi

for user in "${UNIT_USERS[@]}"; do
    if ! id "$user" >/dev/null 2>&1; then
        note "creating the service account $user"
        sudo -n useradd --system --user-group --no-create-home --shell "$NOLOGIN" --groups "$CHECKOUT_GROUP" "$user" \
            || fail "could not create the service account $user. See $ALLOWLIST"
    elif ! is_member "$user"; then
        note "adding $user to $CHECKOUT_GROUP, which is how it now reaches the checkout"
        sudo -n usermod --append --groups "$CHECKOUT_GROUP" "$user" \
            || fail "could not add $user to $CHECKOUT_GROUP. See $ALLOWLIST"
    fi
    as_user "$user" true || fail "cannot run a command as $user, so nothing below can be
proven about the account its unit runs as. sudo asks for a password unless true and test
as $user are allowed. See $STEPS and $ALLOWLIST"
done

for name in $MOVED_STATE; do
    if as_service test -e "$STATE_DIR/$name"; then
        fail "$STATE_DIR/$name is still in the agent's directory, and the unit that writes it
now runs as its own user with its own StateDirectory=. Started like this it would begin again
from nothing. Move the files once by hand, then run this script again. See $SPLIT"
    fi
done

if is_login_home "$ROOT"; then
    fail "$ROOT is a login user's home directory. This script will not widen one — move
the deployment checkout somewhere the service account may be let into. See $STEPS"
fi

note "setting $ROOT to group $CHECKOUT_GROUP, mode 750 — owner stays $OWNER"
sudo -n chgrp "$CHECKOUT_GROUP" "$ROOT" \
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

if ! as_service test -r "$ROOT/config.toml"; then
    note "letting $CHECKOUT_GROUP read $ROOT/config.toml"
    sudo -n chgrp "$CHECKOUT_GROUP" "$ROOT/config.toml" \
        || fail "could not set the group of $ROOT/config.toml. See $ALLOWLIST"
    sudo -n chmod g+r "$ROOT/config.toml" \
        || fail "could not set the mode of $ROOT/config.toml. See $ALLOWLIST"
fi

for user in "${UNIT_USERS[@]}"; do
    as_user "$user" test -x "$ROOT" \
        || fail "$user still cannot traverse $ROOT after repairing it, so its unit would be
enabled and never start. See $STEPS"
    as_user "$user" test -r "$ROOT/config.toml" \
        || fail "$user still cannot read $ROOT/config.toml after repairing it. Existence is not
enough — the owner and the mode have to let $CHECKOUT_GROUP in. See $STEPS"
done

sudo -n install -d -o "$OWNER" -g "$CHECKOUT_GROUP" -m 750 "$(dirname "$PYTHON_DIR")" "$PYTHON_DIR" \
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
    "$WIFI_UNIT" "$UPDATES_UNIT" "$ARCHIVE_UNIT"; do
    grep -qx "Environment=HOME_PLATFORM_PROFILE=production" "$HERE/$name" \
        || fail "$name does not set HOME_PLATFORM_PROFILE=production"
done

for name in "$UNIT" "$UI_UNIT" "$NOTIFIER_UNIT" "$SENTINEL_UNIT" "$METRICS_UNIT" "$SLEEP_UNIT" \
    "$WIFI_UNIT" "$WIFI_TIMER" "$UPDATES_UNIT" "$UPDATES_TIMER"; do
    grep -qx "PartOf=$TARGET" "$HERE/$name" \
        || fail "$name is not PartOf=$TARGET, so a stop of the target would leave it running"
done

for name in "$UNIT" "$UI_UNIT" "$NOTIFIER_UNIT" "$SENTINEL_UNIT" "$METRICS_UNIT" "$SLEEP_UNIT" \
    "$WIFI_TIMER" "$UPDATES_TIMER" "$ARCHIVE_UNIT"; do
    grep -qx "WantedBy=$TARGET" "$HERE/$name" \
        || fail "$name is not installed into $TARGET, which ADR 0001 D3 says groups every
platform unit"
done

grep -qx "User=$SLEEP_USER" "$HERE/$SLEEP_UNIT" \
    || fail "$SLEEP_UNIT does not run as $SLEEP_USER. ADR 0038 D2 runs it as its own user,
whom $POLKIT_RULE lets halt the board and nothing else, out of root and out of the web process."

for journal_unit in "$ARCHIVE_UNIT" "$SNAPSHOT_UNIT"; do
    grep -qx "User=$ARCHIVE_USER" "$HERE/$journal_unit" \
        || fail "$journal_unit does not run as $ARCHIVE_USER. ADR 0011 D6 runs both journal units
as that user and holds root only in fixed journalctl lines."
done

if grep -q "^PartOf=" "$HERE/$ARCHIVE_UNIT"; then
    fail "$ARCHIVE_UNIT is PartOf= a target. Its work is in ExecStop=, so stopping that target
would archive the journal then, and the shutdown that follows would find the unit already
stopped and archive nothing."
fi

if grep -q "^\[Install\]" "$HERE/$SNAPSHOT_UNIT"; then
    fail "$SNAPSHOT_UNIT carries an [Install] section, but $SNAPSHOT_TIMER is the only thing
that may trigger it."
fi

grep -qx "After=$ARCHIVE_UNIT systemd-journald.service local-fs.target" "$HERE/$SNAPSHOT_UNIT" \
    || fail "$SNAPSHOT_UNIT is not ordered after $ARCHIVE_UNIT, so at shutdown a snapshot could
still be copying when the archive starts. ADR 0011 D8 stops the snapshot first."

grep -qx "Unit=$SNAPSHOT_UNIT" "$HERE/$SNAPSHOT_TIMER" \
    || fail "$SNAPSHOT_TIMER does not name $SNAPSHOT_UNIT, so a boot cut at the wall would keep
no logs"

if grep -q "^\[Install\]" "$HERE/$WIFI_UNIT"; then
    fail "$WIFI_UNIT carries an [Install] section, but $WIFI_TIMER is the only thing that
may trigger it."
fi

grep -qx "User=$WIFI_USER" "$HERE/$WIFI_UNIT" \
    || fail "$WIFI_UNIT does not run as $WIFI_USER. A root unit with no capabilities still
starts a fully privileged one through systemd, so ADR 0038 D1 runs it as its own user, and
$POLKIT_RULE grants that user network-control and nothing else."

grep -qx "Unit=$WIFI_UNIT" "$HERE/$WIFI_TIMER" \
    || fail "$WIFI_TIMER does not name $WIFI_UNIT, so a Wi-Fi NetworkManager gave up on would
stay down until somebody power-cycles the board"

grep -qx "User=$UPDATES_USER" "$HERE/$UPDATES_UNIT" \
    || fail "$UPDATES_UNIT does not run as $UPDATES_USER. Every reading it takes is readable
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

grep -q "^ExecStart=__ROOT__/.venv/bin/pi-wifi " "$HERE/$WIFI_UNIT" \
    || fail "$WIFI_UNIT does not start the entry point this script builds at $WIFI_ENTRY_POINT"

grep -q "^ExecStart=__ROOT__/.venv/bin/platform-updates " "$HERE/$UPDATES_UNIT" \
    || fail "$UPDATES_UNIT does not start the entry point this script builds at
$UPDATES_ENTRY_POINT"

grep -q "^ExecStop=__ROOT__/.venv/bin/journal-archive " "$HERE/$ARCHIVE_UNIT" \
    || fail "$ARCHIVE_UNIT does not stop through the entry point this script builds at
$ARCHIVE_ENTRY_POINT"

grep -q "^ExecStart=__ROOT__/.venv/bin/journal-archive " "$HERE/$SNAPSHOT_UNIT" \
    || fail "$SNAPSHOT_UNIT does not start the entry point this script builds at
$ARCHIVE_ENTRY_POINT"

NODE_VERSION="$(cat "$NODE_VERSION_FILE")" || fail "$NODE_VERSION_FILE is missing"
read -r _ NODE_TARBALL <"$NODE_PIN" || fail "$NODE_PIN is missing or empty. See $FRONTEND_STEPS"
[ "$NODE_TARBALL" = "node-v$NODE_VERSION-$NODE_ARCH.tar.xz" ] \
    || fail "$NODE_PIN pins $NODE_TARBALL, but $NODE_VERSION_FILE says $NODE_VERSION, which
is the Node CI builds with. Change both in one commit, with the hash from nodejs.org's signed
SHASUMS256.txt. See $FRONTEND_STEPS"
NODE_HOME="$TOOLCHAIN/node-v$NODE_VERSION-$NODE_ARCH"
UI_TREE="$(git -C "$ROOT" rev-parse --verify --quiet HEAD:frontend)" \
    || fail "git cannot name the frontend's tree at HEAD in $ROOT"
UI_NEXT="$SERVED_UI"
if [ -f "$SERVED_UI/index.html" ] && [ "$(cat "$UI_BUILT_FROM" 2>/dev/null)" = "$UI_TREE" ]; then
    note "the frontend in $SERVED_UI is built from tree $UI_TREE already, which holds the Node
pin, the lockfile and the source"
    rm -rf "$SERVED_UI.new"
else
    build_frontend
fi
as_user "$UI_USER" test -r "$UI_NEXT/index.html" \
    || fail "$UI_USER cannot read $UI_NEXT/index.html, which it is to serve. See $FRONTEND_STEPS"
if as_user "$UI_USER" test -e "$TOOLCHAIN"; then
    fail "$UI_USER can reach $TOOLCHAIN, which holds Node, node_modules and the npm cache. It
may read the built files in $SERVED_UI and nothing of the toolchain. See $FRONTEND_STEPS"
fi

"$UV" sync --project "$ROOT" --frozen || fail "uv sync"
AGENT_CONFIG="$(HOME_PLATFORM_PROFILE=production "$UV" run --project "$ROOT" --frozen briefing-agent \
    --config "$ROOT/config.toml" check-config)" || fail "configuration rejected"
printf '%s\n' "$AGENT_CONFIG"
STATE_PATH="$(printf '%s\n' "$AGENT_CONFIG" | sed -n 's|^state  *\(.*\) (schema .*$|\1|p')"
[ -n "$STATE_PATH" ] \
    || fail "check-config printed no state path, so this script cannot tell whether the
state database is a path $UNIT is allowed to write. Its StateDirectory= is $STATE_DIR and
nothing else, because ProtectSystem=strict makes the rest of /var read-only."
case "$STATE_PATH" in
    "$STATE_DIR"/*) ;;
    *) fail "the production state database is $STATE_PATH, which is outside $STATE_DIR.
$UNIT sets ProtectSystem=strict and StateDirectory=${STATE_DIR##*/}, so the agent would start and
then fail to open its own state. Either drop [general] state_db from $ROOT/config.toml and
let the profile layout choose the path, or point it inside $STATE_DIR." ;;
esac
HOME_PLATFORM_PROFILE=production "$UV" run --project "$ROOT" --frozen platform-ui \
    --config "$ROOT/config.toml" check-config \
    || fail "the platform UI rejected its configuration"
HOME_PLATFORM_PROFILE=production "$UV" run --project "$ROOT" --frozen platform-notifier \
    --config "$ROOT/config.toml" check-config || fail "the notifier rejected its configuration.
[notifier] channels and a table for each channel it names, such as [notifier.telegram]
chat_id, are required in $ROOT/config.toml. See $STEPS"
HOME_PLATFORM_PROFILE=production "$UV" run --project "$ROOT" --frozen pi-sleep \
    --config "$ROOT/config.toml" check-config || fail "the sleep schedule was rejected. Both
halves read [briefing] send_at from $ROOT/config.toml and refuse a window that would cover it,
per ADR 0008 D4, and the enactor will not sleep at all if that key cannot be read."
HOME_PLATFORM_PROFILE=production "$UV" run --project "$ROOT" --frozen pi-wifi \
    check-config || fail "the Wi-Fi recovery found nothing to recover. It needs a wifi device
and a NetworkManager connection on it that autoconnects. See $LINK"
HOME_PLATFORM_PROFILE=production "$UV" run --project "$ROOT" --frozen journal-archive \
    check-config || fail "journal-archive could not report its archive at $JOURNAL_DIR"
HOME_PLATFORM_PROFILE=production "$UV" run --project "$ROOT" --frozen platform-updates \
    --config "$ROOT/config.toml" check-config || fail "the update check rejected its
configuration. It reads [broker] from $ROOT/config.toml like every other service. See $BROKER"
HOME_PLATFORM_PROFILE=production "$UV" run --project "$ROOT" --frozen platform-metrics \
    --config "$ROOT/config.toml" check-config || fail "the metrics sampler rejected its
configuration. It reads [broker] from $ROOT/config.toml like every other service. See $BROKER"
HOME_PLATFORM_PROFILE=production "$UV" run --project "$ROOT" --frozen python -m home_platform.bus \
    --config "$ROOT/config.toml" check-config || fail "the broker configuration was rejected.
[broker] in $ROOT/config.toml is host and port only; the account is a credential in
/etc/credstore, which this script cannot read. The restart of each unit below is what proves it
was supplied: a unit missing a required credential exits before it reports ready. See $BROKER"

INTERPRETER="$(readlink -f "$VENV_PYTHON")" \
    || fail "$VENV_PYTHON does not resolve to an interpreter after uv sync"

for pair in "$SERVICE_USER:$ENTRY_POINT" "$UI_USER:$UI_ENTRY_POINT" \
    "$NOTIFIER_USER:$NOTIFIER_ENTRY_POINT" "$SENTINEL_USER:$SENTINEL_ENTRY_POINT" \
    "$METRICS_USER:$METRICS_ENTRY_POINT" "$UPDATES_USER:$UPDATES_ENTRY_POINT" \
    "$WIFI_USER:$WIFI_ENTRY_POINT" "$SLEEP_USER:$SLEEP_ENTRY_POINT" \
    "$ARCHIVE_USER:$ARCHIVE_ENTRY_POINT"; do
    user="${pair%%:*}"
    entry="${pair#*:}"
    as_user "$user" test -x "$entry" \
        || fail "$user cannot execute $entry, which is what its unit's ExecStart names.
uv sync built it as $OWNER, and $user has to be able to run it. See $STEPS"
    as_user "$user" test -x "$INTERPRETER" \
        || fail "$user cannot execute $INTERPRETER, which is the interpreter $entry names in
its shebang. The console script being executable is not enough: exec fails with 203/EXEC and
systemd reports it as the unit, not as the interpreter. uv keeps a managed interpreter under
\$HOME unless UV_PYTHON_INSTALL_DIR says otherwise, which this script sets to $PYTHON_DIR.
See $STEPS"
done

if [ -d "$JOURNAL_DIR" ] && [ "$(stat -c %U "$JOURNAL_DIR")" = root ]; then
    note "handing $JOURNAL_DIR to $ARCHIVE_USER, once, while root still owns it"
    sudo -n chown -R "$ARCHIVE_USER" "$JOURNAL_DIR" \
        || fail "sudo refused chown -R for $JOURNAL_DIR. ADR 0011 D6 hands the archive to
$ARCHIVE_USER once, while root still owns it. See $ALLOWLIST"
fi
sudo -n install -d -o "$ARCHIVE_USER" -g "$JOURNAL_GROUP" -m 2750 "$JOURNAL_DIR" \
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
stage "$WIFI_UNIT" "$STAGED_WIFI_UNIT"
stage "$WIFI_TIMER" "$STAGED_WIFI_TIMER"
stage "$UPDATES_UNIT" "$STAGED_UPDATES_UNIT"
stage "$UPDATES_TIMER" "$STAGED_UPDATES_TIMER"
stage "$ARCHIVE_UNIT" "$STAGED_ARCHIVE_UNIT"
stage "$SNAPSHOT_UNIT" "$STAGED_SNAPSHOT_UNIT"
stage "$SNAPSHOT_TIMER" "$STAGED_SNAPSHOT_TIMER"
install -m 600 "$ROOT/deploy/polkit/$POLKIT_RULE" "$STAGED_POLKIT_RULE"
install -m 600 "$ROOT/deploy/mosquitto/acl" "$STAGED_ACL"
install -m 600 "$ROOT/deploy/mosquitto/hardening.conf" "$STAGED_DROPIN"
install -m 600 "$ROOT/deploy/mosquitto/log.conf" "$STAGED_LOG"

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
sudo -n install -o root -g root -m 644 "$STAGED_WIFI_UNIT" "/etc/systemd/system/$WIFI_UNIT" \
    || fail "sudo refused the install of $STAGED_WIFI_UNIT into /etc/systemd/system. See $ALLOWLIST"
sudo -n install -o root -g root -m 644 "$STAGED_WIFI_TIMER" "/etc/systemd/system/$WIFI_TIMER" \
    || fail "sudo refused the install of $STAGED_WIFI_TIMER into /etc/systemd/system. See $ALLOWLIST"
sudo -n install -o root -g root -m 644 "$STAGED_UPDATES_UNIT" "/etc/systemd/system/$UPDATES_UNIT" \
    || fail "sudo refused the install of $STAGED_UPDATES_UNIT into /etc/systemd/system. See $ALLOWLIST"
sudo -n install -o root -g root -m 644 "$STAGED_UPDATES_TIMER" "/etc/systemd/system/$UPDATES_TIMER" \
    || fail "sudo refused the install of $STAGED_UPDATES_TIMER into /etc/systemd/system. See $ALLOWLIST"
sudo -n install -o root -g root -m 644 "$STAGED_ARCHIVE_UNIT" "/etc/systemd/system/$ARCHIVE_UNIT" \
    || fail "sudo refused the install of $STAGED_ARCHIVE_UNIT into /etc/systemd/system. See $ALLOWLIST"
sudo -n install -o root -g root -m 644 "$STAGED_SNAPSHOT_UNIT" "/etc/systemd/system/$SNAPSHOT_UNIT" \
    || fail "sudo refused the install of $STAGED_SNAPSHOT_UNIT into /etc/systemd/system. See $ALLOWLIST"
sudo -n install -o root -g root -m 644 "$STAGED_SNAPSHOT_TIMER" "/etc/systemd/system/$SNAPSHOT_TIMER" \
    || fail "sudo refused the install of $STAGED_SNAPSHOT_TIMER into /etc/systemd/system. See $ALLOWLIST"
sudo -n install -o root -g root -m 644 "$STAGED_POLKIT_RULE" "$POLKIT_DIR/$POLKIT_RULE" \
    || fail "sudo refused the install of $STAGED_POLKIT_RULE into $POLKIT_DIR. It is the grant
that lets $UI_USER start, stop and restart the units the dashboard controls, $WIFI_USER
bring a connection up and $SLEEP_USER halt the board, and nothing else; polkit reads it without a restart. See $ALLOWLIST"
getent group "$BROKER_GROUP" >/dev/null \
    || fail "there is no group $BROKER_GROUP, so mosquitto is not installed and $BROKER_ACL has
no reader. See $BROKER"
ACL_INSTALLED="$(
    sudo -n install -C -v -o root -g "$BROKER_GROUP" -m 640 "$STAGED_ACL" "$BROKER_ACL"
)" || fail "sudo refused the install of $STAGED_ACL as $BROKER_ACL. See $ALLOWLIST"
if [ -n "$ACL_INSTALLED" ]; then
    note "$BROKER_ACL changed — reloading the broker, which rereads it without dropping a client"
    sudo -n systemctl reload "$BROKER_UNIT" \
        || fail "sudo refused systemctl reload $BROKER_UNIT, so the broker still enforces the ACL
it last read, and a unit whose grant changed may be refused without a word. See $ALLOWLIST"
fi
sudo -n install -d -o root -g root -m 755 "$BROKER_DROPIN_DIR" \
    || fail "sudo refused creating $BROKER_DROPIN_DIR. See $ALLOWLIST"
DROPIN_INSTALLED="$(
    sudo -n install -C -v -o root -g root -m 644 "$STAGED_DROPIN" "$BROKER_DROPIN"
)" || fail "sudo refused the install of $STAGED_DROPIN as $BROKER_DROPIN. See $ALLOWLIST"
LOG_INSTALLED="$(
    sudo -n install -C -v -o root -g root -m 644 "$STAGED_LOG" "$BROKER_LOG"
)" || fail "sudo refused the install of $STAGED_LOG as $BROKER_LOG. See $ALLOWLIST"
rm -f "$STAGED_TARGET" "$STAGED_UNIT" "$STAGED_UI_UNIT" "$STAGED_NOTIFIER_UNIT" "$STAGED_SENTINEL_UNIT" "$STAGED_SLEEP_UNIT" \
    "$STAGED_WIFI_UNIT" "$STAGED_WIFI_TIMER" "$STAGED_METRICS_UNIT" "$STAGED_UPDATES_UNIT" "$STAGED_UPDATES_TIMER" "$STAGED_ARCHIVE_UNIT" "$STAGED_SNAPSHOT_UNIT" "$STAGED_SNAPSHOT_TIMER" "$STAGED_POLKIT_RULE" \
    "$STAGED_ACL" "$STAGED_DROPIN" "$STAGED_LOG"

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
sudo -n systemctl reenable "$SLEEP_UNIT" \
    || fail "sudo refused systemctl reenable $SLEEP_UNIT. See $ALLOWLIST"
sudo -n systemctl reenable "$WIFI_TIMER" \
    || fail "sudo refused systemctl reenable $WIFI_TIMER. The timer is what gets enabled —
$WIFI_UNIT is triggered and never enabled. See $ALLOWLIST"
sudo -n systemctl reenable "$UPDATES_TIMER" \
    || fail "sudo refused systemctl reenable $UPDATES_TIMER. The timer is what gets enabled —
$UPDATES_UNIT is triggered and never enabled, the same way $WIFI_UNIT is. See $ALLOWLIST"
sudo -n systemctl reenable "$ARCHIVE_UNIT" \
    || fail "sudo refused systemctl reenable $ARCHIVE_UNIT. See $ALLOWLIST"
sudo -n systemctl reenable "$SNAPSHOT_TIMER" \
    || fail "sudo refused systemctl reenable $SNAPSHOT_TIMER. The timer is what gets enabled —
$SNAPSHOT_UNIT is triggered and never enabled, the same way $WIFI_UNIT is. See $ALLOWLIST"
sudo -n systemctl start "$TARGET" \
    || fail "sudo refused systemctl start $TARGET. See $ALLOWLIST"
not_ready() {
    systemctl --no-pager --lines=30 status "$1" >&2 || true
    fail "$1 did not report ready. It is Type=notify, so the restart waits for READY=1 and fails
when the unit exits or times out first — read the status above. A credential missing from
/etc/credstore shows there as one systemd did not supply; see $CREDENTIALS. A restart sudo
refused prints 'a password is required' instead; see $ALLOWLIST"
}
if [ -n "$DROPIN_INSTALLED$LOG_INSTALLED" ]; then
    note "$BROKER_DROPIN or $BROKER_LOG changed — restarting the broker, which drops every client until the units below restart"
    sudo -n systemctl restart "$BROKER_UNIT" || not_ready "$BROKER_UNIT"
fi
sudo -n systemctl restart "$UNIT" || not_ready "$UNIT"
if [ "$UI_NEXT" != "$SERVED_UI" ]; then
    swap_frontend
fi
sudo -n systemctl restart "$UI_UNIT" || not_ready "$UI_UNIT"
sudo -n systemctl restart "$NOTIFIER_UNIT" || not_ready "$NOTIFIER_UNIT"
sudo -n systemctl restart "$SENTINEL_UNIT" || not_ready "$SENTINEL_UNIT"
sudo -n systemctl restart "$METRICS_UNIT" || not_ready "$METRICS_UNIT"
sudo -n systemctl start "$WIFI_TIMER" \
    || fail "sudo refused systemctl start $WIFI_TIMER. See $ALLOWLIST"
sudo -n systemctl start "$UPDATES_TIMER" \
    || fail "sudo refused systemctl start $UPDATES_TIMER. See $ALLOWLIST"
sudo -n systemctl start "$ARCHIVE_UNIT" \
    || fail "sudo refused systemctl start $ARCHIVE_UNIT. Start and never restart: its work is
in ExecStop=, so a restart would archive the journal in the middle of a boot. See $ALLOWLIST"
sudo -n systemctl start "$SNAPSHOT_TIMER" \
    || fail "sudo refused systemctl start $SNAPSHOT_TIMER. See $ALLOWLIST"
note "restarting $SLEEP_UNIT last: inside a sleep window its first tick halts the board"
sudo -n systemctl restart "$SLEEP_UNIT" || not_ready "$SLEEP_UNIT"

for name in "$TARGET" "$UNIT" "$UI_UNIT" "$NOTIFIER_UNIT" "$SENTINEL_UNIT" "$METRICS_UNIT" \
    "$SLEEP_UNIT" "$WIFI_TIMER" "$UPDATES_TIMER" "$ARCHIVE_UNIT" "$SNAPSHOT_TIMER"; do
    systemctl is-active --quiet "$name" || {
        systemctl --no-pager --lines=30 status "$name" >&2 || true
        fail "$name is not active"
    }
done

echo "$TARGET, $UNIT, $UI_UNIT, $NOTIFIER_UNIT, $SENTINEL_UNIT, $METRICS_UNIT, $SLEEP_UNIT, $WIFI_TIMER, $UPDATES_TIMER, $ARCHIVE_UNIT and $SNAPSHOT_TIMER installed from $ROOT and running"
