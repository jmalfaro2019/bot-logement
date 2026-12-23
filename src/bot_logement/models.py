"""Domain models shared by sources, the monitor and notifiers."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class HousingType(StrEnum):
    STUDIO = "studio"  # priority 1: studio in a residence
    COLOCATION = "colocation"  # priority 2: shared flat
    OTHER = "other"


@dataclass(frozen=True, slots=True)
class Listing:
    """A single housing offer as returned by a source."""

    source: str
    external_id: str
    title: str
    url: str
    price: float | None = None  # monthly rent in EUR; None if the source hides it
    city: str | None = None
    housing_type: HousingType = HousingType.OTHER
    available: bool = True
    units: int = 1  # number of free spots/units this offer represents
    raw: dict = field(default_factory=dict, compare=False, repr=False)

    @property
    def key(self) -> str:
        """Stable identifier across runs; used for de-duplication."""
        return f"{self.source}:{self.external_id}"
