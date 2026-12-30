"""CROUS "Trouver un logement" adapter (public search API, optional session cookie).

Verified live on 2026-12-14/15 and re-checked 2026-12-30:
- POST {BASE_URL}/api/fr/search/{tool_id} with a bounding box; campaign 2026-27
  is tool_id 48 (resolved from the homepage unless CROUS_TOOL_ID is set).
- `price.max` is in cents; `bookingData.amount` is the deposit, NOT the rent.
- The rent lives on the accommodation detail page (e.g. "Loyer : Individuel :
  de 372,86 a 569,05 EUR"), so it is fetched for available items only.
- When `CROUS_SESSION_COOKIE` is set, the cookie is sent on every request and
  `GET /api/health` must report `isUserLoggedIn: true`; otherwise the source
  fails closed (state untouched) instead of silently using the public view.
"""

from __future__ import annotations

import logging
import re
from dataclasses import replace

import httpx
from bs4 import BeautifulSoup

from bot_logement.models import HousingType, Listing

logger = logging.getLogger(__name__)

BASE_URL = "https://trouverunlogement.lescrous.fr"
USER_AGENT = "bot-logement/0.1 (personal housing monitor)"
# Rectangle around Velizy-Villacoublay / Versailles / south-west Ile-de-France.
DEFAULT_LOCATION = (
    {"lon": 1.95, "lat": 48.90},
    {"lon": 2.45, "lat": 48.65},
)
PAGE_SIZE = 50
MAX_PAGES = 10
MAX_RENT_LOOKUPS = 15
_CITY_RE = re.compile(r"\b\d{5}\s+(.+?)\s*$")


class CrousSessionExpiredError(RuntimeError):
    """Raised when CROUS_SESSION_COOKIE is configured but no longer logged in."""


def _headers(cookie: str | None) -> dict[str, str]:
    headers = {"User-Agent": USER_AGENT, "Accept-Language": "fr-FR,fr;q=0.9"}
    if cookie:
        headers["Cookie"] = cookie
    return headers


def _is_logged_in(client: httpx.Client) -> bool:
    response = client.get(f"{BASE_URL}/api/health")
    response.raise_for_status()
    payload = response.json()
    return isinstance(payload, dict) and payload.get("isUserLoggedIn") is True


def check_crous_session(
    cookie: str,
    *,
    timeout: float = 20.0,
    transport: httpx.BaseTransport | None = None,
) -> bool:
    """Return True when the configured CROUS session cookie is still logged in."""
    with httpx.Client(
        headers=_headers(cookie),
        timeout=timeout,
        follow_redirects=True,
        transport=transport,
    ) as client:
        return _is_logged_in(client)


def detect_tool_id(html: str) -> int | None:
    """Current campaign id from links like /tools/48/search (highest wins)."""
    ids = [int(value) for value in re.findall(r"tools/(\d+)/(?:search|cart)", html)]
    return max(ids) if ids else None


def parse_city(address: str) -> str | None:
    match = _CITY_RE.search(" ".join(address.split()))
    return match.group(1).strip() if match else None


def parse_rent(html: str) -> float | None:
    """Lowest monthly rent (EUR) shown on an accommodation detail page."""
    soup = BeautifulSoup(html, "html.parser")
    for strong in soup.find_all("strong"):
        label = strong.get_text(" ", strip=True).lower()
        if "loyer" not in label or "avance" in label:
            continue
        container = strong.find_parent("li")
        if container is None:
            continue
        text = container.get_text(" ", strip=True)
        # Rent is displayed as a range, e.g. "Individuel : de 372,86 a 569,05 EUR".
        text = re.sub(r"(?<=\d)[\s\u00a0\u202f](?=\d)", "", text)
        prices: list[float] = []
        for raw in re.findall(r"\d+(?:[.,]\d+)?", text):
            try:
                prices.append(float(raw.replace(",", ".")))
            except ValueError:
                continue
        if prices:
            return min(prices)
    return None


