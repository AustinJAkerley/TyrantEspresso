#!/usr/bin/env bash
set -euo pipefail

# Complete Espresso Access Controller + Step-CA deployment for Raspberry Pi
# This installs and configures both the access controller and the CA on a single system

INSTALL_DIR="${1:-/opt/espresso-access-controller}"
STEP_CA_DIR="${2:-/etc/step-ca}"
ESPRESSO_CONFIG="${3:-/etc/espresso-controller}"
USER="espressoctl"
CA_USER="stepca"
GROUP="espressoctl"

echo "========================================"
echo "Espresso + Step-CA Deployment"
echo "========================================"
echo "Installation: $INSTALL_DIR"
echo "Step-CA: $STEP_CA_DIR"
echo "Config: $ESPRESSO_CONFIG"
echo ""

# Check if running as root
if [[ $EUID -ne 0 ]]; then
   echo "ERROR: This script must be run as root (use sudo)"
   exit 1
fi

# ============================================================================
# PHASE 1: System Setup
# ============================================================================
echo "[1/5] System package updates..."
apt-get update
apt-get install -y \
  python3 python3-venv \
  pcscd pcsc-tools libpcsclite-dev opensc \
  curl openssl

# Install Step CLI and Step-CA
echo "[1/5] Installing Step CLI and Step-CA..."
STEP_VERSION="0.25.2"
ARCH=$(uname -m)
case $ARCH in
  aarch64) STEP_ARCH="arm64" ;;
  armv7l) STEP_ARCH="armv7" ;;
  x86_64) STEP_ARCH="amd64" ;;
  *) echo "Unsupported architecture: $ARCH"; exit 1 ;;
esac

curl -fsSL "https://github.com/smallstep/cli/releases/download/v${STEP_VERSION}/step_linux_${STEP_VERSION}_${STEP_ARCH}.tar.gz" \
  | tar -xzC /tmp
curl -fsSL "https://github.com/smallstep/certificates/releases/download/v${STEP_VERSION}/step-ca_linux_${STEP_VERSION}_${STEP_ARCH}.tar.gz" \
  | tar -xzC /tmp

install -m 755 /tmp/step_linux_${STEP_VERSION}/bin/step /usr/local/bin/
install -m 755 /tmp/step-ca_linux_${STEP_VERSION}/bin/step-ca /usr/local/bin/
rm -rf /tmp/step_* /tmp/step-ca_*

echo "Step CLI installed: $(step version)"
echo "Step-CA installed: $(step-ca version)"

# ============================================================================
# PHASE 2: Users and Directories
# ============================================================================
echo "[2/5] Creating service accounts and directories..."

# Espresso controller account
if ! id "$USER" &>/dev/null; then
    useradd --system --create-home --shell /usr/sbin/nologin "$USER"
    echo "Created user: $USER"
fi

# Step-CA account
if ! id "$CA_USER" &>/dev/null; then
    useradd --system --create-home --shell /usr/sbin/nologin "$CA_USER"
    echo "Created user: $CA_USER"
fi

mkdir -p "$INSTALL_DIR" "$STEP_CA_DIR"/{certs,secrets,db} "$ESPRESSO_CONFIG" /var/log/espresso-controller /var/log/step-ca

# Directory permissions
chown -R "$USER:$GROUP" "$INSTALL_DIR" /var/log/espresso-controller "$ESPRESSO_CONFIG"
chown -R "$CA_USER:$CA_USER" "$STEP_CA_DIR" /var/log/step-ca
chmod 700 "$STEP_CA_DIR/secrets"
chmod 750 /var/log/step-ca

# GPIO and smartcard groups
if grep -q "^gpio:" /etc/group; then
    usermod -aG gpio "$USER"
fi
if grep -q "^plugdev:" /etc/group; then
    usermod -aG plugdev "$USER"
fi

# ============================================================================
# PHASE 3: Project Installation
# ============================================================================
echo "[3/5] Installing Espresso Access Controller..."

if [[ ! -d "$INSTALL_DIR/.venv" ]]; then
    python3 -m venv "$INSTALL_DIR/.venv"
fi

"$INSTALL_DIR/.venv/bin/pip" install -U pip
"$INSTALL_DIR/.venv/bin/pip" install -e "$INSTALL_DIR[raspberry]"

# ============================================================================
# PHASE 4: Step-CA Configuration
# ============================================================================
echo "[4/5] Configuring Step-CA..."

# Initialize Step-CA PKI
cd "$STEP_CA_DIR"
STEPPATH="$STEP_CA_DIR" step ca init \
  --name "Espresso Access CA" \
  --dns 127.0.0.1,localhost \
  --address 127.0.0.1:9000 \
  --provisioner espresso-admin \
  --provisioner-password-file /dev/stdin \
  --with-db \
  --force <<< "espresso-controller"

# Copy configuration
cp "$INSTALL_DIR/step-ca-config.json" "$STEP_CA_DIR/config.json"
chown "$CA_USER:$CA_USER" "$STEP_CA_DIR"/{config.json,db,secrets,certs}
chmod 600 "$STEP_CA_DIR/config.json"
chmod 700 "$STEP_CA_DIR/secrets"

# Copy root CA to espresso-controller config
cp "$STEP_CA_DIR/certs/root_ca.crt" "$ESPRESSO_CONFIG/trusted-ca.pem"
chown root "$ESPRESSO_CONFIG/trusted-ca.pem"
chmod 644 "$ESPRESSO_CONFIG/trusted-ca.pem"

echo "Step-CA initialized at $STEP_CA_DIR"
echo "Root CA exported to $ESPRESSO_CONFIG/trusted-ca.pem"

# ============================================================================
# PHASE 5: Service Installation
# ============================================================================
echo "[5/5] Installing systemd services..."

# Copy service files
cp "$INSTALL_DIR/systemd/espresso-controller.service" /etc/systemd/system/
cp "$INSTALL_DIR/systemd/step-ca.service" /etc/systemd/system/

# Create espresso-controller config if missing
if [[ ! -f "$ESPRESSO_CONFIG/config.toml" ]]; then
    cp "$INSTALL_DIR/config.example.toml" "$ESPRESSO_CONFIG/config.toml"
    sed -i "s|^ca_bundle = .*|ca_bundle = \"$ESPRESSO_CONFIG/trusted-ca.pem\"|" "$ESPRESSO_CONFIG/config.toml"
    echo "Created espresso-controller config at $ESPRESSO_CONFIG/config.toml"
fi

systemctl daemon-reload
systemctl enable step-ca espresso-controller

echo ""
echo "========================================"
echo "Installation Complete!"
echo "========================================"
echo ""
echo "Installed components:"
echo "  • Espresso Access Controller → $INSTALL_DIR"
echo "  • Step-CA → $STEP_CA_DIR"
echo "  • Configuration → $ESPRESSO_CONFIG"
echo ""
echo "Start services:"
echo "  sudo systemctl start step-ca"
echo "  sudo systemctl start espresso-controller"
echo ""
echo "Check status:"
echo "  sudo systemctl status step-ca"
echo "  sudo systemctl status espresso-controller"
echo ""
echo "View logs:"
echo "  sudo journalctl -u step-ca -f"
echo "  sudo journalctl -u espresso-controller -f"
echo ""
echo "Create smartcard certificates:"
echo "  $INSTALL_DIR/scripts/create-smartcard-cert.sh <username>"
echo ""
echo "Access the controller UI:"
echo "  http://127.0.0.1:8080"
echo ""
