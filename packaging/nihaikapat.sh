#!/usr/bin/env bash
set -u

echo "=== XrayShield VPN — Nihai Kapat & Proxy Sifirla ==="
pkill -9 -f "bin/xray" 2>/dev/null || true
pkill -9 -f "xray-vpn-client/main.py" 2>/dev/null || pkill -9 -f "main.py" 2>/dev/null || true
pkill -9 -f "xray-vpn-client/lite.py" 2>/dev/null || pkill -9 -f "lite.py" 2>/dev/null || true

if command -v gsettings >/dev/null 2>&1; then
    gsettings set org.gnome.system.proxy mode 'none' 2>/dev/null || true
fi
if command -v xfconf-query >/dev/null 2>&1; then
    xfconf-query -c xfce4-session -p /general/ProxyMode -n -t string -s none 2>/dev/null || true
fi

rm -f "${XDG_CONFIG_HOME:-$HOME/.config}/xray-vpn-client/proxy_backup.json"

echo "[OK] Tum surecler kapatildi ve sistem proxy ayarlari sifirlandi."
read -r -p "Kapatmak icin Enter'a bas..."
