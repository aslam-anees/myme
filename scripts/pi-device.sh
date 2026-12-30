#!/bin/sh
# Run on the private processor with its UART attached to the display.
set -eu
cd "$(dirname "$0")/.."
export MYME_HOME="$PWD"
export MYME_STAGED=1
# Never add desktop timing delays on real hardware.
export MYME_PI_SIM=0
export MYME_ASR="${MYME_ASR:-tinyasr}"
# Keep existing keys untouched. An explicit external key takes precedence.
if [ -z "${MYME_KEY_FILE:-}" ] && [ -z "${MYME_SESSION_ONLY:-}" ]; then
    private="${MYME_DATA_DIR:-${XDG_DATA_HOME:-$HOME/.local/share}/MyMe}/private"
    umask 077
    mkdir -p "$private"
    export MYME_KEY_FILE="$private/device.key"
    if [ ! -e "$MYME_KEY_FILE" ] && [ ! -e "$private/vault.v1" ]; then
        (set -C; head -c 32 /dev/urandom >"$MYME_KEY_FILE")
    fi
fi
if [ "${1:-}" = "--options" ]; then
    exec python3 scripts/pi-options.py
fi
export MYME_PAIR_KEY_FILE="${MYME_PAIR_KEY_FILE:-${MYME_DATA_DIR:-${XDG_DATA_HOME:-$HOME/.local/share}/MyMe}/private/link.key}"
if [ ! -f "$MYME_PAIR_KEY_FILE" ]; then
    echo "Pair the display first. Set MYME_PAIR_KEY_FILE to its private pairing key." >&2
    exit 1
fi
port="${MYME_UART:-/dev/serial0}"
if [ -n "${MYME_MIRROR_UART:-}" ]; then
    if [ "$port" -ef "$MYME_MIRROR_UART" ]; then
        echo "Use separate UARTs for the two displays." >&2
        exit 1
    fi
    : "${MYME_MIRROR_KEY_FILE:?Pair the second display with a separate key}"
    stty -F "$MYME_MIRROR_UART" 115200 raw -echo -ixon -ixoff -crtscts
fi
stty -F "$port" 115200 raw -echo -ixon -ixoff -crtscts
exec bin/pi5/myme-uart <"$port" >"$port"
