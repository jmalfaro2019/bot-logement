from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from bot_logement.models import HousingType
from bot_logement.sources.crous import (
    CrousSessionExpiredError,
    CrousSource,
    check_crous_session,
    detect_tool_id,
    parse_city,
    parse_rent,
    parse_search_item,
)

FIXTURES = Path(__file__).parent / "fixtures"


def load_json(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def load_text(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_detect_tool_id_picks_highest_campaign() -> None:
    assert detect_tool_id(load_text("crous_homepage.html")) == 48
    assert detect_tool_id("<html>nothing here</html>") is None


def test_parse_city_from_address() -> None:
    assert parse_city("2 rue Sophie Germain 91400 Orsay") == "Orsay"
    assert parse_city("") is None


def test_parse_rent_returns_lowest_value_of_range() -> None:
    assert parse_rent(load_text("crous_accommodation.html")) == 372.86
    assert parse_rent("<html><body><p>no rent here</p></body></html>") is None


def test_parse_search_items() -> None:
    items = load_json("crous_search.json")["results"]["items"]
    studio = parse_search_item(items[0], 48)
    coloc = parse_search_item(items[1], 48)

    assert studio is not None
    assert studio.source == "crous"
    assert studio.external_id == "2542"
    assert studio.title == "Saclay-Eileen Gray - T1"
    assert studio.city == "Orsay"
    assert studio.housing_type == HousingType.STUDIO
    assert studio.available is True
    assert studio.url == "https://trouverunlogement.lescrous.fr/tools/48/accommodations/2542"
    assert studio.price is None  # rent is fetched from the detail page

    assert coloc is not None
    assert coloc.housing_type == HousingType.COLOCATION


def test_fetch_resolves_tool_id_searches_and_reads_rent() -> None:
    items = load_json("crous_search.json")["results"]["items"]
    detail = load_text("crous_accommodation.html")
    requests: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append((request.method, request.url.path))
        if request.url.path == "/":
            return httpx.Response(200, text=load_text("crous_homepage.html"))
        if request.url.path == "/api/fr/search/48":
            payload = json.loads(request.content)
            assert payload["price"]["max"] == 10000000
            assert payload["toolMechanism"] == "residual"
            return httpx.Response(200, json={"results": {"items": items, "total": {"value": 2}}})
        if request.url.path.endswith("/accommodations/2542") or request.url.path.endswith(
            "/accommodations/3006"
        ):
            return httpx.Response(200, text=detail)
        return httpx.Response(404)

    source = CrousSource(transport=httpx.MockTransport(handler))
    listings = source.fetch()

    assert len(listings) == 2
    assert {listing.external_id for listing in listings} == {"2542", "3006"}
    assert all(listing.price == 372.86 for listing in listings)
    assert requests[0] == ("GET", "/")
    assert ("POST", "/api/fr/search/48") in requests
    assert sum(1 for method, path in requests if "accommodations" in path) == 2


def test_explicit_tool_id_skips_homepage_lookup() -> None:
    paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        if request.url.path == "/api/fr/search/47":
            return httpx.Response(200, json={"results": {"items": [], "total": 0}})
        return httpx.Response(500)

    source = CrousSource(tool_id=47, transport=httpx.MockTransport(handler))
    assert source.fetch() == []
    assert paths == ["/api/fr/search/47"]


def test_authenticated_fetch_checks_health_and_sends_cookie_everywhere() -> None:
    items = load_json("crous_search.json")["results"]["items"]
    detail = load_text("crous_accommodation.html")
    requests: list[tuple[str, str, str | None]] = []
    cookie = "PHPSESSID=test-session"

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append((request.method, request.url.path, request.headers.get("cookie")))
        if request.url.path == "/api/health":
            return httpx.Response(200, json={"isUserLoggedIn": True})
        if request.url.path == "/api/fr/search/48":
            return httpx.Response(200, json={"results": {"items": items, "total": {"value": 2}}})
        if request.url.path.endswith("/accommodations/2542") or request.url.path.endswith(
            "/accommodations/3006"
        ):
            return httpx.Response(200, text=detail)
        return httpx.Response(404)

    source = CrousSource(tool_id=48, cookie=cookie, transport=httpx.MockTransport(handler))
    listings = source.fetch()

    assert len(listings) == 2
    assert requests[0] == ("GET", "/api/health", cookie)
    assert ("POST", "/api/fr/search/48", cookie) in requests
    assert all(seen_cookie == cookie for _, _, seen_cookie in requests)


def test_authenticated_fetch_fails_closed_when_session_expired() -> None:
    paths: list[str] = []
    cookie = "PHPSESSID=expired"

    def handler(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        if request.url.path == "/api/health":
            return httpx.Response(200, json={"isUserLoggedIn": False})
        return httpx.Response(500)

    source = CrousSource(tool_id=48, cookie=cookie, transport=httpx.MockTransport(handler))

    with pytest.raises(CrousSessionExpiredError):
        source.fetch()
    assert paths == ["/api/health"]


def test_check_crous_session_reports_login_state() -> None:
    requests: list[tuple[str, str | None]] = []

    def logged_in_handler(request: httpx.Request) -> httpx.Response:
        requests.append((request.url.path, request.headers.get("cookie")))
        return httpx.Response(200, json={"isUserLoggedIn": True})

    assert (
        check_crous_session("PHPSESSID=test", transport=httpx.MockTransport(logged_in_handler))
        is True
    )
    assert requests == [("/api/health", "PHPSESSID=test")]

    def logged_out_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"isUserLoggedIn": False})

    assert (
        check_crous_session("PHPSESSID=expired", transport=httpx.MockTransport(logged_out_handler))
        is False
    )
