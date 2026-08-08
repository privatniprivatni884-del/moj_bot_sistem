#!/usr/bin/env bash
# Setup script for production deployment
# Run as root on the target machine
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
INSTALL_DIR="/opt/moj_bot_sistem"
BOT_USER="bot"
PYTHON_BIN="${PYTHON_BIN:-python3.12}"

echo "=== Moj Bot Sistem - System Setup ==="

# 1. Create bot user if missing
if ! id "$BOT_USER" &>/dev/null; then
    echo "Creating system user: $BOT_USER"
    useradd --system --no-create-home --shell /usr/sbin/nologin "$BOT_USER"
fi

# 2. Copy code to install directory
echo "Copying to $INSTALL_DIR..."
mkdir -p "$INSTALL_DIR"
cp -r "$REPO_DIR/src" "$REPO_DIR/scripts" "$REPO_DIR/create_bot.sh" "$REPO_DIR/pyproject.toml" "$INSTALL_DIR/"
cp "$REPO_DIR/.env.example" "$INSTALL_DIR/.env"

# 3. Setup venv
echo "Setting up Python venv..."
"$PYTHON_BIN" -m venv "$INSTALL_DIR/.venv"
"$INSTALL_DIR/.venv/bin/pip" install -e "$INSTALL_DIR" --quiet

# 4. Install systemd service
echo "Installing systemd service..."
cp "$INSTALL_DIR/scripts/systemd/child-bot@.service" /etc/systemd/system/
systemctl daemon-reload

# 5. Permissions
chown -R "$BOT_USER:$BOT_USER" "$INSTALL_DIR"
chmod 600 "$INSTALL_DIR/.env"

echo
echo "=== Setup complete ==="
echo
echo "Next steps:"
echo "  1. Edit $INSTALL_DIR/.env and set BOT_MASTER_KEY"
echo "  2. Create a bot:  $INSTALL_DIR/create_bot.sh --template frizer --owner-id YOUR_ID --token BOT_TOKEN"
echo "  3. Start service: systemctl enable --now child-bot@<bot-id>"
echo
echo "For Tailscale:"
echo "  tailscale up --auth-key YOUR_KEY"
