from __future__ import annotations

import json
from pathlib import Path

import bot_logement.__main__ as cli
from bot_logement.models import HousingType, Listing
from bot_logement.monitor import Monitor, format_alert
from bot_logement.store import SeenState, SeenStore


class FakeSource:
    def __init__(
        self,
        name: str,
        listings: list[Listing] | None = None,
        error: Exception | None = None,
    ) -> None:
        self.name = name
        self._listings = listings or []
        self._error = error

    def fetch(self) -> list[Listing]:
        if self._error is not None:
            raise self._error
        return list(self._listings)


class FakeNotifier:
    def __init__(self, fail: bool = False) -> None:
        self.messages: list[str] = []
        self.fail = fail

    def send(self, text: str) -> None:
        if self.fail:
            raise RuntimeError("boom")
        self.messages.append(text)


def make_listing(**overrides: object) -> Listing:
    defaults: dict[str, object] = {
        "source": "residence-a",
        "external_id": "42",
        "title": "Studio 20m2",
        "url": "https://example.test/42",
        "price": 590.0,
        "city": "Vélizy-Villacoublay",
        "housing_type": HousingType.STUDIO,
    }
    defaults.update(overrides)
    return Listing(**defaults)  # type: ignore[arg-type]


def test_new_eligible_listing_is_alerted_and_persisted(tmp_path: Path) -> None:
    store_path = tmp_path / "seen.json"
    notifier = FakeNotifier()
    listing = make_listing()

    alerts = Monitor(
        [FakeSource("residence-a", [listing])], notifier, SeenStore(store_path)
    ).run_once()

    assert alerts == [listing]
    assert len(notifier.messages) == 1
    assert "https://example.test/42" in notifier.messages[0]
    assert "Nuevo alojamiento" in notifier.messages[0]
    reloaded = SeenStore(store_path)
    assert reloaded.get(listing.key) == SeenState(available=True, units=1, alerted=True)
    raw = json.loads(store_path.read_text(encoding="utf-8"))
    assert raw["listings"][listing.key] == {"available": True, "units": 1, "alerted": True}


def test_seen_listing_is_not_alerted_twice(tmp_path: Path) -> None:
    store_path = tmp_path / "seen.json"
    source = FakeSource("residence-a", [make_listing()])
    notifier = FakeNotifier()

    Monitor([source], notifier, SeenStore(store_path)).run_once()
    alerts = Monitor([source], notifier, SeenStore(store_path)).run_once()

    assert alerts == []
    assert len(notifier.messages) == 1


def test_over_budget_listing_alerts_once_price_drops(tmp_path: Path) -> None:
    store_path = tmp_path / "seen.json"
    notifier = FakeNotifier()
    expensive = make_listing(price=700.0)

    Monitor([FakeSource("residence-a", [expensive])], notifier, SeenStore(store_path)).run_once()
    assert notifier.messages == []
    state = SeenStore(store_path).get(expensive.key)
    assert state == SeenState(available=True, units=1, alerted=False)

    cheaper = make_listing(price=600.0)
    alerts = Monitor(
        [FakeSource("residence-a", [cheaper])], notifier, SeenStore(store_path)
    ).run_once()

    assert alerts == [cheaper]
    assert len(notifier.messages) == 1
    assert "Nuevo alojamiento" in notifier.messages[0]


def test_unavailable_listing_is_tracked_but_not_alerted(tmp_path: Path) -> None:
    store_path = tmp_path / "seen.json"
    notifier = FakeNotifier()
    unavailable = make_listing(available=False)

    Monitor([FakeSource("residence-a", [unavailable])], notifier, SeenStore(store_path)).run_once()

    assert notifier.messages == []
    state = SeenStore(store_path).get(unavailable.key)
    assert state == SeenState(available=False, units=1, alerted=False)


