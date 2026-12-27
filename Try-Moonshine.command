#!/bin/sh
set -eu
cd "$(dirname "$0")"
export MYME_HOME="$PWD"
export MYME_ASR=moon-medium
export MYME_ENDPOINT=adaptive
exec ./bin/macos/MyMe.app/Contents/MacOS/myme "$@"
