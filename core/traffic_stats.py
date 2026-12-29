"""Live traffic speed and byte counter via Xray-core built-in Stats API (zero extra deps)."""

from __future__ import annotations

import json
import platform
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from core.constants import STATS_API_HOST, STATS_API_PORT


@dataclass
class TrafficSnapshot:
    down_bps: float = 0.0
    up_bps: float = 0.0
    total_down: int = 0
    total_up: int = 0


def format_speed(bps: float) -> str:
    """Format bytes/sec into a crisp human-readable speed string."""
    if bps < 1024:
        return f"{int(bps)} B/s"
    kbps = bps / 1024.0
    if kbps < 1024:
        return f"{kbps:.1f} KB/s"
    mbps = kbps / 1024.0
    return f"{mbps:.2f} MB/s"


def format_bytes(num_bytes: int) -> str:
    """Format total transferred bytes into KB / MB / GB."""
    if num_bytes < 1024:
        return f"{num_bytes} B"
    kb = num_bytes / 1024.0
    if kb < 1024:
        return f"{kb:.1f} KB"
    mb = kb / 1024.0
    if mb < 1024:
        return f"{mb:.1f} MB"
    gb = mb / 1024.0
    return f"{gb:.2f} GB"


class TrafficStatsClient:
    """Polls Xray StatsService via `xray api statsquery` and computes live rates."""

    def __init__(
        self,
        xray_binary: Path,
        server: str = f"{STATS_API_HOST}:{STATS_API_PORT}",
    ) -> None:
        self._xray_binary = xray_binary
        self._server = server
        self._last_down = 0
        self._last_up = 0
        self._last_ts = 0.0

    def reset(self) -> None:
        self._last_down = 0
        self._last_up = 0
        self._last_ts = 0.0

    def poll(self) -> TrafficSnapshot | None:
        """Query Xray Stats API and return live download/upload rates."""
        if not self._xray_binary.is_file():
            return None

        creationflags = subprocess.CREATE_NO_WINDOW if platform.system().lower() == "windows" else 0
        try:
            proc = subprocess.run(
                [
                    str(self._xray_binary),
                    "api",
                    "statsquery",
                    f"--server={self._server}",
                    "-pattern=outbound>>>proxy>>>traffic>>>",
                ],
                capture_output=True,
                text=True,
                timeout=2.0,
                creationflags=creationflags,
                check=False,
            )
            if proc.returncode != 0 or not proc.stdout.strip():
                return None

            data = json.loads(proc.stdout)
            total_down = 0
            total_up = 0
            for item in data.get("stat", []):
                name = str(item.get("name", ""))
                val = int(item.get("value", 0) or 0)
                if name.endswith(">>>downlink"):
                    total_down = val
                elif name.endswith(">>>uplink"):
                    total_up = val

            now = time.monotonic()
            if self._last_ts > 0.0 and now > self._last_ts:
                dt = now - self._last_ts
                down_bps = max(0.0, (total_down - self._last_down) / dt)
                up_bps = max(0.0, (total_up - self._last_up) / dt)
            else:
                down_bps = 0.0
                up_bps = 0.0

            self._last_down = total_down
            self._last_up = total_up
            self._last_ts = now

            return TrafficSnapshot(
                down_bps=down_bps,
                up_bps=up_bps,
                total_down=total_down,
                total_up=total_up,
            )
        except Exception:
            return None
