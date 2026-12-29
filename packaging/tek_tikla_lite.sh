#!/usr/bin/env bash
set -u

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

chmod +x packaging/*.sh packaging/*.desktop 2>/dev/null || true

# Tkinter varsa pencere acilir; yoksa ayni terminalde CLI modu acilir
exec python3 lite.py "$@"
