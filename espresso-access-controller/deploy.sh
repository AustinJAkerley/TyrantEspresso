#!/usr/bin/env bash
set -euo pipefail

# Espresso Access Controller - Raspberry Pi deployment script
# This script prepares the system, creates service accounts, and installs the controller.

INSTALL_DIR="${1:-/opt/espresso-access-controller}"
CONFIG_DIR="/etc/espresso-controller"
USER="espressoctl"
GROUP="espressoctl"

echo "=== Espresso Access Controller Deployment ==="
echo "Installation directory: $INSTALL_DIR"
echo "Configuration directory: $CONFIG_DIR"

# Check if running as root
if [[ $EUID -ne 0 ]]; then
   echo "ERROR: This script must be run as root (use sudo)"
   exit 1
fi

echo ""
echo "Step 1: System package updates"
apt-get update
apt-get install -y python3 python3-venv pcscd pcsc-tools libpcsclite-dev opensc

echo ""
echo "Step 2: Enable PC/SC daemon"
systemctl enable pcscd
systemctl start pcscd
systemctl status pcscd --no-pager || true

echo ""
echo "Step 3: Create service account and directories"
if ! id "$USER" &>/dev/null; then
    useradd --system --create-home --shell /usr/sbin/nologin "$USER"
    echo "Created service account: $USER"
else
    echo "Service account already exists: $USER"
fi

mkdir -p "$INSTALL_DIR" "$CONFIG_DIR" /var/log/espresso-controller
chown -R "$USER:$GROUP" "$INSTALL_DIR" /var/log/espresso-controller
chmod 755 "$INSTALL_DIR" "$CONFIG_DIR"
chmod 750 /var/log/espresso-controller

echo ""
echo "Step 4: Add GPIO and USB reader groups"
if grep -q "^gpio:" /etc/group; then
    usermod -aG gpio "$USER"
    echo "Added $USER to gpio group"
fi

if grep -q "^plugdev:" /etc/group; then
    usermod -aG plugdev "$USER"
    echo "Added $USER to plugdev group"
fi

echo ""
echo "Step 5: Copy project files"
if [[ -d ".venv" ]]; then
    cp -r . "$INSTALL_DIR"
else
    echo "ERROR: Project directory not initialized (.venv not found). Run this script from the project root."
    exit 1
fi

cd "$INSTALL_DIR"
chown -R "$USER:$GROUP" "$INSTALL_DIR"

echo ""
echo "Step 6: Create virtual environment and install dependencies"
if [[ ! -d "$INSTALL_DIR/.venv" ]]; then
    python3 -m venv "$INSTALL_DIR/.venv"
fi
"$INSTALL_DIR/.venv/bin/pip" install -U pip
"$INSTALL_DIR/.venv/bin/pip" install -e ".[raspberry]"

echo ""
echo "Step 7: Install and enable systemd service"
cp systemd/espresso-controller.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable espresso-controller.service

echo ""
echo "Step 8: Configuration setup"
if [[ ! -f "$CONFIG_DIR/config.toml" ]]; then
    cp config.example.toml "$CONFIG_DIR/config.toml"
    echo "⚠️  Template configuration installed at $CONFIG_DIR/config.toml"
    echo "    IMPORTANT: Review and customize this file before starting the service."
else
    echo "Configuration file already exists at $CONFIG_DIR/config.toml"
fi
chown root:root "$CONFIG_DIR/config.toml"
chmod 640 "$CONFIG_DIR/config.toml"

echo ""
echo "=== Deployment Complete ==="
echo ""
echo "Next steps:"
echo "1. Edit $CONFIG_DIR/config.toml with your relay GPIO pins and smartcard settings."
echo "2. Start the service: sudo systemctl start espresso-controller"
echo "3. Check logs: sudo journalctl -u espresso-controller -f"
echo "4. View status: sudo systemctl status espresso-controller"
echo ""
echo "For development with fake hardware:"
echo "  cd $INSTALL_DIR"
echo "  .venv/bin/python -m espresso_controller.main --config config.example.toml --fake-hardware"
echo ""
