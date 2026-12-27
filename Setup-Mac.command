#!/bin/sh
set -eu
cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
if ! command -v python3.11 >/dev/null || ! xcode-select -p >/dev/null 2>&1; then
    echo "Install Python 3.11 and Xcode Command Line Tools first. See README.md."
    exit 1
fi
echo "Installing MyMe models and tools into your user account. This requires internet access."
python3.11 engine/prepare.py
app="bin/macos/MyMe.app"
if [ ! -x "$app/Contents/MacOS/myme" ]; then
    echo "Runtime ready. Build the desktop app with scripts/build-macos.sh."
    exit 0
fi
echo "Testing speech and chat with generated audio. No microphone or speaker access."
"$app/Contents/MacOS/myme-engine" --check-voice || {
    code=$?
    echo "Voice check failed with code $code. See README.md."
    exit "$code"
}
echo "Voice check passed. Hold the top right red button to talk."
open "$app"
