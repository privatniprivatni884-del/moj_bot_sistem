#!/usr/bin/env bash
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if ! command -v python3 &> /dev/null; then
    echo "ERROR: python3 is required"
    exit 1
fi

exec python3 "$DIR/scripts/create_bot.py" "$@"
