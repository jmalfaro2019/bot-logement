"""Locservice public search page adapter (rooms/colocation around Velizy).

robots.txt allows this page. Results are server-rendered (about 47 cards on the
page). Only monthly-priced cards ("550 EUR/mois") are kept.
"""

from __future__ import annotations

import logging
import re

import httpx
from bs4 import BeautifulSoup

from bot_logement.models import HousingType, Listing

logger = logging.getLogger(__name__)

URL = "https://www.locservice.fr/yvelines-78/location-chambre-velizy-villacoublay.html"
USER_AGENT = "bot-logement/0.1 (personal housing monitor)"
_PRICE_RE = re.compile(r"(\d[\d\s\u00a0\u202f]*(?:[.,]\d+)?)\s*€\s*/\s*mois")
_CITY_RE = re.compile(r"^(.*?)\s*\(\d{5}\)\s*$")


def _clean(text: str) -> str:
    return " ".join(text.replace("\xa0", " ").replace("\u202f", " ").split())


def _parse_price(text: str) -> float | None:
    match = _PRICE_RE.search(_clean(text))
    if not match:
        return None
    raw = re.sub(r"\s+", "", match.group(1)).replace(",", ".")
    try:
        return float(raw)
    except ValueError:
        return None


def parse_ads(html: str) -> list[Listing]:
    soup = BeautifulSoup(html, "html.parser")
    listings: list[Listing] = []
    for card in soup.select("li.accommodation-ad"):
        link = card.select_one("h3.accommodation-ad-title a[href]")
        if link is None:
            continue
        url = str(link["href"]).strip()
        external_id = url.rstrip("/").rsplit("/", 1)[-1]
        if not external_id:
            continue
        title = _clean(link.get_text())
        characteristics = [
            _clean(el.get_text()) for el in card.select(".accommodation-ad-characteristic")
        ]
        city = None
        price = None
        for text in characteristics:
            city_match = _CITY_RE.match(text)
            if city_match:
                city = city_match.group(1)
            price_match = _parse_price(text)
            if price_match is not None:
                price = price_match
        listings.append(
            Listing(
                source="locservice",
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


class LocserviceSource:
    name = "locservice"

    def __init__(
        self,
        *,
        timeout: float = 20.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._timeout = timeout
        self._transport = transport

    def fetch(self) -> list[Listing]:
        with httpx.Client(
            headers={"User-Agent": USER_AGENT, "Accept-Language": "fr-FR,fr;q=0.9"},
            timeout=self._timeout,
            follow_redirects=True,
            transport=self._transport,
        ) as client:
            response = client.get(URL)
            response.raise_for_status()
            listings = parse_ads(response.text)
            logger.info("Locservice: %d listing(s)", len(listings))
            return listings
