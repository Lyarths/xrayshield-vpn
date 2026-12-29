#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

echo "=== XrayShield VPN — Debian 12 / Pardus Kurulumu ==="
if [ "$(id -u)" -eq 0 ]; then
    apt update && apt install -y python3 python3-pyqt6 python3-tk
else
    sudo apt update && sudo apt install -y python3 python3-pyqt6 python3-tk
fi

chmod +x packaging/*.sh packaging/*.desktop

echo ""
echo "[OK] Kurulum tamamlandi! Artik 'XrayShield-VPN.desktop' dosyasina cift tiklayip acabilirsin."
read -r -p "Kapatmak icin Enter'a bas..."
