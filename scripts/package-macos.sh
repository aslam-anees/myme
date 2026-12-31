#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
APP="$ROOT/bin/macos/MyMe.app"
CONTENTS="$APP/Contents"
SIGN_IDENTITY="${MYME_MACOS_SIGN_IDENTITY:--}"
rm -rf "$CONTENTS/Resources/engine"
mkdir -p "$CONTENTS/MacOS" "$CONTENTS/Resources/engine"
rm -f "$CONTENTS/MacOS/myme-browser" "$CONTENTS/MacOS/myme-browser.new" "$CONTENTS/MacOS/libmyme-browser.dylib" "$CONTENTS/MacOS/libmyme-browser.dylib.new"
swiftc -emit-library -module-name MyMeBrowser "$ROOT/scripts/browser.swift" -framework AppKit -framework WebKit -o "$CONTENTS/MacOS/libmyme-browser.dylib"
codesign --force --sign "$SIGN_IDENTITY" --timestamp=none "$CONTENTS/MacOS/libmyme-browser.dylib"
for exe in myme myme-engine; do
    cp "$ROOT/bin/macos/$exe" "$CONTENTS/MacOS/$exe.new"
    if [ "$exe" = myme-engine ] && [ "$SIGN_IDENTITY" != "-" ]; then
        codesign --force --sign "$SIGN_IDENTITY" --identifier ai.myme.engine --timestamp=none "$CONTENTS/MacOS/$exe.new"
    fi
    if cmp -s "$CONTENTS/MacOS/$exe.new" "$CONTENTS/MacOS/$exe"; then
        rm "$CONTENTS/MacOS/$exe.new"
    else
        mv -f "$CONTENTS/MacOS/$exe.new" "$CONTENTS/MacOS/$exe"
    fi
done
for f in "$ROOT"/engine/greetings.npz "$ROOT"/engine/public_topics.gz "$ROOT"/engine/land.bin "$ROOT"/engine/*.py "$ROOT"/engine/*.cpp "$ROOT"/engine/*.h "$ROOT"/engine/*.json "$ROOT"/engine/*.pte "$ROOT"/engine/*requirements.txt "$ROOT"/engine/README.md; do
    [ ! -f "$f" ] || cp "$f" "$CONTENTS/Resources/engine/"
done
cp -R "$ROOT/engine/native" "$CONTENTS/Resources/engine/"
cp "$ROOT/assets/FLUENT-LICENSE" "$CONTENTS/Resources/FLUENT-LICENSE"
cat > "$CONTENTS/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleName</key><string>MyMe</string>
<key>CFBundleDisplayName</key><string>MyMe</string>
<key>CFBundleIdentifier</key><string>ai.myme.desktop</string>
<key>CFBundleExecutable</key><string>myme</string>
<key>CFBundleIconFile</key><string>MyMe.icns</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleShortVersionString</key><string>1.0.0</string>
<key>CFBundleVersion</key><string>1</string>
<key>NSHighResolutionCapable</key><true/>
<key>NSCameraUsageDescription</key><string>Triple-click Home to view the camera and answer questions locally. Frames stay in memory.</string>
<key>NSMicrophoneUsageDescription</key><string>MyMe listens continuously and saves nearby speech as encrypted local text for voice conversations. Pause in the menu.</string>
</dict></plist>
PLIST
ICONDIR=$(mktemp -d)/MyMe.iconset
mkdir -p "$ICONDIR"
swift "$ROOT/scripts/icon.swift" "$(dirname "$ICONDIR")/icon.png"
for size in 16 32 128 256 512; do
    sips -z "$size" "$size" "$(dirname "$ICONDIR")/icon.png" --out "$ICONDIR/icon_${size}x${size}.png" >/dev/null
    double=$((size * 2))
    sips -z "$double" "$double" "$(dirname "$ICONDIR")/icon.png" --out "$ICONDIR/icon_${size}x${size}@2x.png" >/dev/null
done
iconutil -c icns "$ICONDIR" -o "$CONTENTS/Resources/MyMe.icns"
python3 -c 'import shutil,sys; shutil.rmtree(sys.argv[1])' "$(dirname "$ICONDIR")"
plutil -lint "$CONTENTS/Info.plist"
codesign --force --sign "$SIGN_IDENTITY" --timestamp=none "$APP"
codesign --verify --deep --strict "$APP"
