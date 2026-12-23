"""Core polling loop: fetch, de-duplicate, filter by budget, alert, persist."""

from __future__ import annotations

import logging
from collections.abc import Sequence

from bot_logement.models import Listing
from bot_logement.notifier import Notifier
from bot_logement.sources.base import Source
from bot_logement.store import SeenState, SeenStore

logger = logging.getLogger(__name__)


def _format_price(price: float | None) -> str:
    if price is None:
        return "precio desconocido"
    text = f"{price:.2f}".rstrip("0").rstrip(".")
    return f"{text} EUR/mes"


def format_alert(listing: Listing, *, restock: bool = False) -> str:
    header = "Plaza libre de nuevo" if restock else "Nuevo alojamiento"
    details = [_format_price(listing.price)]
    if listing.units > 1:
        details.append(f"{listing.units} disponibles")
    if listing.city:
        details.append(listing.city)
    return "\n".join(
        [
            f"{header} - {listing.source}",
            listing.title,
            " - ".join(details),
            listing.url,
        ]
    )


class Monitor:
    def __init__(
        self,
        sources: Sequence[Source],
        notifier: Notifier,
        store: SeenStore,
        *,
        budget_max_eur: float = 620.0,
    ) -> None:
        self._sources = list(sources)
        self._notifier = notifier
        self._store = store
        self._budget_max_eur = budget_max_eur

    def run_once(self) -> list[Listing]:
        """Poll every source once, alert on new/reopened eligible listings, save state."""
        alerted: list[Listing] = []
        for source in self._sources:
            try:
                listings = source.fetch()
            except Exception:
                # A failed fetch must not change stored state for this source.
                logger.exception("Source %s failed; skipping it this run", source.name)
                continue

            present_keys: set[str] = set()
            for listing in listings:
                present_keys.add(listing.key)
                if self._handle_listing(listing):
                    alerted.append(listing)

            # Listings missing from a successful fetch are treated as gone, so
            # if they show up again later they alert as a restock.
            for key in self._store.keys_for_source(source.name):
                if key in present_keys:
                    continue
                prev = self._store.get(key)
                if prev is not None and prev.available:
                    self._store.set(
                        key, SeenState(available=False, units=prev.units, alerted=False)
                    )
            self._store.save()
        return alerted

    def _handle_listing(self, listing: Listing) -> bool:
        """Update state for one listing; return True if an alert was sent."""
        prev = self._store.get(listing.key)

        if not listing.available:
            self._store.set(
                listing.key,
                SeenState(available=False, units=listing.units, alerted=False),
            )
            return False

        if not self._within_budget(listing):
            # Remember it exists but keep it unalerted, so a later price drop
            # under the budget still triggers an alert.
            self._store.set(
                listing.key,
                SeenState(available=True, units=listing.units, alerted=False),
            )
            return False

        is_restock = prev is not None and (
            not prev.available or (prev.alerted and listing.units > prev.units)
        )
        already_alerted = prev is not None and prev.alerted and prev.available and not is_restock
        if already_alerted:
            if prev.units != listing.units:
                self._store.set(
                    listing.key,
                    SeenState(available=True, units=listing.units, alerted=True),
                )
            return False

        try:
            self._notifier.send(format_alert(listing, restock=is_restock))
        except Exception:
            logger.exception("Alert failed for %s; it will be retried next run", listing.key)
            return False

        self._store.set(
            listing.key,
            SeenState(available=True, units=listing.units, alerted=True),
        )
        return True

    def _within_budget(self, listing: Listing) -> bool:
        return listing.price is None or listing.price <= self._budget_max_eur
