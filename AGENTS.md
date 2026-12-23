# AGENTS.md

## Project intent (confirmed by owner)

Housing-spot monitor: polls student residences and shared-flat listings near
Vélizy-Villacoublay (France) and sends an instant Telegram alert when a spot
opens, so the owner (IMT Nord Europe student, intern at Dassault Systèmes in
Vélizy) can submit his dossier immediately.

- First choice: studio in a residence. Second choice: colocation room.
- Hard budget cap: 620 EUR/month (`BUDGET_MAX_EUR`).
- Targets: CROUS/Lokaviz (Versailles CROUS area), private student residences
  (ARPEJ, HLM-IRP Les Aviateurs, AREF Stud'City, FJT ALFI...), and colocation
  listings. Evaluate proximity to Vélizy and housing profile for priority.
- Owner speaks Spanish: Telegram alert text is in Spanish; code, comments,
  docs and these instructions are in English.

## Decisions already made with the owner

- **Phased scope.** Phase 1: monitoring + Telegram alerts, manual dossier
  submission. Phase 2: automate dossier submission per site. Do not build
  Phase 2 before Phase 1 works end to end.
- Language: Python (>=3.11), managed with `uv` (`pyproject.toml` + `uv.lock`).
- Hosting: free 24/7 GitHub Actions cron. The bot must not depend on the
  owner's PC being on.
- Alerts via Telegram Bot API (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`).
- No login/credentials in Phase 1: everything uses public pages/APIs. The
  owner has a MesServicesÉtudiant account; credentials must never be pasted
  in chat or committed. If authenticated CROUS/Lokaviz is ever added, use a
  reused session cookie + GitHub Secrets on a private repo, never automated
  password login against the State SSO.

## Current state (verified live 2026-12-23)

Phase 1 works end to end with 4 active public sources (CROUS, ARPEJ, MLE,
Cohebergement) and 34 offline tests. `state/seen.json` was seeded on
2026-12-23 (146 listings, 55 alerted/available). `LocserviceSource` is
implemented and tested but NOT registered in `build_sources`: the site timed
out on 2026-12-23 and could not be seeded; register it only after a successful
`--seed`, otherwise its first fetch alerts all ~47 ads at once.
`uv run bot-logement --dry-run` fetches real listings. The repo is
git-initialised but has no remote.

## Commands

`uv` was installed with `pip --user`; if `uv` is not on PATH, prepend
`%APPDATA%\Python\Python314\Scripts` to PATH.

- `uv sync` — install deps (edit `pyproject.toml` with `uv add`/`uv remove`, never by hand)
- `uv run bot-logement --dry-run` — one poll, prints alerts, no Telegram, no state write
- `uv run bot-logement --seed` — one poll, records current listings as alerted, sends nothing
- `uv run --env-file .env bot-logement` — real run (copy `.env.example` to `.env`)
- `uv run ruff check .` and `uv run ruff format .`
- `uv run pytest -q`
- Single test: `uv run pytest tests/test_monitor.py::test_name -q`

CI (`.github/workflows/ci.yml`) runs `uv sync --locked`, ruff check, pytest on
every push/PR. Ruff must keep ignoring `.agents/`; that is why
`pyproject.toml` has `extend-exclude = [".agents"]` — without it, formatting
check fails on skill docs.

## Architecture

- `src/bot_logement/models.py` — `Listing` (frozen dataclass) with `source`,
  `external_id`, `price` (monthly EUR), `city`, `housing_type`, `available`,
  `units` (free spots). `Listing.key` = `"{source}:{external_id}"` is the
  de-duplication key; keep `external_id` stable across runs per adapter.
- `src/bot_logement/sources/` — one module per platform, each exposing a class
  with `name` and `fetch() -> list[Listing]`; registered in `build_sources()`
  in `sources/__init__.py`. Parsing is pure functions (`parse_*`) tested
  offline; adapters accept `transport: httpx.BaseTransport | None` for
  `httpx.MockTransport` tests.
  - `crous.py` — CROUS public search API (see Source quirks).
  - `arpej.py` — `https://www.arpej.fr/fr/nos-residences`, cities
    Vélizy-Villacoublay + Meudon only.
  - `mle.py` — Mon Logement Étudiant city page for `velizy-villacoublay`
    (embedded Next.js RSC JSON: per-typology `nbAvailable`, `priceMin`).
  - `locservice.py` — Vélizy room ads (47 cards on one page, monthly price).
  - `cohebergement.py` — Vélizy chambres chez l'habitant, paginated
    `?page=N` up to 10; skips cards without a monthly price ("- /mois").
- `src/bot_logement/monitor.py` — `Monitor.run_once()` polls every source
  (a failing source is logged and skipped without touching its stored state).
  Per listing: unavailable → store `available=False, alerted=False`; over
  budget → store `available=True, alerted=False` (a later price drop still
  alerts); eligible & (new, or was unavailable, or alerted and `units`
  increased) → send alert (`restock=True` header "Plaza libre de nuevo" when
  it was previously tracked as unavailable or units increased), then store
  `available=True, alerted=True`. Successfully fetched listings missing from
  the source response are marked unavailable so their return alerts as
  restock. Failed Telegram sends leave state unalerted and retry next run.
  Listings with `price is None` are alerted as "precio desconocido".
- `src/bot_logement/store.py` — `SeenStore` persists `{"listings": {key:
  {"available": bool, "units": int, "alerted": bool}}}` in
  `state/seen.json` (`STATE_FILE`; `None` = in-memory only). Legacy
  `{"seen": [...]}` files are migrated on load.
- `src/bot_logement/notifier.py` — `Notifier` protocol, `TelegramNotifier`
  (httpx POST to sendMessage; never log its URL, it contains the bot token),
  `ConsoleNotifier` (dry run), `NullNotifier` (seed).
- `src/bot_logement/__main__.py` — entrypoint `bot-logement`; one poll per
  invocation. Flags are mutually exclusive: `--dry-run` (console, no state),
  `--seed` (no-op notifier, writes state, no Telegram secrets needed), default
  real run exits 2 if Telegram secrets are missing.
- `config.py` — env-driven `Settings` (`BUDGET_MAX_EUR`, `STATE_FILE`,
  `CROUS_TOOL_ID`).

## Source quirks (verified live; re-verify if a source breaks)

- **CROUS**: `POST https://trouverunlogement.lescrous.fr/api/fr/search/{tool_id}`
  with `location` = two opposite corners (`{lon,lat}`), `price.max` in
  **cents**, `toolMechanism: "residual"`. `tool_id` is the campaign id; the
  homepage currently only shows `/tools/48/search`, code picks the highest
  `/tools/N/search|cart` link unless `CROUS_TOOL_ID` is set. `bookingData.amount`
  is the **deposit**, not the rent; the rent comes from the accommodation
  detail page (`Loyer : ... de X à Y €`, range has one € at the end → parse
  all numbers and take min). Only available items get a detail-page lookup
  (cap 15 per run). Search redacted without login may hide part of the offer.
- **Mon Logement Étudiant**: robots.txt disallows `/api/*` and allows HTML.
  Parse only the public city HTML page; residence objects live in
  `self.__next_f.push([1,"..."])` RSC chunks. Keep `citySlug ==
  "velizy-villacoublay"`, dedupe by residence id, emit one Listing per
  typology with `nbAvailable > 0` (null/0 skipped). Availability is declared
  by managers and can be stale (Stud'City shows 2 available while its own
  site says complet; Les Aviateurs showed 4 on 2026-12-15). FJT ALFI is not
  on this platform.
- **ARPEJ**: index page meta spans show `· complet` or `· N disponible(s)`;
  price `· dès 452,79 €/mois`. One request covers all cities; filter by city.
  ARPEJ `robots.txt` explicitly allows the site.
- **Locservice**: server-rendered cards `li.accommodation-ad`; city like
  `Vélizy-Villacoublay (78140)`, price `550 €/mois`. robots.txt allows it.
- **Cohebergement**: cards `.listing-card`, monthly price only in
  `.price-card` with period `/mois`; absolute URLs built from relative hrefs.
- **Not used**: Lokaviz (robots.txt disallows search result pages and contact
  requires MesServices login → manual alerts only), Zimo (403 WAF),
  Leboncoin/SeLoger/Studapart (anti-bot or account). Do not add stealth/bypass.
- First real run would alert every currently available listing (~78 on
  2026-12-15). Run `uv run bot-logement --seed` once and commit
  `state/seen.json` before enabling the cron.

## Testing quirks

- Tests never touch the network: fakes for `Source`/`Notifier` in
  `tests/test_monitor.py`; trimmed real fixtures in `tests/fixtures/` +
  `httpx.MockTransport` in `tests/test_crous.py`, `test_arpej.py`,
  `test_mle.py`, `test_colocation.py`. Fixtures are UTF-8 with real accents.
- Under pytest, `logging.basicConfig` in `main()` is a no-op because pytest
  configures logging itself. Assert log output with `caplog`, not `capsys`.
- `tests/test_monitor.py` monkeypatches `cli.build_sources` in CLI tests so
  `--seed`/`--dry-run` never hit the real network.

## Operational constraints (non-negotiable)

- The dossier holds sensitive data (ID, RIB, convention de stage, garant
  documents). Never commit it; env vars or gitignored files only. The repo
  may be public (free Actions).
- Scraping: poll gently (cron is every 15 min in `.github/workflows/monitor.yml`),
  prefer JSON/public pages, do not add stealth/bot-bypass or paid scraping
  services. Losing an account loses the lead.
- `monitor.yml` needs repo secrets `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`,
  has `contents: write`, and commits `state/seen.json` back after each run.
  GitHub scheduled cron can be delayed during peak times.
- Owner to-dos outside code: Visale guarantee (free, <24h), MesServices
  DSE with "je demande un logement", call HLM-IRP for Les Aviateurs spots,
  create manual alerts on Mon Logement Étudiant and Lokaviz.

## Installed skills (project scope: `.agents/skills/`, lockfile `skills-lock.json`)

- `scrapling-official` (D4Vinci/Scrapling) — official Scrapling docs:
  fetching, parsing, adaptive selectors, spiders. Use when writing source
  adapters. Note: it is NOT yet a project dependency; add it with `uv add` if
  wanted. Snyk flags it critical, but the package contains only docs/examples
  (no scripts).
- `uv` (astral-sh) — uv workflows; always run Python tooling via `uv run`.
- `playwright-automation-fill-in-form` (github/awesome-copilot) — Phase 2
  reference only; it is a single worked example, not a general guide.
- Restore on another machine: `npx skills install` (or re-add with
  `npx skills add <owner/repo@skill> -p -a opencode -y`).
