# Fantasy rankings site

Static fantasy football (full PPR) and basketball (points) site. `update.py` scrapes rankings from several sources, averages each player's position rank, and writes self-contained HTML pages into `site/`. `README.md` is the detailed user-facing spec of every feature; keep it in sync when behavior changes (almost every commit touches it).

## Layout

- `update.py`: entry point. Builds both sports; `--sport football|basketball`, `--demo` (fake data, `site/demo*.html`), `--week`, `--season`, `--espn-login`.
- `rankings/sources.py`: one adapter per ranking source plus `source_registry`. If a source breaks, fix only its adapter here.
- `rankings/aggregate.py`: rank averaging, `ALIASES` (name mismatches), `LIMITS` (players per position).
- `rankings/template.html`: the whole front end (HTML/CSS/JS, ~6k lines): tabs, My league, trade assistant, Market, games, live slate. Most feature work happens here.
- `rankings/scoring.js`: pure functions put into the page as `Scoring` (league scoring, points per ESPN play, bench strength), tested by `tests/scoring.test.js` in Node.
- `rankings/weekly.py`: rank going into each week (`<page>.weeks.js`, the popup's rank graph). The user wants the ranking before each week's games, not the weekly finish. Football: FantasyPros' past weeks (`?week=N`); finished weeks are kept in `data/cache/week_ranks/`.
- `rankings/static/`: installable-web-app files copied into `site/` by `site.render` (`sw.js`, icons). Icons are drawn by `make_icons.py` (pure Python; rerun after design changes). Each page also gets `<page>.webmanifest`.
- `mac/`: the Mac Dock app, a native window (WKWebView) around the live site. `install.sh` builds, signs and installs it into `~/Applications` and adds it to the Dock. `widget/` is its Matchup widget: `main.swift` injects a script that reads the page's `leagueCtx`, `curWeek`, `weekMatchup` and `playoffStatus` (keep those names working) and saves the last league to an app group (`shared.swift`); `widget/scores.swift` fetches Sleeper/ESPN scores itself, following the page's rules.
- `rankings/claude/`: the site's own football rankings ("Claude rankings" tab, `D.claude`). `db.py` stores raw box scores since 2012 in `data/claude/db/` (Sleeper weekly stats, box-score fields only); `features.py` builds pre-game features; `model.py` is a pure-Python ridge regression; `dynasty.py` projects five seasons; `build.py` makes the week/ROS/dynasty boards, the blind backtest and the Claude-vs-consensus tracker (`data/claude/boards/`). QBs: `QBSituation` in `build.py` picks each team's expected starter week by week (injury returns) and next season; `QB_EFFECT` scales RB/WR/TE projections by QB quality, and dynasty production is stored QB-neutral (`dynasty.qb_factor`). Dynasty uses one pooled model across 1–4 year horizons; the user wants young elite players' paths to follow history (no compounding regression). Aging comes from learned per-position age curves (`dynasty.age_curves`, delta method) fed to the model as inputs alongside plain age terms; curve-only and a games-by-age table were tested and rejected (`three.py`-style 2017–2021 backtests of four-season points). RBs get current-role inputs (last-4-game snap/touch share, role_ppg = efficiency x current snaps; RB-only, backtested). Win-now premium (`dynasty.win_now_premium`, bolt icon, +35% for top-8 in the latest ranked season and 2 of the last 3, or top 3 with a new team, age <= 30; the user wants Lamb and Walker treated as win-now) and displaced-RB reduction (`dynasty.backup_factor`: snaps down, healthy teammate with more touches; when that teammate missed games and is back, role with him vs without him; both it and the injury check also count this week's games already played, via `db.played_this_week`, which is not stored in the database) are user-requested valuation rules. One-off injuries are ignored in dynasty games projections (`dynasty.injury_history`; 2+ short seasons in 3 = injury-prone, kept): the user does not want one injury to lower value. Even multi-season ppg weighting was tested and rejected. Dynasty value adds seasons 6-8 (`dynasty.tail_points`, age curve + games trend) so youth counts; the user wants young good players above older ones with similar scoring (e.g. Caleb above Goff). Starts-per-game-played was tested for QBs and was worse than starts-per-team-game, so missed games still count. Rising stars (`dynasty.rising_premium`: first-round pick, 26 or younger at season start, top-8 season in the last three, top 5 TE, last two ranked seasons averaging top 12) get the same premium; the user wants young proven QBs like Caleb Williams and Jayden Daniels valued higher. Dynasty value includes a star premium (`dynasty.star_premium`: +20% for a top-3 season in the last three, full through 28 and gone by 32 (user wants young stars valued higher; Dak at 33 is not a star). Draft pedigree (`dynasty.draft_curve`/`pedigree_weight`, nflverse draft data via `db.draft_picks`) lifts young drafted players toward their slot's history, weight 17/(17+games), lift-only; the user wants dynasty closer to consensus for high picks (Dart above Daniel Jones, Mendoza high). QB games model has `starts` (share of team games started); ★ on the board), a deliberate valuation choice the user asked for, not a backtested prediction. Fixes tried and rejected (Dec 2026): young-starter games terms, one-injury vs repeated-injury split, extra peak weight after dips: history showed injured/dipped players score less than projected. Weekly self-tuning lives in `tuning.py` (settings per position in `data/claude/tuning.json`; change rule: +0.005 mean and 3 of 4 seasons; `CLAUDE_TUNE=0` skips it). The user wants steady learning, not reactions to single games. Every model change must be validated with a rolling backtest (predict 2023–2026, each trained only on earlier seasons) and kept only if it helps; the user explicitly wants no unproven projection swings. Home/away comes from `db.schedule`; per-position opponent measures are `features.OPPONENT`. Must never use other sites' rankings, projections or values as inputs: the user wants this to become the site's only rankings and possibly a paid product. Consensus ranks appear only as a comparison column.
  Next man up (`features.Index.opening`, inputs `open1`–`open3`, RB only, backtested 4/4 seasons): touches left by missing backs go to the next in line by usage; depth chart only breaks near-ties (`NEAR_TIE`). The user wants backups who inherit the job to rise right away.
- `rankings/nba/`: basketball build (`build.py`, `run.py`, `demo.py`).
- `rankings/news.py`: players leaving football, read from ESPN headlines (`Retiring` = reported, dynasty x0.1; `Retired` = confirmed, off every Claude board). Deliberately strict patterns; remembered in `data/player_news.json`, overridden by `player_status.json`. The user asked for it.
- Other modules: `players.py` (bios, injuries, `chance_to_play`), `history.py` (past-season game logs), `leagues.py` (ESPN private leagues), `market.py` (daily value history), `picks.py` (draft pick values), `slate.py`, `depth.py`, `espn_login.py`.
- `data/` (caches, market history) and `site/` (output) are gitignored and rebuilt. `leagues.json` holds ESPN login cookies: never commit or print it.

## Commands

```
python3 update.py                      # live build, ~1-2 min with warm cache
python3 update.py --demo               # offline fake data
python3 -m unittest discover -s tests -t .
```

Local Python is Apple's 3.9 (LibreSSL, no TLS 1.3). Keep code 3.9-compatible. Only dependency: `requests`.

Each run prints `ok`/`FAIL` per source. A failed source is skipped and noted in the page footer; the build still publishes.

## Deployment

- Live at https://gotaylor07.github.io/fantasy-rankings/ (football is `index.html`, plus `basketball.html`). Repo: `gotaylor07/fantasy-rankings`, branch `main`.
- `.github/workflows/update-site.yml` rebuilds daily (two UTC crons, one skipped, targeting 11 am Eastern) and deploys via GitHub Pages actions. `data/` persists through the Actions cache. `update.py` failures are swallowed (`|| echo ::warning`), so a green run can still have a FAIL line: check the log.
- Private ESPN leagues come from the `LEAGUES_JSON` repo secret.

## Known state (as of 2026-12-02)

- KeepTradeCut was removed as a source (Dec 2026): its page stopped embedding player data and its player-pool endpoint returns 403 to scripts. Don't re-add it by mimicking a browser.
- Installable web app (Dec 2026): network-first service worker, offline falls back to the last copy. Bump `CACHE` in `sw.js` if its caching changes.
- Yahoo leagues were added then removed (3d3b9ec); the Claude-API trade assistant was replaced by an in-page one (8422c65). Don't reintroduce either without asking.
