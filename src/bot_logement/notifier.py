"""Alert delivery. Notifier is anything with `send(text) -> None`."""

from __future__ import annotations

from typing import Protocol

import httpx

TELEGRAM_API = "https://api.telegram.org"


class Notifier(Protocol):
    def send(self, text: str) -> None: ...


class TelegramNotifier:
    def __init__(self, token: str, chat_id: str, *, timeout: float = 15.0) -> None:
        self._url = f"{TELEGRAM_API}/bot{token}/sendMessage"
        self._chat_id = chat_id
        self._timeout = timeout

    def send(self, text: str) -> None:
        response = httpx.post(
            self._url,
            json={"chat_id": self._chat_id, "text": text, "disable_web_page_preview": True},
            timeout=self._timeout,
        )
        if response.status_code >= 400:
            # Do not echo the URL: it contains the bot token.
            raise RuntimeError(f"Telegram API HTTP {response.status_code}: {response.text[:200]}")
        body = response.json()
        if not body.get("ok"):
            raise RuntimeError(f"Telegram API error: {body}")


class ConsoleNotifier:
    """Prints alerts instead of sending them (local dry runs)."""

    def send(self, text: str) -> None:
        print(text, flush=True)


class NullNotifier:
    """Discards alerts; used by --seed to record current listings silently."""

    def send(self, text: str) -> None:
        return None
