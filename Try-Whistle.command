#!/bin/sh
set -eu
cd "$(dirname "$0")"
export MYME_HOME="$PWD"
export MYME_ASR=whistle
export MYME_ENDPOINT=adaptive
export MYME_STAGED=1
exec ./bin/macos/MyMe.app/Contents/MacOS/myme "$@"
