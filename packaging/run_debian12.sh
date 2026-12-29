#!/usr/bin/env bash
# Akilli Debian 12 / Pardus ETAP baslaticisi:
# 1) PyQt6 varsa ana Fluent Dark arayuzu acar.
# 2) PyQt6/Qt acilamazsa otomatik olarak sifir bagimlilikli Lite surume (lite.py) gecer.

set -u
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

# Debian 12 / Pardus Wayland/X11 uyumluluk korumasi
export QT_AUTO_SCREEN_SCALE_FACTOR=1

if python3 -c "import PyQt6" >/dev/null 2>&1; then
    echo "[XrayShield] PyQt6 algilandi, ana arayuz baslatiliyor..."
    if python3 main.py "$@"; then
        exit 0
    fi
    echo "[XrayShield] Ana arayuz baslatilamadi, Lite surume geciliyor..."
else
    echo "[XrayShield] PyQt6 kurulu degil. Kurmak icin: sudo apt install -y python3-pyqt6"
    echo "[XrayShield] Sifir bagimlilikli Lite surum (lite.py) baslatiliyor..."
fi

exec python3 lite.py "$@"
