#!/bin/sh
# Build the native setup window in a private folder. No secrets in command arguments.
set -eu
umask 077
root=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
source_file="$root/plugins/reel-studio/skills/edit/scripts/connect-gemini.swift"
tmp=$(/usr/bin/mktemp -d "${TMPDIR:-/tmp}/reel-gemini.XXXXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
app="$tmp/Reel Studio Gemini.app"
mkdir -p "$app/Contents/MacOS"
cat > "$app/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
<key>CFBundleExecutable</key><string>ReelStudioGemini</string>
<key>CFBundleIdentifier</key><string>com.trafimbrokh.reel-studio.gemini</string>
<key>CFBundleName</key><string>Reel Studio Gemini</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleVersion</key><string>1</string>
<key>NSHighResolutionCapable</key><true/>
</dict></plist>
PLIST
/usr/bin/xcrun swiftc -parse-as-library -target "$(uname -m)-apple-macosx14.0" "$source_file" \
    -o "$app/Contents/MacOS/ReelStudioGemini"
/usr/bin/codesign --force --sign - "$app"
/usr/bin/open -n -W "$app"
