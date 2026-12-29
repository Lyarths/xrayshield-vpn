"""Cross-platform OS system proxy manager with crash-safe backup & restore.

Supports:
- Windows: HKCU Internet Settings Registry + WinINet live refresh (ctypes)
- Linux / Pardus ETAP: GNOME/Cinnamon (gsettings), XFCE (xfconf-query + gsettings),
  and terminal environment variables + proxy.env helper script.
"""

from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import threading
from pathlib import Path
from typing import Any, Callable

from core.constants import (
    HTTP_HOST,
    HTTP_PORT,
    PROXY_BYPASS_LINUX,
    PROXY_BYPASS_WINDOWS,
    SOCKS_HOST,
    SOCKS_PORT,
    get_env_script_path,
    get_proxy_backup_path,
)

LogCallback = Callable[[str], None]


class SystemProxyManager:
    """Safely enables and restores OS-level proxy settings."""

    def __init__(self, on_log: LogCallback | None = None) -> None:
        self._system = platform.system().lower()
        self._on_log = on_log
        self._lock = threading.RLock()
        self._active = False
        self._backup_path = get_proxy_backup_path()
        self._env_script_path = get_env_script_path()
        self._saved_env: dict[str, str | None] = {}

    @property
    def is_active(self) -> bool:
        return self._active

    def enable(
        self,
        http_host: str = HTTP_HOST,
        http_port: int = HTTP_PORT,
        socks_host: str = SOCKS_HOST,
        socks_port: int = SOCKS_PORT,
    ) -> None:
        """Enable system proxy for the current OS and save previous state."""
        with self._lock:
            if self._system == "windows":
                self._enable_windows(http_host, http_port)
            elif self._system == "linux":
                self._enable_linux(http_host, http_port, socks_host, socks_port)
            else:
                self._log(f"[UYARI] '{self._system}' için otomatik sistem proxy uygulanmadı.")

            self._set_process_env(http_host, http_port, socks_host, socks_port)
            self._active = True

    def disable(self) -> None:
        """Restore OS system proxy settings back to their pre-VPN state (idempotent)."""
        with self._lock:
            # Always attempt cleanup if active OR if a stale backup file exists from a crash
            if not self._active and not self._backup_path.exists():
                return

            try:
                if self._system == "windows":
                    self._disable_windows()
                elif self._system == "linux":
                    self._disable_linux()
            except Exception as exc:
                self._log(f"[UYARI] Sistem proxy geri yüklenirken hata: {exc}")
            finally:
                self._restore_process_env()
                self._active = False

    def emergency_clear(
        self,
        http_host: str = HTTP_HOST,
        http_port: int = HTTP_PORT,
    ) -> bool:
        """PANIC: restore backup, then also clear any leftover setting still pointing at OUR local proxy
        (covers a lost/missing backup). Settings that point elsewhere are never touched."""
        self.disable()
        cleared = False
        try:
            if self._system == "windows":
                import winreg  # type: ignore[import-not-found]

                subkey = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
                with winreg.OpenKey(
                    winreg.HKEY_CURRENT_USER, subkey, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE
                ) as key:
                    try:
                        enabled = int(winreg.QueryValueEx(key, "ProxyEnable")[0])
                        server = str(winreg.QueryValueEx(key, "ProxyServer")[0])
                    except FileNotFoundError:
                        enabled, server = 0, ""
                    if enabled == 1 and server.strip() == f"{http_host}:{http_port}":
                        winreg.SetValueEx(key, "ProxyEnable", 0, winreg.REG_DWORD, 0)
                        cleared = True
                if cleared:
                    self._refresh_windows_inet()
            elif self._system == "linux":
                if shutil.which("gsettings"):
                    mode = self._run_cmd(["gsettings", "get", "org.gnome.system.proxy", "mode"])
                    host = self._run_cmd(["gsettings", "get", "org.gnome.system.proxy.http", "host"])
                    if "manual" in mode and host.strip("'\" ") == http_host:
                        self._run_cmd(["gsettings", "set", "org.gnome.system.proxy", "mode", "'none'"])
                        cleared = True
                if shutil.which("xfconf-query"):
                    xf_mode = self._run_cmd(
                        ["xfconf-query", "-c", "xfce4-session", "-p", "/general/ProxyMode"]
                    )
                    if xf_mode.strip().lower() == "manual":
                        self._run_cmd([
                            "xfconf-query", "-c", "xfce4-session", "-p", "/general/ProxyMode",
                            "-n", "-t", "string", "-s", "none",
                        ])
                        cleared = True
        except Exception as exc:
            self._log(f"[UYARI] Acil proxy temizliği sırasında hata: {exc}")
        if cleared:
            self._log("[PROXY] Artakalan proxy ayarı (yerel Xray'e işaret eden) temizlendi.")
        return cleared

    def recover_stale_proxy(self) -> bool:
        """If previous run crashed while proxy was active, restore it immediately."""
        with self._lock:
            if self._backup_path.exists():
                self._log("[SİSTEM] Önceki oturumdan kalan proxy yedeği bulundu, geri yükleniyor...")
                self.disable()
                return True
            return False

    # ------------------------------------------------------------------
    # Windows Implementation (Registry + WinINet refresh)
    # ------------------------------------------------------------------
    def _enable_windows(self, http_host: str, http_port: int) -> None:
        import winreg  # type: ignore[import-not-found]

        subkey = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
        backup: dict[str, Any] = {"os": "windows"}

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, subkey, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as key:
            if not self._backup_path.exists():
                for name in ("ProxyEnable", "ProxyServer", "ProxyOverride"):
                    try:
                        val, reg_type = winreg.QueryValueEx(key, name)
                        backup[name] = {"exists": True, "value": val, "type": reg_type}
                    except FileNotFoundError:
                        backup[name] = {"exists": False}
                self._write_backup(backup)

            winreg.SetValueEx(key, "ProxyEnable", 0, winreg.REG_DWORD, 1)
            winreg.SetValueEx(key, "ProxyServer", 0, winreg.REG_SZ, f"{http_host}:{http_port}")
            winreg.SetValueEx(key, "ProxyOverride", 0, winreg.REG_SZ, PROXY_BYPASS_WINDOWS)

        self._refresh_windows_inet()
        self._log(f"[PROXY] Windows sistem proxy etkinleştirildi ({http_host}:{http_port}).")

    def _disable_windows(self) -> None:
        import winreg  # type: ignore[import-not-found]

        subkey = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
        backup = self._read_backup()

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, subkey, 0, winreg.KEY_SET_VALUE) as key:
            if backup and backup.get("os") == "windows":
                for name in ("ProxyEnable", "ProxyServer", "ProxyOverride"):
                    entry = backup.get(name, {})
                    if entry.get("exists"):
                        winreg.SetValueEx(key, name, 0, entry["type"], entry["value"])
                    else:
                        try:
                            winreg.DeleteValue(key, name)
                        except FileNotFoundError:
                            pass
            else:
                winreg.SetValueEx(key, "ProxyEnable", 0, winreg.REG_DWORD, 0)

        self._refresh_windows_inet()
        self._remove_backup()
        self._log("[PROXY] Windows sistem proxy ayarları eski haline döndürüldü.")

    @staticmethod
    def _refresh_windows_inet() -> None:
        """Notify Windows / browsers that Internet Settings changed immediately."""
        import ctypes

        internet_set_option = ctypes.windll.Wininet.InternetSetOptionW
        INTERNET_OPTION_SETTINGS_CHANGED = 39
        INTERNET_OPTION_REFRESH = 37
        internet_set_option(0, INTERNET_OPTION_SETTINGS_CHANGED, 0, 0)
        internet_set_option(0, INTERNET_OPTION_REFRESH, 0, 0)

    # ------------------------------------------------------------------
    # Linux / Pardus ETAP Implementation (GNOME, XFCE, env)
    # ------------------------------------------------------------------
    def _enable_linux(
        self,
        http_host: str,
        http_port: int,
        socks_host: str,
        socks_port: int,
    ) -> None:
        backup: dict[str, Any] = {"os": "linux", "gsettings": {}, "xfconf": {}}

        # 1) GNOME / Cinnamon / GTK-based apps (including Chromium/Firefox on Pardus XFCE!)
        if shutil.which("gsettings"):
            if not self._backup_path.exists():
                backup["gsettings"] = {
                    "mode": self._run_cmd(["gsettings", "get", "org.gnome.system.proxy", "mode"]),
                    "http_host": self._run_cmd(["gsettings", "get", "org.gnome.system.proxy.http", "host"]),
                    "http_port": self._run_cmd(["gsettings", "get", "org.gnome.system.proxy.http", "port"]),
                    "https_host": self._run_cmd(["gsettings", "get", "org.gnome.system.proxy.https", "host"]),
                    "https_port": self._run_cmd(["gsettings", "get", "org.gnome.system.proxy.https", "port"]),
                    "socks_host": self._run_cmd(["gsettings", "get", "org.gnome.system.proxy.socks", "host"]),
                    "socks_port": self._run_cmd(["gsettings", "get", "org.gnome.system.proxy.socks", "port"]),
                }

            self._run_cmd(["gsettings", "set", "org.gnome.system.proxy", "mode", "'manual'"])
            self._run_cmd(["gsettings", "set", "org.gnome.system.proxy.http", "host", f"'{http_host}'"])
            self._run_cmd(["gsettings", "set", "org.gnome.system.proxy.http", "port", str(http_port)])
            self._run_cmd(["gsettings", "set", "org.gnome.system.proxy.https", "host", f"'{http_host}'"])
            self._run_cmd(["gsettings", "set", "org.gnome.system.proxy.https", "port", str(http_port)])
            self._run_cmd(["gsettings", "set", "org.gnome.system.proxy.socks", "host", f"'{socks_host}'"])
            self._run_cmd(["gsettings", "set", "org.gnome.system.proxy.socks", "port", str(socks_port)])
            ignore_str = "[" + ", ".join(f"'{item}'" for item in PROXY_BYPASS_LINUX) + "]"
            self._run_cmd(["gsettings", "set", "org.gnome.system.proxy", "ignore-hosts", ignore_str])
            self._log("[PROXY] Linux gsettings (GNOME/Pardus) proxy ayarları uygulandı.")

        # 2) XFCE / Pardus ETAP xfconf-query support
        if shutil.which("xfconf-query"):
            if not self._backup_path.exists():
                backup["xfconf"] = {
                    "mode": self._run_cmd(["xfconf-query", "-c", "xfce4-session", "-p", "/general/ProxyMode"]),
                }
            # Set custom XFCE proxy channel properties safely (create if absent)
            self._run_cmd([
                "xfconf-query", "-c", "xfce4-session", "-p", "/general/ProxyMode",
                "-n", "-t", "string", "-s", "manual",
            ])
            self._run_cmd([
                "xfconf-query", "-c", "xfce4-session", "-p", "/general/ProxyHttp",
                "-n", "-t", "string", "-s", f"http://{http_host}:{http_port}",
            ])
            self._run_cmd([
                "xfconf-query", "-c", "xfce4-session", "-p", "/general/ProxySocks",
                "-n", "-t", "string", "-s", f"socks5://{socks_host}:{socks_port}",
            ])
            self._log("[PROXY] XFCE (xfconf-query) proxy özellikleri güncellendi.")

        if not self._backup_path.exists():
            self._write_backup(backup)

        # 3) Write helper shell env script for Linux terminal users
        env_content = (
            f'export http_proxy="http://{http_host}:{http_port}"\n'
            f'export https_proxy="http://{http_host}:{http_port}"\n'
            f'export all_proxy="socks5h://{socks_host}:{socks_port}"\n'
            f'export HTTP_PROXY="http://{http_host}:{http_port}"\n'
            f'export HTTPS_PROXY="http://{http_host}:{http_port}"\n'
            f'export ALL_PROXY="socks5h://{socks_host}:{socks_port}"\n'
            f'export no_proxy="localhost,127.0.0.1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16"\n'
        )
        self._env_script_path.write_text(env_content, encoding="utf-8")
        self._log(f"[PROXY] Terminal ortam dosyası oluşturuldu: source {self._env_script_path}")

    def _disable_linux(self) -> None:
        backup = self._read_backup()

        if shutil.which("gsettings"):
            gs = (backup or {}).get("gsettings", {})
            prev_mode = gs.get("mode") or "'none'"
            self._run_cmd(["gsettings", "set", "org.gnome.system.proxy", "mode", prev_mode])
            if gs.get("http_host"):
                self._run_cmd(["gsettings", "set", "org.gnome.system.proxy.http", "host", gs["http_host"]])
            if gs.get("http_port"):
                self._run_cmd(["gsettings", "set", "org.gnome.system.proxy.http", "port", gs["http_port"]])
            if gs.get("https_host"):
                self._run_cmd(["gsettings", "set", "org.gnome.system.proxy.https", "host", gs["https_host"]])
            if gs.get("https_port"):
                self._run_cmd(["gsettings", "set", "org.gnome.system.proxy.https", "port", gs["https_port"]])
            if gs.get("socks_host"):
                self._run_cmd(["gsettings", "set", "org.gnome.system.proxy.socks", "host", gs["socks_host"]])
            if gs.get("socks_port"):
                self._run_cmd(["gsettings", "set", "org.gnome.system.proxy.socks", "port", gs["socks_port"]])

        if shutil.which("xfconf-query"):
            prev_xfce_mode = (backup or {}).get("xfconf", {}).get("mode") or "none"
            self._run_cmd([
                "xfconf-query", "-c", "xfce4-session", "-p", "/general/ProxyMode",
                "-n", "-t", "string", "-s", prev_xfce_mode,
            ])

        if self._env_script_path.exists():
            self._env_script_path.write_text(
                "unset http_proxy https_proxy all_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY\n",
                encoding="utf-8",
            )

        self._remove_backup()
        self._log("[PROXY] Linux sistem proxy ayarları eski haline döndürüldü.")

    # ------------------------------------------------------------------
    # Process Environment Variables & Backup Helpers
    # ------------------------------------------------------------------
    def _set_process_env(self, http_host: str, http_port: int, socks_host: str, socks_port: int) -> None:
        keys = ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY")
        if not self._saved_env:
            self._saved_env = {k: os.environ.get(k) for k in keys}
        os.environ["http_proxy"] = f"http://{http_host}:{http_port}"
        os.environ["https_proxy"] = f"http://{http_host}:{http_port}"
        os.environ["all_proxy"] = f"socks5h://{socks_host}:{socks_port}"
        os.environ["HTTP_PROXY"] = f"http://{http_host}:{http_port}"
        os.environ["HTTPS_PROXY"] = f"http://{http_host}:{http_port}"
        os.environ["ALL_PROXY"] = f"socks5h://{socks_host}:{socks_port}"

    def _restore_process_env(self) -> None:
        for key, prev in self._saved_env.items():
            if prev is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = prev
        self._saved_env.clear()

    def _write_backup(self, data: dict[str, Any]) -> None:
        self._backup_path.parent.mkdir(parents=True, exist_ok=True)
        self._backup_path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def _read_backup(self) -> dict[str, Any] | None:
        if not self._backup_path.exists():
            return None
        try:
            return json.loads(self._backup_path.read_text(encoding="utf-8"))
        except Exception:
            return None

    def _remove_backup(self) -> None:
        try:
            self._backup_path.unlink(missing_ok=True)
        except OSError:
            pass

    @staticmethod
    def _run_cmd(cmd: list[str]) -> str:
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=4,
                check=False,
            )
            return proc.stdout.strip()
        except Exception:
            return ""

    def _log(self, msg: str) -> None:
        if self._on_log:
            self._on_log(msg)
