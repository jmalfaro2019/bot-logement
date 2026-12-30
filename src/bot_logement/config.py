"""Environment-driven settings. Load `.env` locally with `uv run --env-file .env`."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class Settings:
    telegram_bot_token: str | None = None
    telegram_chat_id: str | None = None
    budget_max_eur: float = 620.0
    state_file: Path = Path("state/seen.json")
    crous_tool_id: int | None = None
    crous_session_cookie: str | None = None

    @classmethod
    def from_env(cls) -> Settings:
        raw_tool_id = os.environ.get("CROUS_TOOL_ID", "").strip()
        raw_cookie = os.environ.get("CROUS_SESSION_COOKIE", "").strip()
        return cls(
            telegram_bot_token=os.environ.get("TELEGRAM_BOT_TOKEN") or None,
            telegram_chat_id=os.environ.get("TELEGRAM_CHAT_ID") or None,
            budget_max_eur=float(os.environ.get("BUDGET_MAX_EUR", "620")),
            state_file=Path(os.environ.get("STATE_FILE", "state/seen.json")),
            crous_tool_id=int(raw_tool_id) if raw_tool_id.isdigit() else None,
            crous_session_cookie=raw_cookie or None,
        )

    def require_telegram(self) -> tuple[str, str]:
        if not self.telegram_bot_token or not self.telegram_chat_id:
            raise RuntimeError(
                "TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID must be set "
                "(see .env.example, or run with --dry-run)"
            )
        return self.telegram_bot_token, self.telegram_chat_id
