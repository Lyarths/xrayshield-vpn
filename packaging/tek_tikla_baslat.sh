#!/usr/bin/env bash
set -u

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

echo "=== XrayShield VPN — Tek Tikla Kurulum & Baslat ==="

# 1) Tum betik ve kisayol izinlerini otomatik duzelt
chmod +x packaging/*.sh packaging/*.desktop 2>/dev/null || true

# 2) PyQt6 kurulu degilse otomatik kur (kuruluysa 0.1 sn'de atlar)
if ! python3 -c "import PyQt6" >/dev/null 2>&1; then
    echo "[KURULUM] PyQt6 bulunamadi, Debian/Pardus paketleri kuruluyor..."
    if [ "$(id -u)" -eq 0 ]; then
        apt update && apt install -y python3 python3-pyqt6 python3-tk
    else
        sudo apt update && sudo apt install -y python3 python3-pyqt6 python3-tk
    fi
else
    echo "[OK] Gerekli paketler zaten kurulu."
fi

# 3) Uygulamayi baslat (ana Fluent Dark arayuz, sorun olursa otomatik Lite)
echo "[BASLAT] XrayShield VPN aciliyor..."
nohup ./packaging/run_debian12.sh >/dev/null 2>&1 &
sleep 1
