from __future__ import annotations

from pathlib import Path

import httpx

from bot_logement.models import HousingType
from bot_logement.sources.arpej import ArpejSource, parse_residences

FIXTURES = Path(__file__).parent / "fixtures"


def load_html() -> str:
    return (FIXTURES / "arpej_residences.html").read_text(encoding="utf-8")


def test_parse_residences_keeps_only_target_cities() -> None:
    listings = parse_residences(load_html())
    by_slug = {listing.external_id: listing for listing in listings}

    assert "scipion-residence-etudiante-paris" not in by_slug  # Paris filtered out
    assert len(by_slug) == 4
    assert {listing.city for listing in listings} == {"Vélizy-Villacoublay", "Meudon"}


def test_parse_residences_availability_units_and_price() -> None:
    by_slug = {listing.external_id: listing for listing in parse_residences(load_html())}

    complet = by_slug["campuseo-partie-pour-etudiants-residence-etudiante-velizy-villacoublay"]
    assert complet.available is False
    assert complet.units == 1
    assert complet.price == 590.0
    assert complet.housing_type == HousingType.STUDIO

    one = by_slug["millenium-residence-jeunes-actifs-velizy-villacoublay"]
    assert one.available is True
    assert one.units == 1
    assert one.price == 483.0

    two = by_slug["victor-guerreau-residence-etudiante-velizy-villacoublay"]
    assert two.available is True
    assert two.units == 2
    assert two.price == 452.79
    assert two.url.startswith("https://www.arpej.fr/fr/residence/")


def test_parse_residences_accepts_custom_cities() -> None:
    listings = parse_residences(load_html(), cities=("Paris",))
    assert [listing.external_id for listing in listings] == ["scipion-residence-etudiante-paris"]


def test_fetch_uses_public_index() -> None:
    seen_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        return httpx.Response(200, text=load_html())

    source = ArpejSource(cities=("Vélizy-Villacoublay",), transport=httpx.MockTransport(handler))
    listings = source.fetch()

    assert len(listings) == 3
    assert seen_urls == ["https://www.arpej.fr/fr/nos-residences"]
