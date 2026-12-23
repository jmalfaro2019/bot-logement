from __future__ import annotations

from pathlib import Path

import httpx

from bot_logement.models import HousingType
from bot_logement.sources.cohebergement import CohebergementSource
from bot_logement.sources.cohebergement import parse_ads as parse_cob
from bot_logement.sources.locservice import LocserviceSource
from bot_logement.sources.locservice import parse_ads as parse_loc

FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_locservice_ads() -> None:
    html = (FIXTURES / "locservice_ads.html").read_text(encoding="utf-8")
    listings = parse_loc(html)

    assert len(listings) == 3
    first = listings[0]
    assert first.source == "locservice"
    assert first.external_id == "444651"
    assert first.title == "Chambre meublée à louer"
    assert first.price == 550.0
    assert first.city == "Vélizy-Villacoublay"
    assert first.housing_type == HousingType.COLOCATION
    assert first.available is True
    assert first.url.endswith("/444651")

    assert [(listing.external_id, listing.price) for listing in listings[1:]] == [
        ("2491546", 500.0),
        ("135777", 580.0),
    ]


def test_locservice_fetch() -> None:
    html = (FIXTURES / "locservice_ads.html").read_text(encoding="utf-8")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/yvelines-78/location-chambre-velizy-villacoublay.html"
        return httpx.Response(200, text=html)

    listings = LocserviceSource(transport=httpx.MockTransport(handler)).fetch()
    assert len(listings) == 3


def test_parse_cohebergement_skips_cards_without_monthly_price() -> None:
    html = (FIXTURES / "cohebergement_ads.html").read_text(encoding="utf-8")
    listings = parse_cob(html)

    assert [listing.external_id for listing in listings] == ["41399", "46947"]
    first = listings[0]
    assert first.source == "cohebergement"
    assert first.title == "Chambre à proximité de Versailles ? Vélizy ? Paris ?"
    assert first.price == 500.0
    assert first.city == "Vélizy-Villacoublay"
    assert first.housing_type == HousingType.COLOCATION
    assert first.available is True
    assert first.url == "https://www.cohebergement.com/accommodation/41399"
    assert listings[1].price == 480.0


def test_cohebergement_fetch_paginates_until_empty_page() -> None:
    html = (FIXTURES / "cohebergement_ads.html").read_text(encoding="utf-8")
    requested_pages: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        page = request.url.params.get("page")
        requested_pages.append(page)
        if page in (None, "2"):
            return httpx.Response(200, text=html)
        return httpx.Response(200, text="<html><body>no cards</body></html>")

    listings = CohebergementSource(transport=httpx.MockTransport(handler)).fetch()

    assert requested_pages == [None, "2", "3"]
    assert {listing.external_id for listing in listings} == {"41399", "46947"}
