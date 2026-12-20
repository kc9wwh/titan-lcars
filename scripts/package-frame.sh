#!/usr/bin/env bash
# Build dist/titan-lcars-frame.zip: the chrome/ tree plus the installer.
# No web-ext needed; the frame is not an extension.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p dist
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
cp -R profile/chrome "$STAGE/chrome"
find "$STAGE/chrome" -name '.DS_Store' -delete
cp scripts/install-frame.sh scripts/install-frame.py "$STAGE/"
cp scripts/install-calendar-bridge.sh scripts/install-calendar-bridge.py "$STAGE/"
cp -R macos "$STAGE/"
cp docs/INSTALL.md "$STAGE/INSTALL.md"
cp scripts/install-frame.command "$STAGE/Install Titan Frame.command"
cp scripts/install-calendar-bridge.command "$STAGE/Install Titan Calendar Bridge.command"
chmod +x "$STAGE/Install Titan Frame.command" "$STAGE/Install Titan Calendar Bridge.command"
(cd "$STAGE" && zip -qr "$OLDPWD/dist/titan-lcars-frame.zip" chrome macos \
    "Install Titan Frame.command" "Install Titan Calendar Bridge.command" \
    install-frame.sh install-frame.py install-calendar-bridge.sh \
    install-calendar-bridge.py INSTALL.md)
printf '%s\n' 'Wrote dist/titan-lcars-frame.zip (unsigned frame files plus installer; no user.js).'
