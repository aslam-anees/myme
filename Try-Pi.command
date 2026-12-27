#!/bin/sh
# Desktop replay only. An optional board timing file must be an absolute path.
set -eu
cd "$(dirname "$0")"
if [ "$#" -gt 0 ]; then
    export MYME_PI_PROFILE="$1"
fi
if [ -n "${MYME_PI_PROFILE:-}" ]; then
    "$HOME/Library/Application Support/MyMe/private/venv/bin/python" -c 'import os,sys; sys.path.insert(0,"engine"); os.environ["MYME_PI_SIM"]="1"; from pi_timing import profile; profile()'
fi
export MYME_HOME="$PWD" MYME_ASR=moon-medium MYME_STAGED=1 MYME_ENDPOINT=adaptive
exec ./bin/macos/MyMe.app/Contents/MacOS/myme --pi-sim
