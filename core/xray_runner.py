"""Subprocess lifecycle manager for Xray-core with real-time log streaming."""

from __future__ import annotations

import os
import platform
import socket
import subprocess
import threading
import time
from pathlib import Path
from typing import Callable

from core.constants import HTTP_HOST, HTTP_PORT, SOCKS_HOST, SOCKS_PORT

LogCallback = Callable[[str], None]
ExitCallback = Callable[[int], None]


class XrayRunner:
    """Manages starting, stopping, and reading live logs from Xray-core."""

    def __init__(
        self,
        on_log: LogCallback | None = None,
        on_unexpected_exit: ExitCallback | None = None,
    ) -> None:
        self._process: subprocess.Popen[str] | None = None
        self._lock = threading.RLock()
        self._stopping = False
        self._on_log = on_log
        self._on_unexpected_exit = on_unexpected_exit

    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._process is not None and self._process.poll() is None

    def start(self, xray_binary: Path, config_path: Path) -> None:
        """Start Xray-core process with the given config.json."""
        with self._lock:
            if self.is_running:
                self.stop()

            if not xray_binary.is_file():
                raise FileNotFoundError(f"Xray ikili dosyası bulunamadı: {xray_binary}")
            if not config_path.is_file():
                raise FileNotFoundError(f"Config dosyası bulunamadı: {config_path}")

            self._stopping = False
            cmd = [str(xray_binary), "run", "-c", str(config_path)]

            creationflags = 0
            startupinfo = None
            if platform.system().lower() == "windows":
                creationflags = subprocess.CREATE_NO_WINDOW
                startupinfo = subprocess.STARTUPINFO()
                startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW

            env = os.environ.copy()
            # Ensure Xray can locate geoip.dat / geosite.dat in bin/
            env["XRAY_LOCATION_ASSET"] = str(xray_binary.parent)

            self._emit_log(f"[SİSTEM] Xray-core başlatılıyor: {xray_binary.name} run -c {config_path.name}")
            self._process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                env=env,
                creationflags=creationflags,
                startupinfo=startupinfo,
            )

            reader_thread = threading.Thread(
                target=self._read_output,
                args=(self._process,),
                daemon=True,
                name="xray-log-reader",
            )
            reader_thread.start()

        # Wait briefly to verify Xray binds local ports without crashing
        if not self._wait_for_ports(timeout=4.0):
            if not self.is_running:
                raise RuntimeError("Xray-core başlatılamadı ve kapandı. Log konsolunu kontrol edin.")
            self._emit_log("[UYARI] Yerel proxy portları henüz yanıt vermedi, Xray çalışmaya devam ediyor.")

    def stop(self) -> None:
        """Gracefully terminate the running Xray-core process."""
        with self._lock:
            self._stopping = True
            proc = self._process
            self._process = None

        if proc is None:
            return

        if proc.poll() is None:
            self._emit_log("[SİSTEM] Xray-core durduruluyor...")
            try:
                proc.terminate()
                proc.wait(timeout=3.0)
            except subprocess.TimeoutExpired:
                try:
                    proc.kill()
                    proc.wait(timeout=2.0)
                except Exception:
                    pass
            except Exception:
                pass
            self._emit_log("[SİSTEM] Xray-core durduruldu.")

    def _read_output(self, proc: subprocess.Popen[str]) -> None:
        assert proc.stdout is not None
        try:
            for line in proc.stdout:
                cleaned = line.rstrip("\r\n")
                if cleaned:
                    self._emit_log(cleaned)
        except Exception:
            pass
        finally:
            code = proc.wait()
            with self._lock:
                was_stopping = self._stopping
                if self._process is proc:
                    self._process = None
            if not was_stopping:
                self._emit_log(f"[HATA] Xray-core beklenmedik şekilde sonlandı (kod: {code}).")
                if self._on_unexpected_exit:
                    self._on_unexpected_exit(code)

    def _wait_for_ports(self, timeout: float = 4.0) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if not self.is_running:
                return False
            if self._port_open(SOCKS_HOST, SOCKS_PORT) and self._port_open(HTTP_HOST, HTTP_PORT):
                # Short grace check to ensure our Xray process didn't immediately exit on port conflict
                time.sleep(0.18)
                return self.is_running
            time.sleep(0.12)
        return False

    @staticmethod
    def _port_open(host: str, port: int) -> bool:
        try:
            with socket.create_connection((host, port), timeout=0.25):
                return True
        except OSError:
            return False

    def _emit_log(self, message: str) -> None:
        if self._on_log:
            self._on_log(message)
