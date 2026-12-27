#!/bin/sh
set -eu
cd "$(dirname "$0")"
export MYME_ASR=futo
export MYME_ENDPOINT=adaptive
exec ./bin/macos/MyMe.app/Contents/MacOS/myme "$@"
