"""Automatic downloader for official XTLS/Xray-core binaries from GitHub Releases."""

from __future__ import annotations

import io
import os
import platform
import stat
import urllib.request
import zipfile
import json
from pathlib import Path
from typing import Callable

from core.constants import (
    XRAY_RELEASES_API,
    get_bin_dir,
    get_xray_binary_name,
    get_xray_binary_path,
)

ProgressCallback = Callable[[int, str], None]


def detect_xray_asset_name() -> str:
    """Determine the matching official Xray-core ZIP asset name for the current OS/arch."""
    system = platform.system().lower()
    machine = platform.machine().lower()

    if machine in ("x86_64", "amd64"):
        arch = "64"
    elif machine in ("aarch64", "arm64"):
        arch = "arm64-v8a"
    elif machine in ("i386", "i686", "x86"):
        arch = "32"
    elif machine.startswith("armv7"):
        arch = "arm32-v7a"
    else:
        arch = "64"

    if system == "windows":
        return f"Xray-windows-{arch}.zip"
    if system == "linux":
        return f"Xray-linux-{arch}.zip"
    if system == "darwin":
        return f"Xray-macos-{arch}.zip"
    raise RuntimeError(f"Desteklenmeyen işletim sistemi: {system}/{machine}")


def is_xray_installed() -> bool:
    """Check whether the Xray-core binary exists and is non-empty."""
    path = get_xray_binary_path()
    return path.is_file() and path.stat().st_size > 0


def download_xray_core(progress_cb: ProgressCallback | None = None) -> Path:
    """Download and extract the latest official Xray-core binary for this platform."""
    def emit(pct: int, msg: str) -> None:
        if progress_cb:
            progress_cb(pct, msg)

    asset_name = detect_xray_asset_name()
    emit(5, f"GitHub Releases kontrol ediliyor ({asset_name})...")

    req = urllib.request.Request(
        XRAY_RELEASES_API,
        headers={
            "User-Agent": "XrayShield-VPN-Client/1.0",
            "Accept": "application/vnd.github+json",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        release_data = json.loads(resp.read().decode("utf-8"))

    tag = release_data.get("tag_name", "latest")
    assets = release_data.get("assets", [])
    download_url = None
    for asset in assets:
        if asset.get("name", "").lower() == asset_name.lower():
            download_url = asset.get("browser_download_url")
            break

    if not download_url:
        raise RuntimeError(
            f"XTLS/Xray-core {tag} sürümünde '{asset_name}' paketi bulunamadı."
        )

    emit(15, f"Xray-core {tag} indiriliyor...")
    dl_req = urllib.request.Request(
        download_url,
        headers={"User-Agent": "XrayShield-VPN-Client/1.0"},
    )

    buffer = io.BytesIO()
    with urllib.request.urlopen(dl_req, timeout=120) as resp:
        total_size = int(resp.headers.get("Content-Length") or 0)
        downloaded = 0
        chunk_size = 64 * 1024
        while True:
            chunk = resp.read(chunk_size)
            if not chunk:
                break
            buffer.write(chunk)
            downloaded += len(chunk)
            if total_size > 0:
                pct = 15 + int((downloaded / total_size) * 70)
                mb_done = downloaded / (1024 * 1024)
                mb_total = total_size / (1024 * 1024)
                emit(min(pct, 85), f"İndiriliyor: {mb_done:.1f} / {mb_total:.1f} MB")

    emit(88, "Arşiv açılıyor ve Xray-core kuruluyor...")
    bin_dir = get_bin_dir()
    bin_dir.mkdir(parents=True, exist_ok=True)
    binary_name = get_xray_binary_name()
    target_path = bin_dir / binary_name

    buffer.seek(0)
    with zipfile.ZipFile(buffer, "r") as zf:
        extracted_binary = False
        for member in zf.infolist():
            filename = Path(member.filename).name
            if not filename:
                continue
            # Extract xray binary plus geosite/geoip data files if present
            if filename.lower() in (binary_name.lower(), "geoip.dat", "geosite.dat"):
                out_file = bin_dir / filename
                with zf.open(member, "r") as src, open(out_file, "wb") as dst:
                    dst.write(src.read())
                if filename.lower() == binary_name.lower():
                    extracted_binary = True

    if not extracted_binary or not target_path.exists():
        raise RuntimeError(f"ZIP arşivi içinde '{binary_name}' bulunamadı.")

    # Ensure executable permission on Linux/macOS
    if os.name != "nt":
        current_mode = target_path.stat().st_mode
        target_path.chmod(current_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    emit(100, f"Xray-core {tag} başarıyla kuruldu.")
    return target_path
