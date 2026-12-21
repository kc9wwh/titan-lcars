#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p dist
for part in theme newtab; do
    web-ext lint -s "$part" --self-hosted --warnings-as-errors
    args=()
    if [[ $part == theme ]]; then args+=(--ignore-files='*.ttf'); fi
    web-ext build -s "$part" -a dist -n "titan-lcars-$part.zip" --overwrite-dest ${args[@]+"${args[@]}"}
    cp "dist/titan-lcars-$part.zip" "dist/titan-lcars-$part.xpi"
done
printf '%s\n' 'Unsigned test packages only. No upload.'
