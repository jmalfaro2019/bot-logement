"""Cohebergement public city page adapter (rooms at private hosts around Velizy).

robots.txt allows these pages. The page is paginated (?page=N); all pages are
walked up to `max_pages`. Cards without a monthly price ("- /mois") are skipped
because the budget cannot be checked.
"""

from __future__ import annotations

import logging
import re

import httpx
from bs4 import BeautifulSoup
from bs4.element import Tag

from bot_logement.models import HousingType, Listing

logger = logging.getLogger(__name__)

BASE_URL = "https://www.cohebergement.com"
URL = f"{BASE_URL}/location/l/1236-velizy-villacoublay"
USER_AGENT = "bot-logement/0.1 (personal housing monitor)"
MAX_PAGES = 10


def _clean(text: str) -> str:
    return " ".join(text.replace("\xa0", " ").replace("\u202f", " ").split())


def _monthly_price(card: Tag) -> float | None:
    for price_card in card.select(".price-card"):
        period = price_card.select_one(".price-period")
        amount = price_card.select_one(".price-amount")
        if period is None or amount is None:
            continue
        if "/mois" not in _clean(period.get_text()).lower():
            continue
        match = re.search(r"\d[\d\s]*(?:[.,]\d+)?", _clean(amount.get_text()))
        if not match:
            return None
        raw = re.sub(r"\s+", "", match.group(0)).replace(",", ".")
        try:
            return float(raw)
        except ValueError:
            return None
    return None


def parse_ads(html: str) -> list[Listing]:
    soup = BeautifulSoup(html, "html.parser")
    listings: list[Listing] = []
    for card in soup.select(".listing-card"):
        link = card.select_one("h2.listing-title a[href]")
        if link is None:
            continue
        href = str(link["href"]).strip()
        external_id = href.rstrip("/").rsplit("/", 1)[-1]
        if not external_id:
            continue
        price = _monthly_price(card)
        if price is None:
            continue
        title = _clean(link.get_text())
        location = card.select_one(".location")
        city = None
        if location is not None:
            city = _clean(location.get_text()).split(",")[0].strip() or None
        url = href if href.startswith("http") else f"{BASE_URL}{href}"
        listings.append(
            Listing(
                source="cohebergement",
                external_id=external_id,
                title=title,
                url=url,
                price=price,
                city=city,
                housing_type=HousingType.COLOCATION,
                available=True,
                units=1,
            )
        )
    return listings


class CohebergementSource:
    name = "cohebergement"

    def __init__(
        self,
        *,
        max_pages: int = MAX_PAGES,
        timeout: float = 20.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._max_pages = max_pages
        self._timeout = timeout
        self._transport = transport

    def fetch(self) -> list[Listing]:
        listings: list[Listing] = []
        seen_ids: set[str] = set()
        with httpx.Client(
            headers={"User-Agent": USER_AGENT, "Accept-Language": "fr-FR,fr;q=0.9"},
            timeout=self._timeout,
            follow_redirects=True,
            transport=self._transport,
        ) as client:
            for page in range(1, self._max_pages + 1):
                params = {"page": page} if page > 1 else None
                response = client.get(URL, params=params)
                response.raise_for_status()
                page_listings = parse_ads(response.text)
                for listing in page_listings:
                    if listing.external_id not in seen_ids:
                        seen_ids.add(listing.external_id)
                        listings.append(listing)
                if not page_listings:
                    break
            logger.info("Cohebergement: %d listing(s)", len(listings))
            return listings
