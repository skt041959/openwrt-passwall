#!/bin/bash
set -e

if [ "$(id -u)" -ne 0 ]; then
   echo "This script must be run as root"
   exit 1
fi

echo "Installing dependencies..."
apt-get update
apt-get install -y python3 python3-pip nftables curl unzip tar

# Install python requirements
echo "Installing Python packages..."
# Use system packages to avoid externally-managed-environment errors on Debian 12+
apt-get install -y python3-flask python3-requests python3-psutil python3-flask-httpauth

INSTALL_DIR="/opt/passwall-server"
echo "Installing to $INSTALL_DIR..."
mkdir -p "$INSTALL_DIR"
cp -r . "$INSTALL_DIR"

# Download Sing-box
ARCH=$(dpkg --print-architecture)
SB_VERSION="1.9.0"
echo "Detected architecture: $ARCH"

SB_URL=""
if [ "$ARCH" == "amd64" ]; then
    SB_URL="https://github.com/SagerNet/sing-box/releases/download/v${SB_VERSION}/sing-box-${SB_VERSION}-linux-amd64.tar.gz"
elif [ "$ARCH" == "arm64" ]; then
    SB_URL="https://github.com/SagerNet/sing-box/releases/download/v${SB_VERSION}/sing-box-${SB_VERSION}-linux-arm64.tar.gz"
else
    echo "Warning: Auto-download not supported for $ARCH. Please install sing-box manually to $INSTALL_DIR/bin/"
fi

if [ -n "$SB_URL" ]; then
    echo "Downloading Sing-box from $SB_URL..."
    curl -L -o /tmp/sing-box.tar.gz "$SB_URL"
    tar -xzf /tmp/sing-box.tar.gz -C /tmp/
    mv /tmp/sing-box-*/sing-box "$INSTALL_DIR/bin/"
    chmod +x "$INSTALL_DIR/bin/sing-box"
    rm -rf /tmp/sing-box*
    echo "Sing-box installed."

    # Download GeoIP and Geosite
    echo "Downloading GeoIP and Geosite databases for Sing-box..."
    curl -L -o "$INSTALL_DIR/bin/geoip.db" "https://github.com/SagerNet/sing-geoip/releases/latest/download/geoip.db"
    curl -L -o "$INSTALL_DIR/bin/geosite.db" "https://github.com/SagerNet/sing-geosite/releases/latest/download/geosite.db"
fi

# Download Xray
XRAY_VERSION="1.8.16"
XRAY_URL=""
if [ "$ARCH" == "amd64" ]; then
    XRAY_URL="https://github.com/XTLS/Xray-core/releases/download/v${XRAY_VERSION}/Xray-linux-64.zip"
elif [ "$ARCH" == "arm64" ]; then
    XRAY_URL="https://github.com/XTLS/Xray-core/releases/download/v${XRAY_VERSION}/Xray-linux-arm64-v8a.zip"
fi

if [ -n "$XRAY_URL" ]; then
    echo "Downloading Xray from $XRAY_URL..."
    curl -L -o /tmp/xray.zip "$XRAY_URL"
    unzip -o /tmp/xray.zip -d /tmp/xray
    mv /tmp/xray/xray "$INSTALL_DIR/bin/"
    chmod +x "$INSTALL_DIR/bin/xray"
    rm -rf /tmp/xray*
    echo "Xray installed."

    # Download GeoIP and Geosite
    echo "Downloading GeoIP and Geosite databases for Xray..."
    curl -L -o "$INSTALL_DIR/bin/geoip.dat" "https://github.com/v2fly/geoip/releases/latest/download/geoip.dat"
    curl -L -o "$INSTALL_DIR/bin/geosite.dat" "https://github.com/v2fly/domain-list-community/releases/latest/download/dlc.dat"
fi

# Setup Systemd
echo "Setting up Systemd service..."
cp "$INSTALL_DIR/passwall-server.service" /etc/systemd/system/
systemctl daemon-reload
systemctl enable passwall-server
# Check if service is active and restart
if systemctl is-active --quiet passwall-server; then
    systemctl restart passwall-server
else
    systemctl start passwall-server
fi

echo "Installation complete!"
echo "Access dashboard at http://<your-ip>:5000"
