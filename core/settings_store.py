"""Persistent storage for user UI & DPI preferences (settings.json)."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from core.constants import get_app_data_dir


def get_settings_path() -> Path:
    return get_app_data_dir() / "settings.json"


@dataclass
class AppSettings:
    enable_doh: bool = True
    enable_fragment: bool = False
    enable_sys_proxy: bool = True
    enable_failover: bool = True
    log_level: str = "warning"
    last_profile_id: str = ""


class SettingsStore:
    """Loads and saves AppSettings atomically to JSON."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or get_settings_path()

    def load(self) -> AppSettings:
        if not self.path.exists():
            return AppSettings()
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                valid = {f.name for f in AppSettings.__dataclass_fields__.values()}
                filtered = {k: v for k, v in raw.items() if k in valid}
                return AppSettings(**filtered)
        except Exception:
            pass
        return AppSettings()

    def save(self, settings: AppSettings) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(settings), indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)
