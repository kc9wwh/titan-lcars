#!/usr/bin/env bash
# Fetch a pinned Firefox and GeckoDriver for the browser tests (macOS).
#
# Usage:
#   tests/install-browser.sh                       # pinned values
#   tests/install-browser.sh resolve               # print build only
#   FIREFOX_VERSION=162 GECKODRIVER_VERSION=0.37.1 tests/install-browser.sh
#   FIREFOX_VERSION=latest GECKODRIVER_VERSION=0.37.1 tests/install-browser.sh
#
# Defaults come from .github/firefox-pin.txt. FIREFOX_VERSION is a major
# ("162", resolves to its newest patch from the Mozilla archive) or "latest"
# (current stable from Mozilla's release feed). Installs into ~/.cache/titan
# and, on GitHub Actions, exports FIREFOX and GECKODRIVER through $GITHUB_ENV.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PIN="$ROOT/.github/firefox-pin.txt"
pin_value() {
    sed -n "s/^$1=//p" "$PIN" | tail -1
}

if [[ -z "${FIREFOX_VERSION:-}" ]]; then
    FIREFOX_VERSION="$(pin_value FIREFOX_MAJOR)"
fi
if [[ -z "${GECKODRIVER_VERSION:-}" ]]; then
    GECKODRIVER_VERSION="$(pin_value GECKODRIVER_VERSION)"
fi
FIREFOX_VERSION="${FIREFOX_VERSION:?missing FIREFOX_MAJOR in .github/firefox-pin.txt (or set FIREFOX_VERSION)}"
GECKODRIVER_VERSION="${GECKODRIVER_VERSION:?missing GECKODRIVER_VERSION in .github/firefox-pin.txt (or set it)}"
CACHE="${XDG_CACHE_HOME:-$HOME/.cache}/titan"
PRODUCT_JSON=https://product-details.mozilla.org/1.0/firefox_versions.json
ARCH="$(uname -m)"

resolve() {
    if [[ "$FIREFOX_VERSION" == latest ]]; then
        curl -fsSL "$PRODUCT_JSON" |
            python3 -c 'import json, sys; print(json.load(sys.stdin)["LATEST_FIREFOX_VERSION"])'
        return
    fi
    # Archive entries look like 162.0.1/; ESR dirs (162.x.yesr/) do not match.
    curl -fsSL https://archive.mozilla.org/pub/firefox/releases/ |
        grep -oE "${FIREFOX_VERSION}\.[0-9]+(\.[0-9]+)?/" |
        tr -d / | sort -uV | tail -1
}

BUILD="$(resolve)"
if [[ -z "$BUILD" ]]; then
    echo "could not resolve a Firefox build for '$FIREFOX_VERSION'" >&2
    exit 1
fi
if [[ "${1:-}" == resolve ]]; then
    echo "$BUILD"
    exit 0
fi

APP_DIR="$CACHE/firefox-$BUILD"
APP="$APP_DIR/Firefox.app"
if [[ ! -d "$APP" ]]; then
    TMP="$(mktemp -d)"
    trap 'rm -rf "$TMP"; hdiutil detach -quiet /Volumes/Firefox 2>/dev/null || true' EXIT
    curl -fsSL -o "$TMP/firefox.dmg" \
        "https://archive.mozilla.org/pub/firefox/releases/$BUILD/mac/en-US/Firefox%20$BUILD.dmg"
    hdiutil attach -nobrowse -quiet "$TMP/firefox.dmg"
    mkdir -p "$APP_DIR"
    cp -R /Volumes/Firefox/Firefox.app "$APP_DIR/"
    hdiutil detach -quiet /Volumes/Firefox
fi
FIREFOX="$APP/Contents/MacOS/firefox"

case "$ARCH" in
    arm64) GD_PLATFORM=macos-aarch64 ;;
    *)     GD_PLATFORM=macos ;;
esac
GD_DIR="$CACHE/geckodriver-$GECKODRIVER_VERSION"
GD="$GD_DIR/geckodriver"
if [[ ! -x "$GD" ]]; then
    mkdir -p "$GD_DIR"
    curl -fsSL "https://github.com/mozilla/geckodriver/releases/download/v$GECKODRIVER_VERSION/geckodriver-v$GECKODRIVER_VERSION-$GD_PLATFORM.tar.gz" |
        tar -xz -C "$GD_DIR"
fi

if [[ -n "${GITHUB_ENV:-}" ]]; then
    printf 'FIREFOX=%s\nGECKODRIVER=%s\n' "$FIREFOX" "$GD" >> "$GITHUB_ENV"
fi
printf 'Firefox %s: %s\nGeckoDriver %s: %s\n' \
    "$BUILD" "$FIREFOX" "$GECKODRIVER_VERSION" "$GD"
