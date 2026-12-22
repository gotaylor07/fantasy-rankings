#!/bin/bash
# Build Fantasy Rankings.app with its Matchup widget, put it in ~/Applications and add it to the Dock. Safe to rerun.
# Needs Xcode, signed in to an Apple account (Settings > Accounts; a free one works): macOS only runs signed widgets.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
app="$HOME/Applications/Fantasy Rankings.app"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
new="$tmp/Fantasy Rankings.app"
mkdir -p "$HOME/Applications"

identity="$(security find-identity -v -p codesigning | awk '/Apple Development/ {print $2; exit}')"
if [ -z "$identity" ]; then
  echo "No Apple Development certificate. In Xcode: Settings > Accounts > your account > Manage Certificates > + > Apple Development." >&2
  exit 1
fi
# The app and widget share a small store named after the certificate's team.
team="$(security find-certificate -a -c "Apple Development" -Z -p | awk -v id="$identity" '/^SHA-1/ {on = ($3 == id)} on && !/^SHA/' \
  | openssl x509 -noout -subject -nameopt multiline | awk '/organizationalUnitName/ {print $3}')"
group="$team.fantasy-rankings"

xcodebuild -quiet -project "$here/FantasyRankings.xcodeproj" -target FantasyRankings -configuration Release \
  SYMROOT="$tmp/build" OBJROOT="$tmp/obj" ARCHS="$(uname -m)" ONLY_ACTIVE_ARCH=NO CODE_SIGNING_ALLOWED=NO FR_APP_GROUP="$group"
mv "$tmp/build/Release/FantasyRankings.app" "$new"
mkdir -p "$new/Contents/Resources"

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

# Sign inside out. Widgets must be sandboxed; this one may only use the network and the shared store.
entitle() {
  printf '<?xml version="1.0" encoding="UTF-8"?><plist version="1.0"><dict><key>com.apple.security.application-groups</key><array><string>%s</string></array>%s</dict></plist>' "$group" "$1"
}
entitle "" > "$tmp/app.entitlements"
entitle "<key>com.apple.security.app-sandbox</key><true/><key>com.apple.security.network.client</key><true/>" > "$tmp/widget.entitlements"
codesign --force --options runtime --timestamp=none --sign "$identity" --entitlements "$tmp/widget.entitlements" "$new/Contents/PlugIns/MatchupWidget.appex"
codesign --force --options runtime --timestamp=none --sign "$identity" --entitlements "$tmp/app.entitlements" "$new"

rm -rf "$app"
mv "$new" "$app"
/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -f "$app"
echo "Installed $app"

# Add to the Dock once.
if ! defaults read com.apple.dock persistent-apps | grep -q 'Fantasy%20Rankings.app'; then
  url="file://${app// /%20}/"
  defaults write com.apple.dock persistent-apps -array-add \
    "<dict><key>tile-data</key><dict><key>file-data</key><dict><key>_CFURLString</key><string>$url</string><key>_CFURLStringType</key><integer>15</integer></dict></dict></dict>"
  killall Dock
  echo "Added to the Dock"
fi
