"""Persistent per-listing state, used for de-duplication and restock detection."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class SeenState:
    """Last known state of one listing.

    `alerted` means the current availability period was already notified.
    When a listing becomes unavailable (or disappears from its source) the
    monitor resets `alerted=False`, so its next availability alerts again.
    """

    available: bool = True
    units: int = 1
    alerted: bool = False


class SeenStore:
    """Listing states persisted as JSON. path=None keeps state in memory only."""

    def __init__(self, path: Path | None) -> None:
        self.path = path
        self._states: dict[str, SeenState] = self._load()

    def _load(self) -> dict[str, SeenState]:
        if self.path is None or not self.path.exists():
            return {}
        data = json.loads(self.path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {}
        listings = data.get("listings")
        if isinstance(listings, dict):
            states: dict[str, SeenState] = {}
            for key, value in listings.items():
                if not isinstance(value, dict):
                    continue
                states[key] = SeenState(
                    available=bool(value.get("available", True)),
                    units=max(1, int(value.get("units", 1) or 1)),
                    alerted=bool(value.get("alerted", False)),
                )
            return states
        # Legacy format: {"seen": [key, ...]} meant "alerted, available".
        return {
            key: SeenState(available=True, units=1, alerted=True)
            for key in data.get("seen", [])
            if isinstance(key, str)
        }

    def get(self, key: str) -> SeenState | None:
        return self._states.get(key)

    def set(self, key: str, state: SeenState) -> None:
        self._states[key] = state

    def keys_for_source(self, source: str) -> list[str]:
        prefix = f"{source}:"
        return [key for key in self._states if key.startswith(prefix)]

    def __len__(self) -> int:
        return len(self._states)

    def save(self) -> None:
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "listings": {
                key: {
                    "available": state.available,
                    "units": state.units,
                    "alerted": state.alerted,
                }
                for key, state in sorted(self._states.items())
            }
        }
        self.path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
