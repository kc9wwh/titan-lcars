#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ $# != 0 ]]; then echo 'This launcher accepts no profile paths.' >&2; exit 2; fi
if ! command -v python3 >/dev/null; then
    echo 'Titan development needs Python 3 (no packages required).' >&2
    exit 1
fi
exec python3 scripts/dev.py
