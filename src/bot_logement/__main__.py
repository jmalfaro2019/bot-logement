"""Entrypoint: `uv run bot-logement [--dry-run | --seed]` (one poll per invocation)."""

from __future__ import annotations

import argparse
import logging
import sys

from bot_logement.config import Settings
from bot_logement.monitor import Monitor
from bot_logement.notifier import (
    ConsoleNotifier,
    Notifier,
    NullNotifier,
    TelegramNotifier,
)
from bot_logement.sources import build_sources
from bot_logement.sources.crous import check_crous_session
from bot_logement.store import SeenStore


def _check_crous_session(settings: Settings) -> int:
    logger = logging.getLogger("bot_logement")
    if not settings.crous_session_cookie:
        logger.warning("CROUS_SESSION_COOKIE is not configured; skipping session check.")
        return 0
    try:
        active = check_crous_session(settings.crous_session_cookie)
    except Exception:
        logger.exception("Could not verify the CROUS session cookie")
        return 1
    if active:
        logger.info("CROUS session is active.")
        return 0
    logger.error("CROUS session is expired; renew CROUS_SESSION_COOKIE.")
    if settings.telegram_bot_token and settings.telegram_chat_id:
        try:
            TelegramNotifier(settings.telegram_bot_token, settings.telegram_chat_id).send(
                "Sesión CROUS caducada: renueva la cookie CROUS_SESSION_COOKIE en "
                "GitHub Secrets. La búsqueda CROUS autenticada está pausada."
            )
        except Exception:
            logger.exception("Could not send the Telegram session-expired alert")
    return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="bot-logement",
        description="Poll housing sources and alert on new spots.",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--dry-run",
        action="store_true",
        help=("Print alerts instead of sending Telegram messages and do not persist seen state."),
    )
    mode.add_argument(
        "--seed",
        action="store_true",
        help=(
            "Record current listings as already alerted without sending anything "
            "or needing Telegram credentials. Use once before enabling real alerts."
        ),
    )
    mode.add_argument(
        "--check-crous-session",
        action="store_true",
        help=(
            "Check that CROUS_SESSION_COOKIE is still logged in; alert on Telegram "
            "and exit 1 when it has expired."
        ),
    )
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    logger = logging.getLogger("bot_logement")
    settings = Settings.from_env()
    if args.check_crous_session:
        return _check_crous_session(settings)

    notifier: Notifier
    store: SeenStore
    try:
        if args.dry_run:
            notifier = ConsoleNotifier()
            store = SeenStore(None)
        elif args.seed:
            notifier = NullNotifier()
            store = SeenStore(settings.state_file)
        else:
            token, chat_id = settings.require_telegram()
            notifier = TelegramNotifier(token, chat_id)
            store = SeenStore(settings.state_file)
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    sources = build_sources(settings)
    if not sources:
        logger.warning("No sources configured; nothing to monitor.")

    monitor = Monitor(sources, notifier, store, budget_max_eur=settings.budget_max_eur)
    alerts = monitor.run_once()
    logger.info("Run finished: %d new alert(s), %d seen listing(s).", len(alerts), len(store))
    return 0


if __name__ == "__main__":
    sys.exit(main())
