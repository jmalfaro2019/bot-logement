"""Mon Logement Etudiant public city pages (HTML with embedded Next.js data).

robots.txt allows HTML pages and disallows /api/*, so this reads the public
city page only. Verified live 2026-12-15: the page embeds residence objects
with per-typology availability (`typologies.<t>.nbAvailable`, priceMin and
availabilityUpdatedAt) in the React Server Components payload.

Note: availability is declared by managers and can be stale; the alert source
name ("mle") makes clear where it comes from.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Sequence

import httpx

from bot_logement.models import HousingType, Listing

logger = logging.getLogger(__name__)

BASE_URL = "https://monlogementetudiant.beta.gouv.fr"
USER_AGENT = "bot-logement/0.1 (personal housing monitor)"
DEFAULT_CITY_SLUGS = ("velizy-villacoublay",)
_CHUNK_RE = re.compile(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)')
_OBJ_RE = re.compile(r'\{\s*"id"\s*:\s*\d+\s*,\s*"name"\s*:')


def extract_flight_text(html: str) -> str:
    parts: list[str] = []
    for chunk in _CHUNK_RE.findall(html):
        try:
            parts.append(json.loads(chunk))
        except json.JSONDecodeError:
            continue
    return "".join(parts)


def parse_residences(html: str, city_slug: str) -> list[Listing]:
    text = extract_flight_text(html)
    decoder = json.JSONDecoder()
    seen_ids: set[object] = set()
    listings: list[Listing] = []
    for match in _OBJ_RE.finditer(text):
        try:
            residence, _ = decoder.raw_decode(text, match.start())
        except json.JSONDecodeError:
            continue
        if not isinstance(residence, dict):
            continue
        if residence.get("slug") is None or "typologies" not in residence:
            continue
        if residence.get("citySlug") != city_slug:
            continue
        res_id = residence.get("id")
        if res_id in seen_ids:
            continue
        seen_ids.add(res_id)
        name = residence.get("name") or "Résidence"
        url = f"{BASE_URL}/trouver-un-logement-etudiant/ville/{city_slug}/{residence['slug']}"
        typologies = residence.get("typologies")
        if not isinstance(typologies, dict):
            continue
        for typ_key, typ in typologies.items():
            if not isinstance(typ, dict):
                continue
            available_count = typ.get("nbAvailable")
            if not isinstance(available_count, (int, float)) or available_count <= 0:
                continue
            price = typ.get("priceMin")
            if price is None:
                price = residence.get("priceMin")
            listings.append(
                Listing(
                    source="mle",
                    external_id=f"{res_id}-{typ_key}",
                    title=f"{name} - {str(typ_key).upper().replace('_', ' ')}",
                    url=url,
                    price=float(price) if price is not None else None,
                    city=residence.get("city"),
                    housing_type=HousingType.STUDIO,
                    available=True,
                    units=int(available_count),
                    raw={
                        "owner": residence.get("ownerName"),
                        "availability_updated_at": typ.get("availabilityUpdatedAt"),
                        "updated_at": residence.get("updatedAt"),
                    },
                )
            )
    return listings


class MleSource:
    name = "mle"

    def __init__(
        self,
        *,
        city_slugs: Sequence[str] = DEFAULT_CITY_SLUGS,
        timeout: float = 20.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._city_slugs = tuple(city_slugs)
        self._timeout = timeout
        self._transport = transport

    def fetch(self) -> list[Listing]:
        listings: list[Listing] = []
        with httpx.Client(
            headers={"User-Agent": USER_AGENT, "Accept-Language": "fr-FR,fr;q=0.9"},
            timeout=self._timeout,
            follow_redirects=True,
            transport=self._transport,
        ) as client:
            for slug in self._city_slugs:
                url = f"{BASE_URL}/trouver-un-logement-etudiant/ville/{slug}"
                response = client.get(url)
                response.raise_for_status()
                listings.extend(parse_residences(response.text, slug))
            logger.info("MLE: %d available listing(s)", len(listings))
            return listings
