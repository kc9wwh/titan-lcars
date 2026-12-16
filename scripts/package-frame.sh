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
cp docs/INSTALL.md "$STAGE/INSTALL.md"
cp scripts/install-frame.command "$STAGE/Install Titan Frame.command"
chmod +x "$STAGE/Install Titan Frame.command"
(cd "$STAGE" && zip -qr "$OLDPWD/dist/titan-lcars-frame.zip" chrome \
    "Install Titan Frame.command" install-frame.sh install-frame.py INSTALL.md)
printf '%s\n' 'Wrote dist/titan-lcars-frame.zip (unsigned frame files plus installer; no user.js).'
