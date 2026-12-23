"""ARPEJ residence index adapter (public HTML, allowed by robots.txt).

https://www.arpej.fr/fr/nos-residences is server-rendered and says rents and
availability are refreshed every 5 minutes from ARPEJ's booking platform.
One request covers every ARPEJ residence; we keep only the configured cities.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup

from bot_logement.models import HousingType, Listing

logger = logging.getLogger(__name__)

URL = "https://www.arpej.fr/fr/nos-residences"
USER_AGENT = "bot-logement/0.1 (personal housing monitor)"
# Velizy-Villacoublay is the target; Meudon (Berthelot) is ~10 min away.
DEFAULT_CITIES = ("Vélizy-Villacoublay", "Meudon")
_AVAILABLE_RE = re.compile(r"(\d+)\s+disponible", re.IGNORECASE)
_PRICE_RE = re.compile(r"d[eè]s\s+(\d+(?:[.,]\d+)?)\s*€", re.IGNORECASE)


def _clean(text: str) -> str:
    return " ".join(text.replace("\xa0", " ").replace("\u202f", " ").split())


def parse_residences(html: str, cities: Sequence[str] = DEFAULT_CITIES) -> list[Listing]:
    wanted = {city.casefold() for city in cities}
    soup = BeautifulSoup(html, "html.parser")
    listings: list[Listing] = []
    for city_block in soup.select("li.residences-index__city"):
        city_el = city_block.select_one(".residences-index__city-name")
        if city_el is None:
            continue
        city = _clean(city_el.get_text())
        if city.casefold() not in wanted:
            continue
        for item in city_block.select("li.residences-index__item"):
            link = item.find("a", href=True)
            if link is None:
                continue
            url = str(link["href"]).strip()
            slug = urlparse(url).path.rstrip("/").rsplit("/", 1)[-1]
            if not slug:
                continue
            title = _clean(link.get_text())
            meta_text = " ".join(
                _clean(span.get_text()) for span in item.select(".residences-index__meta")
            )
            price_match = _PRICE_RE.search(meta_text)
            price = float(price_match.group(1).replace(",", ".")) if price_match else None
            available_match = _AVAILABLE_RE.search(meta_text)
            available = available_match is not None
            units = int(available_match.group(1)) if available_match else 1
            listings.append(
                Listing(
                    source="arpej",
                    external_id=slug,
                    title=title,
                    url=url,
                    price=price,
                    city=city,
                    housing_type=HousingType.STUDIO,
                    available=available,
                    units=units,
                )
            )
    return listings


class ArpejSource:
    name = "arpej"

    def __init__(
        self,
        *,
        cities: Sequence[str] = DEFAULT_CITIES,
        timeout: float = 20.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._cities = tuple(cities)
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
            listings = parse_residences(response.text, self._cities)
            logger.info("ARPEJ: %d listing(s) in %s", len(listings), ", ".join(self._cities))
            return listings