def test_listing_becoming_available_again_alerts_as_restock(tmp_path: Path) -> None:
    store_path = tmp_path / "seen.json"
    notifier = FakeNotifier()
    available = make_listing()

    Monitor([FakeSource("residence-a", [available])], notifier, SeenStore(store_path)).run_once()
    unavailable = make_listing(available=False)
    Monitor([FakeSource("residence-a", [unavailable])], notifier, SeenStore(store_path)).run_once()
    alerts = Monitor(
        [FakeSource("residence-a", [available])], notifier, SeenStore(store_path)
    ).run_once()

    assert alerts == [available]
    assert len(notifier.messages) == 2
    assert "Plaza libre de nuevo" in notifier.messages[1]


def test_listing_disappearing_then_reappearing_alerts_as_restock(tmp_path: Path) -> None:
    store_path = tmp_path / "seen.json"
    notifier = FakeNotifier()
    listing = make_listing()

    Monitor([FakeSource("residence-a", [listing])], notifier, SeenStore(store_path)).run_once()
    # Successful fetch without the listing: it is gone, so mark it unavailable.
    Monitor([FakeSource("residence-a", [])], notifier, SeenStore(store_path)).run_once()
    assert SeenStore(store_path).get(listing.key).available is False

    alerts = Monitor(
        [FakeSource("residence-a", [listing])], notifier, SeenStore(store_path)
    ).run_once()

    assert alerts == [listing]
    assert "Plaza libre de nuevo" in notifier.messages[1]


def test_more_units_than_before_alerts_as_restock(tmp_path: Path) -> None:
    store_path = tmp_path / "seen.json"
    notifier = FakeNotifier()
    one_spot = make_listing(units=1)

    Monitor([FakeSource("residence-a", [one_spot])], notifier, SeenStore(store_path)).run_once()
    alerts = Monitor(
        [FakeSource("residence-a", [make_listing(units=3)])], notifier, SeenStore(store_path)
    ).run_once()

    assert len(alerts) == 1
    assert len(notifier.messages) == 2
    assert "Plaza libre de nuevo" in notifier.messages[1]
    assert "3 disponibles" in notifier.messages[1]


def test_fewer_units_than_before_does_not_alert(tmp_path: Path) -> None:
    store_path = tmp_path / "seen.json"
    notifier = FakeNotifier()

    Monitor(
        [FakeSource("residence-a", [make_listing(units=3)])], notifier, SeenStore(store_path)
    ).run_once()
    alerts = Monitor(
        [FakeSource("residence-a", [make_listing(units=1)])], notifier, SeenStore(store_path)
    ).run_once()

    assert alerts == []
    assert len(notifier.messages) == 1
    assert SeenStore(store_path).get("residence-a:42").units == 1


def test_failing_source_does_not_block_others_or_lose_state(tmp_path: Path) -> None:
    store_path = tmp_path / "seen.json"
    notifier = FakeNotifier()
    listing_a = make_listing(source="residence-a", external_id="1")
    listing_b = make_listing(source="residence-b", external_id="7")
    Monitor(
        [FakeSource("residence-a", [listing_a]), FakeSource("residence-b", [listing_b])],
        notifier,
        SeenStore(store_path),
    ).run_once()

    notifier.messages.clear()
    sources = [
        FakeSource("residence-a", error=RuntimeError("site down")),
        FakeSource("residence-b", [listing_b]),
    ]
    alerts = Monitor(sources, notifier, SeenStore(store_path)).run_once()

    assert alerts == []
    assert notifier.messages == []
    # The failed source's listing must still be marked available/alerted.
    assert SeenStore(store_path).get(listing_a.key) == SeenState(
        available=True, units=1, alerted=True
    )


def test_failed_alert_is_retried_next_run(tmp_path: Path) -> None:
    store_path = tmp_path / "seen.json"
    listing = make_listing()
    source = FakeSource("residence-a", [listing])

    Monitor([source], FakeNotifier(fail=True), SeenStore(store_path)).run_once()
    assert SeenStore(store_path).get(listing.key) is None

    notifier = FakeNotifier()
    alerts = Monitor([source], notifier, SeenStore(store_path)).run_once()

    assert alerts == [listing]


