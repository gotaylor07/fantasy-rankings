#!/bin/bash
# Build Fantasy Rankings.app, put it in ~/Applications and add it to the Dock. Safe to rerun.
# Needs Xcode or its command line tools (xcode-select --install).
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
app="$HOME/Applications/Fantasy Rankings.app"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
new="$tmp/Fantasy Rankings.app"
mkdir -p "$new/Contents/MacOS" "$new/Contents/Resources" "$HOME/Applications"

xcrun swiftc -O -swift-version 5 -target "$(uname -m)-apple-macos13.0" "$here/main.swift" \
  -o "$new/Contents/MacOS/FantasyRankings"

# Icon: the site's own, inset to the margin Mac icons use.
set="$tmp/AppIcon.iconset"
mkdir "$set"
sips -z 824 824 "$here/../rankings/static/icon-512.png" --out "$tmp/art.png" >/dev/null
sips -p 1024 1024 "$tmp/art.png" --out "$tmp/icon.png" >/dev/null
for s in 16 32 128 256 512; do
  sips -z $s $s "$tmp/icon.png" --out "$set/icon_${s}x${s}.png" >/dev/null
  sips -z $((s * 2)) $((s * 2)) "$tmp/icon.png" --out "$set/icon_${s}x${s}@2x.png" >/dev/null
done
iconutil -c icns "$set" -o "$new/Contents/Resources/AppIcon.icns"

cat > "$new/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>Fantasy Rankings</string>
  <key>CFBundleIdentifier</key><string>io.github.gotaylor07.fantasy-rankings</string>
  <key>CFBundleExecutable</key><string>FantasyRankings</string>
  <key>CFBundleIconFile</key><string>AppIcon</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>CFBundleVersion</key><string>1</string>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>LSApplicationCategoryType</key><string>public.app-category.sports</string>
  <key>NSHighResolutionCapable</key><true/>
</dict></plist>
PLIST
codesign --force --sign - "$new"

rm -rf "$app"
mv "$new" "$app"
echo "Installed $app"

# Add to the Dock once.
if ! defaults read com.apple.dock persistent-apps | grep -q 'Fantasy%20Rankings.app'; then
  url="file://${app// /%20}/"
  defaults write com.apple.dock persistent-apps -array-add \
    "<dict><key>tile-data</key><dict><key>file-data</key><dict><key>_CFURLString</key><string>$url</string><key>_CFURLStringType</key><integer>15</integer></dict></dict></dict>"
  killall Dock
  echo "Added to the Dock"
fi
