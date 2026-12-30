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
- Credentials: never pasted in chat or committed; never automate password
  login against the State SSO. Authenticated CROUS search uses an optional
  reused session cookie in GitHub secret `CROUS_SESSION_COOKIE` (owner renews
  it manually). Lokaviz remains manual. GitHub secrets are not exposed on
  public repos, so the repo can stay public unless the owner decides otherwise.

## Current state (verified 2026-12-30)

Phase 1 works end to end with 4 active sources (CROUS, ARPEJ, MLE,
Cohebergement) and 40 offline tests. CROUS accepts optional
`CROUS_SESSION_COOKIE`: it sends the cookie on every request, checks
`/api/health` (`isUserLoggedIn`) before searching, and fails closed (state
untouched) if the session expired. `.github/workflows/crous-session.yml` checks
the cookie daily and sends a Telegram alert + exits 1 when expired. The owner
still needs to add the `CROUS_SESSION_COOKIE` secret.
`state/seen.json` was seeded on 2026-12-23 (146 listings, 55 alerted/available).
`LocserviceSource` is implemented and tested but NOT registered in
`build_sources`: the site timed out on 2026-12-23 and could not be seeded;
register it only after a successful `--seed`, otherwise its first fetch alerts
all ~47 ads at once. `uv run bot-logement --dry-run` fetches real listings.

Live deployment: PUBLIC repo https://github.com/jmalfaro2019/bot-logement
(branch `main`), GitHub Actions secrets `TELEGRAM_BOT_TOKEN` and
`TELEGRAM_CHAT_ID` are set, `CROUS_SESSION_COOKIE` is pending owner setup;
`monitor.yml` cron every 15 min includes the CROUS cookie;
`crous-session.yml` is daily. Telegram bot: @Velizy_housing_bot. Owner's `.env`
lives only locally (ignored).

## Private housing-dossier workspace (outside this repo)

The owner's application files live at
`C:\Documentos\Personal\Logement\` on the current machine (sibling of this
repo, NOT in git). Read `datos_personales.md` there for identity/contact,
school, internship dates (9 Feb 2027 -> 1 Sep 2027), Visale status and
per-dossier state instead of asking again.

```
Logement/
├── datos_personales.md        # private owner data + dossier status/index
├── seguimiento_residencia.md  # private checklist, status table and application log
├── Kit_candidatura/           # reusable kit: 6 master PDFs + per-residence checklists
├── _tools/fill_irp.py         # PyMuPDF script that regenerates the filled IRP PDF
└── Les aviateurs/
    ├── formulaire_logement_etudiant_IRP.pdf      # original blank form
    ├── formulaire_les_aviateurs_relleno.pdf      # filled copy (phone/email, Visale)
    └── documentos_a_enviar/                      # sent dossier copy (LEEME.md = checklist)
```

- Les Aviateurs (HLM-IRP) dossier was sent via Bluefiles on 2026-12-30 (with
  Visale and `Impôts 2025.pdf`); a follow-up email went the same day asking to
  confirm receipt and whether Visale is enough. Audit passed; form dates
  09/02–01/09/2027 are intentional vs convention 15/02–13/08/2027.
  `VisaCertifie-….pdf` was an exact duplicate of `Visale.pdf`, not a visa; the
  kit keeps a single copy. Boursier = NON.
- Regenerate filled PDF after data changes:
  `uv run --with pymupdf python "C:\Documentos\Personal\Logement\_tools\fill_irp.py"`.
- **This repo is PUBLIC**: never copy the owner's name, address, phone, email,
  ID/visa numbers, Visale attestation or any dossier file into the repo,
  commit messages or public output. Keep personal data only in `Logement/`
  (private, outside git).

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
  - `crous.py` — CROUS search API (public, optional `CROUS_SESSION_COOKIE`;
    `check_crous_session()` verifies `/api/health`; see Source quirks).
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
  `--seed` (no-op notifier, writes state, no Telegram secrets needed),
  `--check-crous-session` (verifies `CROUS_SESSION_COOKIE`, alerts Telegram
  and exits 1 if expired; exits 0 with a warning if not configured), default
  real run exits 2 if Telegram secrets are missing.
- `config.py` — env-driven `Settings` (`BUDGET_MAX_EUR`, `STATE_FILE`,
  `CROUS_TOOL_ID`, `CROUS_SESSION_COOKIE`). Never log the cookie.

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
  On 2026-12-30: `/api/global/context` reports tool 48 with `isDseRequired:
  false`, `mechanism: "flow"`, end `2027-08-31`; `/api/health` returns
  `isUserLoggedIn`; `GET /tools/48/cart` is 401 without login. There was 1
  available item ≤ 620 EUR in the whole Versailles-academy bbox (Orsay
  colocation). If `CROUS_SESSION_COOKIE` is set, send it as the `Cookie`
  header on every request and raise `CrousSessionExpiredError` when
  `/api/health` says `isUserLoggedIn: false`. Never log it or commit it.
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
  `--seed`/`--dry-run` never hit the real network; session-check CLI tests
  monkeypatch `cli.check_crous_session` and `cli.TelegramNotifier`. CROUS
  cookie tests assert the `Cookie` header is sent and that an expired session
  raises before any search request.

## Operational constraints (non-negotiable)

- The dossier holds sensitive data (ID, RIB, convention de stage, garant
  documents). Never commit it; env vars or gitignored files only. The repo is
  public (free Actions): keep all dossier files in the private `Logement/`
  workspace outside git.
- Scraping: poll gently (cron is every 15 min in `.github/workflows/monitor.yml`),
  prefer JSON/public pages, do not add stealth/bot-bypass or paid scraping
  services. Losing an account loses the lead.
- `monitor.yml` uses repo secrets `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` and
  optional `CROUS_SESSION_COOKIE`, has `contents: write`, and commits
  `state/seen.json` back after each run. `crous-session.yml` runs daily with
  `contents: read` and no state commit. GitHub scheduled cron can be delayed
  during peak times. Keeping the repo public is fine for secrets; if made
  private on a free account, 15-min cron can exceed the ~2,000 monthly Actions
  minutes, so reduce frequency or stay public.
- Owner to-dos outside code: add `CROUS_SESSION_COOKIE` GitHub secret and run
  `crous-session` workflow once; DSE is blocked (not eligible for bourse sur
  critères sociaux), so use `trouverunlogement.lescrous.fr` without DSE
  (fil de l'eau) and ask CROUS Versailles about `hébergement temporaire` for
  the stage; create manual alerts on Mon Logement Étudiant and Lokaviz (Lokaviz
  was intermittently showing maintenance/closed on 2026-12-30).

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
