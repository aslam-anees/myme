#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-${TMPDIR:-/tmp}/myme-cargo-target}"
cargo test --release --locked --manifest-path "$ROOT/Cargo.toml"
cargo build --locked --release --manifest-path "$ROOT/Cargo.toml"
mkdir -p "$ROOT/bin/macos"
cp "$CARGO_TARGET_DIR/release/myme" "$ROOT/bin/macos/myme"
cp "$CARGO_TARGET_DIR/release/myme-engine" "$ROOT/bin/macos/myme-engine"
strip -x "$ROOT/bin/macos/myme"
strip -x "$ROOT/bin/macos/myme-engine"
"$ROOT/scripts/package-macos.sh"

if [ "${1:-}" = "--check-voice" ]; then
    if "$ROOT/bin/macos/MyMe.app/Contents/MacOS/myme-engine" --check-voice; then
        echo "Voice pipeline check passed"
    else
        code=$?
        echo "Voice pipeline check failed (exit $code)" >&2
        exit "$code"
    fi
fi
