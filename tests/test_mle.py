from __future__ import annotations

import json
from pathlib import Path

import httpx

from bot_logement.models import HousingType
from bot_logement.sources.mle import MleSource, extract_flight_text, parse_residences

FIXTURES = Path(__file__).parent / "fixtures"


def load_html() -> str:
    return (FIXTURES / "mle_city.html").read_text(encoding="utf-8")


def make_page(residences: list[dict]) -> str:
    flight = "2:[" + ",".join(json.dumps(r, ensure_ascii=False) for r in residences) + "]\n"
    return (
        "<!doctype html><html><body><script>self.__next_f.push([1,"
        + json.dumps(flight)
        + "])</script></body></html>"
    )


def test_extract_flight_text_decodes_next_chunks() -> None:
    text = extract_flight_text(load_html())
    assert '"slug": "les-aviateurs"' in text or '"slug":"les-aviateurs"' in text
    assert "self.__next_f.push" not in text


def test_parse_residences_available_typologies_only_for_city() -> None:
    listings = parse_residences(load_html(), "velizy-villacoublay")
    by_key = {listing.external_id: listing for listing in listings}

    # Duplicates in the payload are collapsed; only Velizy available offers remain.
    assert set(by_key) == {"3955-t1", "4338-t1"}

    aviateurs = by_key["3955-t1"]
    assert aviateurs.source == "mle"
    assert aviateurs.title == "les Aviateurs - T1"
    assert aviateurs.price == 470.0
    assert aviateurs.units == 4
    assert aviateurs.available is True
    assert aviateurs.city == "Vélizy-Villacoublay"
    assert aviateurs.housing_type == HousingType.STUDIO
    assert aviateurs.url.endswith(
        "/trouver-un-logement-etudiant/ville/velizy-villacoublay/les-aviateurs"
    )
    assert aviateurs.raw["owner"] == "HLM-IRP"

    studcity = by_key["4338-t1"]
    assert studcity.units == 2
    assert studcity.price == 455.0
    assert studcity.raw["availability_updated_at"] == "2026-11-20T13:54:24.455Z"


def test_null_and_zero_availability_are_skipped() -> None:
    residences = [
        {
            "id": 1,
            "name": "Test",
            "slug": "test",
            "citySlug": "velizy-villacoublay",
            "city": "Vélizy-Villacoublay",
            "priceMin": 500,
            "typologies": {
                "t1": {"nbAvailable": None, "priceMin": 500},
                "t1_bis": {"nbAvailable": 0, "priceMin": 550},
                "t2": {"nbAvailable": 2, "priceMin": 600},
            },
        }
    ]

    listings = parse_residences(make_page(residences), "velizy-villacoublay")

    assert [(listing.external_id, listing.price, listing.units) for listing in listings] == [
        ("1-t2", 600.0, 2)
    ]


def test_fetch_requests_city_page() -> None:
    seen_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        return httpx.Response(200, text=load_html())

    source = MleSource(transport=httpx.MockTransport(handler))
    listings = source.fetch()

    assert len(listings) == 2
    assert seen_urls == [
        "https://monlogementetudiant.beta.gouv.fr/trouver-un-logement-etudiant/ville/velizy-villacoublay"
    ]
