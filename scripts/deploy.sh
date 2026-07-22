#!/usr/bin/env bash
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$DIR"

BOT_ID="${1:-}"
if [ -z "$BOT_ID" ]; then
    echo "Usage: $0 <bot-id>"
    echo "Example: $0 frizer-abc123"
    exit 1
fi

echo "=== Deploy: $BOT_ID ==="

if [ -d .git ]; then
    echo "Pulling latest code..."
    git pull
fi

echo "Installing dependencies..."
.venv/bin/pip install -e . --quiet

echo "Running migrations..."
.venv/bin/alembic upgrade head 2>/dev/null || echo "No migrations yet"

if systemctl --user is-active "child-bot@$BOT_ID" &>/dev/null; then
    echo "Restarting service..."
    systemctl --user restart "child-bot@$BOT_ID"
else
    echo "Service not running. Start with:"
    echo "  systemctl --user enable --now child-bot@$BOT_ID"
fi

echo "=== Deploy complete ==="
