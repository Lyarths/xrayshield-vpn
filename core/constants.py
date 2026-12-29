"""Application-wide constants, defaults, and directory paths."""

from __future__ import annotations

import os
import platform
import sys
from pathlib import Path

APP_NAME = "XrayShield VPN"
APP_ID = "xray-vpn-client"
APP_VERSION = "1.0.0"

# Local Xray inbound proxy ports
SOCKS_HOST = "127.0.0.1"
SOCKS_PORT = 10808
HTTP_HOST = "127.0.0.1"
HTTP_PORT = 10809

# Local Xray Stats API endpoint (for live speed & traffic meter)
STATS_API_HOST = "127.0.0.1"
STATS_API_PORT = 10085

# Connectivity probe endpoints for Auto-Repair & Smart Optimizer diagnostics
DISCORD_PROBE_URL = "https://discord.com/api/v10/gateway"
OPTIMIZER_PROBE_TARGETS: list[tuple[str, str]] = [
    ("discord.com", "https://discord.com/api/v10/gateway"),
    ("netflix.com", "https://www.netflix.com"),
    ("roblox.com", "https://www.roblox.com"),
]

# No preconfigured servers; users import their own VLESS, VMess, or Trojan links.
DEFAULT_PROFILE_URIS: list[str] = []

# Quick SNI / Bug Host presets for corporate DPI bypass
SNI_PRESETS: list[str] = [
    "www.eba.gov.tr",
    "www.microsoft.com",
    "microsoft.com",
    "api.whatsapp.net",
    "www.apple.com",
    "cdn.cloudflare.net",
    "www.google.com",
    "teams.microsoft.com",
    "zoom.us",
]

# Quick port presets (common TLS/HTTP proxy ports)
PORT_PRESETS: list[int] = [443, 80, 2087, 2053, 2083, 2096]

# DNS over HTTPS servers embedded into Xray config
DOH_SERVERS: list[str] = [
    "https://1.1.1.1/dns-query",
    "https://8.8.8.8/dns-query",
]

# Proxy bypass list for local addresses
PROXY_BYPASS_WINDOWS = "localhost;127.*;10.*;172.16.*;192.168.*;<local>"
PROXY_BYPASS_LINUX = [
    "localhost",
    "127.0.0.0/8",
    "::1",
    "10.0.0.0/8",
    "172.16.0.0/12",
    "192.168.0.0/16",
]

# Clock drift threshold in seconds (TLS/Reality fails if clock skew > 60s)
CLOCK_DRIFT_WARN_SECONDS = 60

# External IP check endpoint
IP_CHECK_URL = "https://api.ipify.org?format=json"

# GitHub Releases API for XTLS/Xray-core
XRAY_RELEASES_API = "https://api.github.com/repos/XTLS/Xray-core/releases/latest"


def get_app_data_dir() -> Path:
    """Return a writable per-user configuration/data directory."""
    system = platform.system().lower()
    if system == "windows":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        data_dir = base / APP_ID
    elif system == "darwin":
        data_dir = Path.home() / "Library" / "Application Support" / APP_ID
    else:
        xdg = os.environ.get("XDG_CONFIG_HOME")
        base = Path(xdg) if xdg else Path.home() / ".config"
        data_dir = base / APP_ID

    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir


def get_base_dir() -> Path:
    """Return directory containing executable (PyInstaller) or project root."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_bin_dir() -> Path:
    """Return writable directory where Xray-core binary is stored."""
    # Prefer local bin/ next to app if writable, otherwise user data dir
    local_bin = get_base_dir() / "bin"
    try:
        local_bin.mkdir(parents=True, exist_ok=True)
        probe = local_bin / ".write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return local_bin
    except OSError:
        user_bin = get_app_data_dir() / "bin"
        user_bin.mkdir(parents=True, exist_ok=True)
        return user_bin


def get_xray_binary_name() -> str:
    """Return platform-specific Xray binary filename."""
    return "xray.exe" if platform.system().lower() == "windows" else "xray"


def get_xray_binary_path() -> Path:
    """Return full path to the Xray-core executable."""
    return get_bin_dir() / get_xray_binary_name()


def get_runtime_config_path() -> Path:
    """Return path for the generated Xray config.json."""
    return get_app_data_dir() / "config.json"


def get_profiles_path() -> Path:
    """Return path for persisted server profiles JSON."""
    return get_app_data_dir() / "profiles.json"


def get_proxy_backup_path() -> Path:
    """Return path for storing pre-connection OS proxy state backup."""
    return get_app_data_dir() / "proxy_backup.json"


def get_env_script_path() -> Path:
    """Return path for Linux terminal proxy environment snippet."""
    return get_app_data_dir() / "proxy.env"
