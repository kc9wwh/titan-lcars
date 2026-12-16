#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export MOZ_HEADLESS=1
exec python3 scripts/capture.py
