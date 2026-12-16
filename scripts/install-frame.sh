#!/usr/bin/env bash
# Install the Titan LCARS frame into your Firefox profile (see README).
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
if [ -f "$DIR/install-frame.py" ]; then
  exec python3 "$DIR/install-frame.py" "$@"
else
  exec python3 "$DIR/scripts/install-frame.py" "$@"
fi
