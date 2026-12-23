"""Source interface: one implementation per monitored platform."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from bot_logement.models import Listing


@runtime_checkable
class Source(Protocol):
    """A place to monitor (residence platform, CROUS search, listings site...).

    fetch() returns the current offers or raises; the monitor isolates failures
    so one broken source never blocks the others.
    """

    name: str

    def fetch(self) -> list[Listing]: ...
