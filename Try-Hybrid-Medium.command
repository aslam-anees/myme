#!/bin/sh
set -eu
cd "$(dirname "$0")"
export MYME_HOME="$PWD"
export MYME_ENDPOINT=adaptive
export MYME_ASR=moon-hybrid
export MYME_STAGED=1
export MYME_MOON_RETRY=medium
exec ./bin/macos/MyMe.app/Contents/MacOS/myme "$@"
