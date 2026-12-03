# Fantasy rankings site

Static fantasy football (full PPR) and basketball (points) site. `update.py` scrapes rankings from several sources, averages each player's position rank, and writes self-contained HTML pages into `site/`. `README.md` is the detailed user-facing spec of every feature; keep it in sync when behavior changes (almost every commit touches it).

## Layout

- `update.py`: entry point. Builds both sports; `--sport football|basketball`, `--demo` (fake data, `site/demo*.html`), `--week`, `--season`, `--espn-login`.
- `rankings/sources.py`: one adapter per ranking source plus `source_registry`. If a source breaks, fix only its adapter here.
- `rankings/aggregate.py`: rank averaging, `ALIASES` (name mismatches), `LIMITS` (players per position).
- `rankings/template.html`: the whole front end (HTML/CSS/JS, ~6k lines): tabs, My league, trade assistant, Market, games, live slate. Most feature work happens here.
- `rankings/nba/`: basketball build (`build.py`, `run.py`, `demo.py`).
- Other modules: `players.py` (bios, injuries, `chance_to_play`), `history.py` (past-season game logs), `leagues.py` (ESPN private leagues), `market.py` (daily value history), `picks.py` (draft pick values), `slate.py`, `depth.py`, `espn_login.py`.
- `data/` (caches, market history) and `site/` (output) are gitignored and rebuilt. `leagues.json` holds ESPN login cookies: never commit or print it.

## Commands

```
python3 update.py                      # live build, ~1-2 min with warm cache
python3 update.py --demo               # offline fake data
python3 -m unittest discover -s tests -t .
```

Local Python is Apple's 3.9 (LibreSSL), so `_get_text` falls back to system `curl` for TLS 1.3 hosts. Keep code 3.9-compatible. Only dependency: `requests`.

Each run prints `ok`/`FAIL` per source. A failed source is skipped and noted in the page footer; the build still publishes.

## Deployment

- Live at https://gotaylor07.github.io/fantasy-rankings/ (football is `index.html`, plus `basketball.html`). Repo: `gotaylor07/fantasy-rankings`, branch `main`.
- `.github/workflows/update-site.yml` rebuilds daily (two UTC crons, one skipped, targeting 11 am Eastern) and deploys via GitHub Pages actions. `data/` persists through the Actions cache. `update.py` failures are swallowed (`|| echo ::warning`), so a green run can still have a FAIL line: check the log.
- Private ESPN leagues come from the `LEAGUES_JSON` repo secret.

## Known state (as of 2026-12-02)

- KeepTradeCut adapter is broken: the dynasty page no longer embeds players (`ktc-players` / `playersArray`); it loads them client-side from `/dynasty-rankings/player-pool?v=<playersVersion>`. The fix is pending the user's OK to use that endpoint.
- Not an installable web app yet (no manifest or service worker).
- Yahoo leagues were added then removed (3d3b9ec); the Claude-API trade assistant was replaced by an in-page one (8422c65). Don't reintroduce either without asking.
