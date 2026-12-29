"""Persistent storage for user-imported server profiles."""

from __future__ import annotations

import json
from pathlib import Path

from core.constants import DEFAULT_PROFILE_URIS, get_profiles_path
from core.models import ServerProfile
from core.parser import parse_uri


class ProfileStore:
    """Loads and saves ServerProfile lists to a JSON file."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or get_profiles_path()

    def load_profiles(self) -> list[ServerProfile]:
        """Load profiles from disk; start with an empty list on first run."""
        if not self.path.exists():
            defaults = self._build_default_profiles()
            self.save_profiles(defaults)
            return defaults

        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                return [ServerProfile.from_dict(item) for item in raw]
        except Exception:
            pass

        defaults = self._build_default_profiles()
        self.save_profiles(defaults)
        return defaults

    def save_profiles(self, profiles: list[ServerProfile]) -> None:
        """Persist all profiles to disk atomically."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = [p.to_dict() for p in profiles]
        tmp_path = self.path.with_suffix(".tmp")
        tmp_path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        tmp_path.replace(self.path)

    @staticmethod
    def _build_default_profiles() -> list[ServerProfile]:
        profiles: list[ServerProfile] = []
        for uri in DEFAULT_PROFILE_URIS:
            profiles.append(parse_uri(uri))
        return profiles
