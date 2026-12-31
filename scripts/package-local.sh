#!/bin/sh
# Assemble locally built files only. Do not bundle any application-data directory.
set -eu
cd "$(dirname "$0")/.."
mkdir -p bin/packages
platform=${1:-all}
make_package() {
    [ "$platform" = all ] || [ "$platform" = "$1" ] || return 0
    file="bin/packages/MyMe-$1.zip"
    shift
    rm -f "$file"
    for source in engine/*.cpp engine/*.h; do
        [ ! -f "$source" ] || set -- "$@" "$source"
    done
    zip -q -r "$file" LICENSE NOTICE README.md docs/guide.md docs/architecture.md docs/local-context.md docs/tinyasr-benchmark.md docs/myme-desk.webp docs/myme-workbench.webp docs/myme-wiring.svg assets/FLUENT-LICENSE assets/README.md engine/*.py engine/native/tinyasr engine/greetings.npz engine/public_topics.gz engine/land.bin engine/README.md engine/*requirements.txt "$@" -x '*.DS_Store' '*__pycache__*'
    unzip -tq "$file"
}
make_package mac-arm64 Setup-Mac.command Try-Pi.command Try-Moonshine.command docs/pi-timing.md bin/macos/MyMe.app scripts/fetch_moon_stream.py scripts/build_moon_lowmem.py scripts/moon_phased.patch
make_package windows-x64 Setup-Windows.cmd bin/windows/myme.exe bin/windows/myme-engine.exe
make_package pi5 firmware/myme/secure_link.h scripts/pair-device.py firmware/myme/myme.ino firmware/platformio.ini docs/pi-timing.md scripts/fetch_moon_stream.py scripts/build_moon_lowmem.py scripts/moon_phased.patch scripts/calibrate_pi.py scripts/pi_budget.py scripts/pi-options.py scripts/pi-device.sh scripts/bench_turn.py bin/pi5/myme-engine bin/pi5/myme-uart
(cd bin && shasum -a 256 packages/*.zip > SHA256SUMS)