def test_listing_without_price_is_alerted(tmp_path: Path) -> None:
    notifier = FakeNotifier()
    unknown_price = make_listing(price=None)

    alerts = Monitor(
        [FakeSource("residence-a", [unknown_price])], notifier, SeenStore(None)
    ).run_once()

    assert alerts == [unknown_price]
    assert "precio desconocido" in notifier.messages[0]


def test_legacy_seen_file_is_migrated(tmp_path: Path) -> None:
    store_path = tmp_path / "seen.json"
    store_path.write_text(json.dumps({"seen": ["residence-a:42"]}), encoding="utf-8")

    state = SeenStore(store_path).get("residence-a:42")

    assert state == SeenState(available=True, units=1, alerted=True)


def test_seed_records_state_without_telegram_or_alerts(tmp_path: Path, monkeypatch) -> None:
    store_path = tmp_path / "seen.json"
    listing = make_listing()
    monkeypatch.setenv("STATE_FILE", str(store_path))
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    monkeypatch.setattr(
        cli, "build_sources", lambda settings: [FakeSource("residence-a", [listing])]
    )

    assert cli.main(["--seed"]) == 0

    state = SeenStore(store_path).get(listing.key)
    assert state == SeenState(available=True, units=1, alerted=True)


def test_dry_run_needs_no_telegram_and_writes_no_state(tmp_path: Path, monkeypatch, caplog) -> None:
    store_path = tmp_path / "seen.json"
    monkeypatch.setenv("STATE_FILE", str(store_path))
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    monkeypatch.setattr(cli, "build_sources", lambda settings: [])

    with caplog.at_level("WARNING", logger="bot_logement"):
        assert cli.main(["--dry-run"]) == 0
    assert not store_path.exists()
    assert "No sources configured" in caplog.text


def test_missing_telegram_secrets_exits_with_error(monkeypatch, capsys) -> None:
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)

    assert cli.main([]) == 2
    assert "TELEGRAM_BOT_TOKEN" in capsys.readouterr().err


def test_check_crous_session_skips_when_cookie_not_configured(monkeypatch, caplog) -> None:
    monkeypatch.delenv("CROUS_SESSION_COOKIE", raising=False)

    with caplog.at_level("WARNING", logger="bot_logement"):
        assert cli.main(["--check-crous-session"]) == 0
    assert "CROUS_SESSION_COOKIE" in caplog.text


def test_check_crous_session_valid_cookie_exits_zero(monkeypatch, caplog) -> None:
    monkeypatch.setenv("CROUS_SESSION_COOKIE", "PHPSESSID=test")
    seen: list[str] = []
    monkeypatch.setattr(cli, "check_crous_session", lambda cookie: seen.append(cookie) or True)

    with caplog.at_level("INFO", logger="bot_logement"):
        assert cli.main(["--check-crous-session"]) == 0
    assert seen == ["PHPSESSID=test"]
    assert "CROUS session is active." in caplog.text


def test_check_crous_session_expired_alerts_telegram_and_fails(monkeypatch) -> None:
    monkeypatch.setenv("CROUS_SESSION_COOKIE", "PHPSESSID=expired")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "test-token")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "test-chat")
    notifier = FakeNotifier()
    monkeypatch.setattr(cli, "check_crous_session", lambda cookie: False)
    monkeypatch.setattr(cli, "TelegramNotifier", lambda token, chat_id: notifier)

    assert cli.main(["--check-crous-session"]) == 1
    assert len(notifier.messages) == 1
    assert "CROUS_SESSION_COOKIE" in notifier.messages[0]
    assert "test-token" not in notifier.messages[0]


def test_format_alert_contains_key_fields() -> None:
    text = format_alert(make_listing())

    assert "590 EUR/mes" in text
    assert "Vélizy-Villacoublay" in text
    assert "https://example.test/42" in text
