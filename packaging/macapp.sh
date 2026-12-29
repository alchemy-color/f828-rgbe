#!/bin/bash
# dist/F828 RGBE (PyInstaller) + window.swift -> F828 RGBE.app -> F828-RGBE-Mac.zip (Apple silicon, signed ad hoc)
set -euo pipefail
app="F828 RGBE.app"; c="$app/Contents"; rm -rf "$app"; mkdir -p "$c/MacOS" "$c/Resources"; mv "dist/F828 RGBE" "$c/Resources/server"
swiftc -O -swift-version 5 -target arm64-apple-macos14.0 -o "$c/MacOS/F828 RGBE" packaging/window.swift
i=$(mktemp -d)/i.iconset; mkdir "$i"
for s in 16 32 128 256; do sips -z $s $s packaging/icon.png --out "$i/icon_${s}x$s.png" >/dev/null; done
for s in 16 128; do cp "$i/icon_$((s*2))x$((s*2)).png" "$i/icon_${s}x$s@2x.png"; done
iconutil -c icns "$i" -o "$c/Resources/icon.icns"
cat > "$c/Info.plist" <<X
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleName</key><string>F828 RGBE</string><key>CFBundleExecutable</key><string>F828 RGBE</string>
<key>CFBundleIdentifier</key><string>io.github.alchemy-color.f828-rgbe</string><key>CFBundleIconFile</key><string>icon</string>
<key>CFBundlePackageType</key><string>APPL</string><key>CFBundleShortVersionString</key><string>${VERSION:-1.2}</string><key>CFBundleVersion</key><string>${GITHUB_RUN_NUMBER:-1}</string>
<key>LSMinimumSystemVersion</key><string>14.0</string><key>NSHighResolutionCapable</key><true/>
<key>NSAppTransportSecurity</key><dict><key>NSAllowsLocalNetworking</key><true/></dict>
$(for k in NSDownloadsFolder NSDocumentsFolder NSDesktopFolder NSRemovableVolumes NSNetworkVolumes NSFileProviderDomain; do echo "<key>${k}UsageDescription</key><string>To read your F828 raws and save the DNGs.</string>"; done)
</dict></plist>
X
plutil -lint "$c/Info.plist"; codesign -s - --force "$app"; codesign --verify --strict "$app"
ditto -c -k --keepParent "$app" F828-RGBE-Mac.zip