def parse_search_item(item: dict, tool_id: int) -> Listing | None:
    if not isinstance(item, dict) or item.get("id") is None:
        return None
    residence = item.get("residence") if isinstance(item.get("residence"), dict) else {}
    residence_label = residence.get("label") or "Résidence CROUS"
    label = item.get("label") or "Logement"
    address = str(residence.get("address") or "")
    modes = " ".join(
        str(mode.get("type", ""))
        for mode in item.get("occupationModes") or []
        if isinstance(mode, dict)
    )
    is_colocation = "colocation" in label.lower() or "house_sharing" in modes
    return Listing(
        source="crous",
        external_id=str(item["id"]),
        title=f"{residence_label} - {label}",
        url=f"{BASE_URL}/tools/{tool_id}/accommodations/{item['id']}",
        price=None,
        city=parse_city(address),
        housing_type=HousingType.COLOCATION if is_colocation else HousingType.STUDIO,
        available=bool(item.get("available", False)),
        units=1,
        raw=item,
    )


class CrousSource:
    name = "crous"

    def __init__(
        self,
        *,
        tool_id: int | None = None,
        location: tuple[dict[str, float], ...] = DEFAULT_LOCATION,
        cookie: str | None = None,
        timeout: float = 20.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._tool_id = tool_id
        self._location = list(location)
        self._cookie = cookie
        self._timeout = timeout
        self._transport = transport

    def fetch(self) -> list[Listing]:
        with httpx.Client(
            headers=_headers(self._cookie),
            timeout=self._timeout,
            follow_redirects=True,
            transport=self._transport,
        ) as client:
            if self._cookie and not _is_logged_in(client):
                raise CrousSessionExpiredError(
                    "CROUS_SESSION_COOKIE is set but the session is not logged in; "
                    "renew the GitHub secret"
                )
            tool_id = self._resolve_tool_id(client)
            items = self._search(client, tool_id)
            listings: list[Listing] = []
            rent_lookups = 0
            for item in items:
                listing = parse_search_item(item, tool_id)
                if listing is None:
                    continue
                if listing.available and rent_lookups < MAX_RENT_LOOKUPS:
                    rent_lookups += 1
                    listing = self._with_rent(client, listing)
                listings.append(listing)
            logger.info("CROUS tool %d: %d listing(s)", tool_id, len(listings))
            return listings

    def _resolve_tool_id(self, client: httpx.Client) -> int:
        if self._tool_id is not None:
            return self._tool_id
        try:
            response = client.get(f"{BASE_URL}/")
            response.raise_for_status()
            tool_id = detect_tool_id(response.text)
        except httpx.HTTPError:
            logger.exception("CROUS homepage unavailable; cannot detect campaign id")
            tool_id = None
        if tool_id is None:
            raise RuntimeError("Could not detect the CROUS campaign tool id; set CROUS_TOOL_ID")
        return tool_id

    def _search(self, client: httpx.Client, tool_id: int) -> list[dict]:
        url = f"{BASE_URL}/api/fr/search/{tool_id}"
        items: list[dict] = []
        seen_ids: set[str] = set()
        for page in range(1, MAX_PAGES + 1):
            payload = {
                "idTool": tool_id,
                "need_aggregation": True,
                "page": page,
                "pageSize": PAGE_SIZE,
                "sector": None,
                "occupationModes": [],
                "location": self._location,
                "residence": None,
                "precision": 4,
                "equipment": [],
                "adaptedPmr": False,
                "area": {"min": 0},
                "price": {"max": 10000000},
                "toolMechanism": "residual",
            }
            response = client.post(url, json=payload)
            response.raise_for_status()
            data = response.json()
            results = data.get("results") if isinstance(data, dict) else None
            if not isinstance(results, dict):
                results = data if isinstance(data, dict) else {}
            page_items = results.get("items") or []
            if not isinstance(page_items, list):
                page_items = []
            for item in page_items:
                if isinstance(item, dict) and str(item.get("id")) not in seen_ids:
                    seen_ids.add(str(item.get("id")))
                    items.append(item)
            total = results.get("total")
            if isinstance(total, dict):
                total = total.get("value")
            if not page_items or len(page_items) < PAGE_SIZE:
                break
            if isinstance(total, int) and len(seen_ids) >= total:
                break
        return items

    def _with_rent(self, client: httpx.Client, listing: Listing) -> Listing:
        try:
            response = client.get(listing.url)
            response.raise_for_status()
        except httpx.HTTPError:
            logger.warning("Could not load CROUS detail page %s", listing.url)
            return listing
        rent = parse_rent(response.text)
        if rent is None:
            return listing
        return replace(listing, price=rent, raw={**listing.raw, "rent_min": rent})
