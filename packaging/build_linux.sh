#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

echo "=== XrayShield VPN - Linux / Pardus (Tek Dosya + AppImage) Derleme ==="

python3 -m pip install --upgrade pip
python3 -m pip install -r requirements.txt

# 1) PyInstaller tek dosya (onefile) ikilisi olustur
pyinstaller --noconfirm --clean --onefile --windowed \
    --name "XrayShield-VPN" \
    --hidden-import "PyQt6.QtCore" \
    --hidden-import "PyQt6.QtGui" \
    --hidden-import "PyQt6.QtWidgets" \
    main.py

echo "[OK] Tek dosya calistirilabilir olusturuldu: dist/XrayShield-VPN"

# 2) AppImage olustur (appimagetool yuklu ise)
if command -v appimagetool >/dev/null 2>&1; then
    APPDIR="$ROOT_DIR/dist/XrayShield-VPN.AppDir"
    rm -rf "$APPDIR"
    mkdir -p "$APPDIR/usr/bin"

    cp "$ROOT_DIR/dist/XrayShield-VPN" "$APPDIR/usr/bin/XrayShield-VPN"
    chmod +x "$APPDIR/usr/bin/XrayShield-VPN"
    cp "$ROOT_DIR/packaging/xray-vpn-client.desktop" "$APPDIR/xray-vpn-client.desktop"

    # Basit SVG ikon olustur
    cat > "$APPDIR/xray-vpn-client.svg" <<'EOF'
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128">
  <rect width="128" height="128" rx="28" fill="#0B1120"/>
  <circle cx="64" cy="64" r="42" fill="none" stroke="#10B981" stroke-width="8"/>
  <path d="M64 36 V64" stroke="#F8FAFC" stroke-width="8" stroke-linecap="round"/>
</svg>
EOF

    cat > "$APPDIR/AppRun" <<'EOF'
#!/usr/bin/env bash
HERE="$(dirname "$(readlink -f "$0")")"
exec "$HERE/usr/bin/XrayShield-VPN" "$@"
EOF
    chmod +x "$APPDIR/AppRun"

    ARCH=x86_64 appimagetool "$APPDIR" "$ROOT_DIR/dist/XrayShield-VPN-x86_64.AppImage"
    echo "[OK] AppImage olusturuldu: dist/XrayShield-VPN-x86_64.AppImage"
else
    echo "[BİLGİ] 'appimagetool' bulunamadı. Yalnızca dist/XrayShield-VPN oluşturuldu."
    echo "AppImage için: wget https://github.com/AppImage/AppImageKit/releases/download/continuous/appimagetool-x86_64.AppImage && chmod +x appimagetool-x86_64.AppImage"
fi
