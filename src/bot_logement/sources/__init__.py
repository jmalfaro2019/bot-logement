"""Source registry: the platforms polled on every run."""

from __future__ import annotations

from bot_logement.config import Settings
from bot_logement.sources.arpej import ArpejSource
from bot_logement.sources.base import Source
from bot_logement.sources.cohebergement import CohebergementSource
from bot_logement.sources.crous import CrousSource
from bot_logement.sources.mle import MleSource


def build_sources(settings: Settings) -> list[Source]:
    """Return the sources to poll.

    LocserviceSource is implemented (sources/locservice.py, tested) but NOT
    registered: https://www.locservice.fr timed out on 2026-12-23 so its state
    could not be seeded. Register it only after a successful `--seed`, otherwise
    the first fetch that reaches it would alert every current ad at once.
    """
    return [
        CrousSource(tool_id=settings.crous_tool_id, cookie=settings.crous_session_cookie),
        ArpejSource(),
        MleSource(),
        CohebergementSource(),
    ]


__all__ = ["Source", "build_sources"]
