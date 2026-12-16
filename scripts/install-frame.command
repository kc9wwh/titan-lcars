#!/usr/bin/env bash
# Double-click in Finder to install the Titan LCARS frame (Terminal opens).
set -uo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
if "$DIR/install-frame.sh" "$@"; then
    echo
    echo "Done. Restart Firefox to see the frame."
else
    status=$?
    echo
    echo "Install failed (exit ${status}). Fix the issue above and run this again."
    echo "Press Return to close."
    read -r _ || true
    exit "$status"
fi
echo "Press Return to close."
read -r _ || true
