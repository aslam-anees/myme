#!/bin/sh
set -eu
cd "$(dirname "$0")"
export MYME_HOME="$PWD"
export MYME_ASR=moon-small
# Uncomment to restore the optional Tiny + Small hybrid.
# export MYME_ASR=moon-hybrid
export MYME_ENDPOINT=adaptive
export MYME_STAGED=1
exec ./bin/macos/MyMe.app/Contents/MacOS/myme "$@"
