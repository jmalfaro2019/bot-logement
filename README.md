# Bot_logement

Monitor de plazas libres en residencias de estudiante y colocaciones cerca de
Vélizy-Villacoublay (stage en Dassault Systèmes). Cuando aparece una oferta nueva
dentro del presupuesto (≤ 620 €/mes) o se reabre una plaza, envía un aviso por
Telegram.

- **Fase 1 (actual):** monitorizar + avisar; el dossier se envía a mano.
- **Fase 2 (pendiente):** automatizar el envío del dossier por plataforma.

## Fuentes vigiladas

| Fuente | Qué cubre |
|---|---|
| `crous` | Residencias CROUS (API de `trouverunlogement.lescrous.fr`, caja suroeste de Île-de-France). Si existe el secreto `CROUS_SESSION_COOKIE`, envía la cookie de sesión y comprueba `isUserLoggedIn` antes de buscar. |
| `arpej` | Residencias ARPEJ de Vélizy-Villacoublay y Meudon (HTML público). |
| `mle` | Mon Logement Étudiant, Vélizy (disponibilidad declarada por gestores: HLM-IRP, AREF...). |
| `locservice` | Anuncios de habitaciones/colocación en Vélizy-Villacoublay. **Adaptador listo pero desactivado** (la web no respondía el 23-dic y su estado no se ha sembrado; actívalo en `sources/__init__.py` tras un `--seed` correcto). |
| `cohebergement` | Habitaciones en casa de particulares (Vélizy y alrededores). |

Lokaviz no se scrapea (su robots.txt prohíbe las búsquedas y requiere login
MesServices): crea allí una alerta manual. FJT ALFI tampoco está automatizado.

## Requisitos

- Python 3.11+
- [uv](https://docs.astral.sh/uv/)

## Puesta en marcha

```powershell
uv sync
Copy-Item .env.example .env   # rellena TELEGRAM_BOT_TOKEN y TELEGRAM_CHAT_ID
uv run bot-logement --dry-run                 # imprime avisos, no envía ni guarda estado
uv run bot-logement --seed                    # una vez: guarda lo actual sin enviar avisos
uv run --env-file .env bot-logement           # una pasada real
```

Cada ejecución es una sola pasada (pensada para cron). `--seed` evita el spam del
primer arranque (marca las ofertas ya disponibles como avisadas); después, una
plaza que desaparece y vuelve a abrirse avisa como "Plaza libre de nuevo". El
estado se guarda en `state/seen.json`.

### Sesión CROUS (opcional)

La oferta que ve `trouverunlogement.lescrous.fr` depende del perfil. Para usar
una sesión ya iniciada por ti (nunca login automático contra el SSO del Estado):

1. Inicia sesión en `https://trouverunlogement.lescrous.fr` con tu cuenta
   MesServicesÉtudiant.
2. Abre las herramientas de desarrollo del navegador (F12) → Network, recarga la
   página y elige una petición a `trouverunlogement.lescrous.fr`.
3. Copia el valor completo de la cabecera de petición `Cookie`.
4. Guárdalo como secreto `CROUS_SESSION_COOKIE` en GitHub → Settings → Secrets
   and variables → Actions. Nunca lo pegues en un chat, en el código ni en un
   commit; no lo pongas en `.env` si compartes el equipo.
5. Lanza `Workflow → crous-session → Run workflow` para comprobarlo. Si la
   cookie es válida, `monitor.yml` la usará en cada pasada; si caduca, la fuente
   CROUS se pausa sin tocar su estado, el workflow `crous-session` (diario)
   avisa por Telegram y falla la ejecución hasta que la renueves.

Sin `CROUS_SESSION_COOKIE`, el bot sigue funcionando con la vista pública.

## Desarrollo

```powershell
uv run ruff check .
uv run ruff format --check .
uv run pytest -q
uv run pytest tests/test_monitor.py::test_new_eligible_listing_is_alerted_and_persisted -q
```

Los tests no usan red: fixtures recortadas en `tests/fixtures/` y
`httpx.MockTransport` en los adaptadores.

## Añadir una fuente

1. Inspecciona la web objetivo (preferible API/JSON a HTML; ver `AGENTS.md`).
2. Crea `src/bot_logement/sources/<nombre>.py` con una clase `name` + `fetch() -> list[Listing]`.
3. Regístrala en `build_sources` en `src/bot_logement/sources/__init__.py`.
4. Añade tests offline con fixtures en `tests/fixtures/`.

## Despliegue (GitHub Actions)

- Sube el repo a GitHub y añade los secretos `TELEGRAM_BOT_TOKEN`,
  `TELEGRAM_CHAT_ID` y, si quieres sesión CROUS autenticada,
  `CROUS_SESSION_COOKIE` en Settings → Secrets → Actions.
- Ejecuta `uv run bot-logement --seed` antes de activar el cron y commitea
  `state/seen.json` para no recibir decenas de avisos del stock existente.
- `.github/workflows/monitor.yml` sondea cada 15 minutos y hace commit de
  `state/seen.json`. `.github/workflows/crous-session.yml` comprueba cada día la
  cookie CROUS y avisa por Telegram si caducó. `.github/workflows/ci.yml` ejecuta
  ruff + pytest.
- Nota: los cron programados de GitHub Actions pueden retrasarse en horas punta.
- Privacidad: los secretos de GitHub no se muestran aunque el repo sea público.
  Si pasas el repo a privado en una cuenta gratuita, recuerda que Actions tiene
  ~2.000 minutos/mes y un cron cada 15 minutos puede superarlos; en ese caso
  mantén el repo público o baja la frecuencia del cron.
