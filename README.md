# Fantasy rankings: football (full PPR) and basketball (points)

Two pages with the same features. The logo at the top left shows the page's sport (a football or a basketball) and switches to the other one: `site/index.html` for football and `site/basketball.html` for basketball. `update.py` builds both (`--sport football` or `--sport basketball` builds one).

Pulls rankings from several sites, averages each player's position rank, and builds a single HTML page with two tabs:

- **Player rankings**: **Upcoming week**, **Rest of season**, and **Dynasty**, each split by QB / RB / WR / TE, plus K and D/ST on the week and rest-of-season boards. Click any player for their profile (photo, bio, age, height, weight, this season's position finish, next opponent, and the share of ESPN leagues that roster them) and game logs: this season plus a tab for every past season back to 2009, with PPR points, snap share, targets, carries and the rest of the box score, week by week.
- **My league**: connect a Sleeper or ESPN league. **Overview** has power rankings, every team's league rank at each position, and projected finishing records with playoff odds. **Matchup** shows both lineups with each player's opponent that week. **Lineup** suggests your best lineup for the upcoming week. **Trades** shows your position needs, suggested trades, and a trade analyzer. **Waivers** suggests pickups (with who to drop) and lists the best available players at each position.
- **Layout**: the logo (sport switch), refresh and settings sit on one row at the top. The main sections (Rankings, Slate, League, Market, Games, Claude) are a tab bar fixed to the bottom of the screen, like a phone app; each section's own tabs (for example Week, Rest of season, Dynasty, Live leaders) are at the top on one row, with positions under them. On phones, ranking tables fit the screen without sideways scrolling: source names shorten to initials (FP, FC), and long notes move under the player's name.
- **Refresh**: the button to the left of the settings gear reloads the whole site, fetching the page and its data past the browser cache so the latest daily update shows.
- **Market**: player trade values over time, like a stock chart. **My team** opens on the player on your roster whose value moved most this week (green if up, red if down, with a ▲/▼), with the rest of your roster listed by size of move; click anyone to see their chart, with 1W/1M/3M/All ranges and a hover tooltip. **Whole market** lists the biggest movers across every player (all, rising or falling) over the range picked above the chart (1W, 1M, 3M, All); two filter buttons narrow it: **Value 1,000+** (players worth at least 1,000) and **Moved 500+** (value moved 500+ points, up or down, in that range); with both on, a player must pass both (change `MK_BIG_VALUE` / `MK_BIG_MOVE` in the template). The search box finds anyone. It follows the same league and team pickers as My league (changing one changes the other). Football uses FantasyCalc's redraft and dynasty trade values: a Sleeper dynasty league starts on Dynasty, anything else on Redraft, and whichever you pick is remembered for that league; basketball has no trade market, so its value comes from the consensus rest-of-season ranking. No source publishes a cheap daily history, so the site records one value per player each day: the history is kept in `data/` and published next to the page as `<page>.market.js`, and read back from the live site if `data/` is ever lost. Football charts start with one earlier point from FantasyCalc's 30-day trend; until a week has been recorded, the change shown is over what there is (labelled, e.g. "past 30 days").

## Run it

Needs Python 3.9+.

```
pip install -r requirements.txt
python3 update.py --demo     # fake players: site/demo.html and site/demo-basketball.html
python3 update.py            # live data: site/index.html and site/basketball.html
```

Open `site/index.html` in your browser, no server needed. Past seasons' game logs are in `site/index.history.js` next to it (keep the two together); the page loads that file the first time you open a player.

The first live run downloads every past season since 2009 (about 300 requests, a few minutes). Finished seasons never change, so they're cached in `data/cache/history/` and later runs skip them.

Options: `--week 9` overrides the detected upcoming week, `--season 2026` overrides the season.

## Sources

| Ranking | Sources |
| --- | --- |
| Upcoming week | FantasyPros (expert consensus), including K and D/ST |
| Rest of season | FantasyPros ROS, FantasyCalc (redraft values). K and D/ST from FantasyPros |
| Dynasty | FantasyCalc, FantasyPros dynasty |

The **Live leaders** tab next to Dynasty ranks this week's actual fantasy scorers at each position (football full PPR; basketball ESPN standard points, summed over the week's games), live from Sleeper's weekly stats; it refreshes every minute while games are on, and players in a game right now are highlighted.

How the average works: each source is converted to a rank within each position, then a player's ranks are averaged across the sources that list them. A player needs to appear in at least two sources. If a source fails during a run, the others still publish and the page notes which one was missing. If every source fails for a ranking, the previous good board stays up.

## Basketball

Everything on the football page works the same way on the basketball page; these are the differences.

- **Scoring is fantasy points.** The rankings use ESPN's standard points scoring (PTS 1, 3PM 1, FGM 2, FGA −1, FTM 1, FTA −1, REB 1, AST 2, STL 4, BLK 4, TO −2). On **My league**, every projection and box score is re-scored with that league's own settings, read from Sleeper or ESPN.
- **Rankings** have an Overall board plus PG / SG / SF / PF / C. Players are listed at every position they're eligible for.

  | Board | Sources |
  | --- | --- |
  | This week | Sleeper (projected points for each remaining game this week, so more games rank higher), Recent form (points per game over the last 14 days × games left this week) |
  | Rest of season | Sleeper (every remaining game's projection), Season pace (points per game so far × games left), FantasyPros ROS |
  | Dynasty | FantasyPros dynasty, Sleeper dynasty draft position |

  FantasyPros' NBA rankings are built for category leagues, so they're one voice among the points-based sources.
- **Lineups are daily.** A week's score is the best lineup each day among players whose team plays that day. The league's **This week** tab shows the rest of the week day by day: who to start, and who to sit on days with more players than spots.
- **Roster value** (trades, waivers, position strengths) is points per week over the next four weeks of games, so a player whose team plays more is worth more. **G/F/UTIL** is the flex row in position strengths.
- **Injuries** use ESPN's NBA report. Chance to play is estimated from the status (Day-To-Day 55%, Questionable 50%, Doubtful 15%, Probable 90%) and adjusted by phrases in the latest note ("expected to play", "ruled out", "game-time decision"). Tune it in `chance_to_play` in `rankings/nba/build.py`.
- **Past seasons** go back to 2017-18, one file per season (`site/basketball.2025.js` and so on) that loads when you click its tab. The first run downloads them all (a couple of minutes); they're cached in `data/cache/nba_history/`.
- **Seasons** are named by the year they start (2026 = 2026-27), as Sleeper does; ESPN uses the ending year, which `update.py` handles.
- **Leagues:** Sleeper and public ESPN basketball leagues connect from the page, as football does. `--espn-login` finds your ESPN basketball leagues too; in `leagues.json`, a basketball league has `"sport": "basketball"`.
- **Things to know:** Sleeper has no ESPN ids for NBA players, so ESPN rosters are matched by name. ESPN scores basketball by day, and the build maps those days to dates; if that lookup fails, ESPN basketball leagues can't line up their weeks and say so.

## Update every Tuesday

Run `update.py` on a schedule. For football, Tuesday evening is a good time: Monday night's game is done, and most sites have refreshed their weekly numbers by then. During the NBA season, run it every morning instead, since basketball lineups, injuries and projections change daily (football just gets refreshed more often, which is harmless).

macOS or Linux (cron), every Tuesday at 6:00 pm:

```
crontab -e
0 18 * * 2 cd /full/path/to/fantasy-rankings && /usr/bin/python3 update.py >> data/update.log 2>&1
# or, during basketball season, every morning at 8:00:
0 8 * * * cd /full/path/to/fantasy-rankings && /usr/bin/python3 update.py >> data/update.log 2>&1
```

Windows: Task Scheduler, weekly on Tuesday, action `python`, arguments `update.py`, start in the project folder. The computer has to be on (or wake) at that time.

## Weekly slate

The **Weekly slate** tab lists every game this week (football: the NFL week; basketball: Monday to Sunday, with a tab per day) with team records, TV, and the pre-game spread, over/under and moneylines. Lines are saved by `update.py` because ESPN removes them from its scoreboard once a game starts, so they reflect the last daily build.

Scores update live from ESPN's public scoreboard: every 20 seconds while any game is in progress, every 5 minutes otherwise, and only while the page is open and visible. Live football games also show down and distance, possession, the last play and ESPN's live win chance. The banner on top cycles through big plays (football: touchdowns, turnovers and gains of 20+ yards, from each game's play-by-play) or player highs (basketball: each team's top performer).

**Fantasy points in box scores:** football box scores start with a Fantasy points table ranking every player's full-PPR points (passing, rushing, receiving, lost fumbles, and kickers' points), with how they got them; basketball box scores add an FPTS column (ESPN standard points) and a team total. Both update with the live box score.

**Weeks:** the slate opens on the current week; the ‹ › arrows step to past weeks (final scores) and upcoming ones. A football week runs Tuesday to Monday, so the site moves to the next week on Tuesday morning, after Monday night's game. Dates are worked out in US Eastern time, since GitHub's servers run on UTC.

**Team schedules:** click a team's name on a game card or in a game window for its whole season: results with W/L and scores for games played, date, time and TV for the rest, with any game opening its plays and box score. Football teams also have a **Depth chart** tab (offense, defense and special teams from ESPN, with injury tags; saved by each daily build because ESPN's depth-chart feed can't be read by other sites). Basketball teams have a **Starters** tab: the starting five from tonight's game once it's under way, otherwise the last game, with each starter's line and who came off the bench.

**Game view:** click any game (or a highlight in the banner) to follow it. **Live plays** is a play-by-play feed, newest on top: new plays slide in above the old ones and nothing is removed, so you can scroll back through the whole game. If you've scrolled down, your place is kept and a "new plays" button takes you back up. Football groups plays into drives with a card for each drive's result, and scoring plays, turnovers and gains of 20+ yards stand out. **Box score** has each team's player stats (football: passing, rushing, receiving and more; basketball: starters and bench), with players on this site linked to their profiles. A live game refreshes every 10 seconds while its window is open.

**Live fantasy matchups:** once the week's games start, **My league** refreshes your league's scores every minute (Sleeper and public ESPN leagues; private ESPN leagues and the demo league can't be refreshed from the page). Players whose real game is on right now are highlighted in the Matchup tab, and a player's popup shows his fantasy points so far in a live game (refreshing every 30 seconds). The Matchup tab then shows the lineups each manager actually set, each starter's live points and game status, and win chances recomputed from the points already scored plus each starter's projection scaled by how much of his game is left.

ESPN's servers turn away automated browsers (headless Chrome), so automated tests of the live features need a normal browser user agent; real visitors aren't affected.

## Connecting a league

On the **My league** tab:

- **Sleeper**: enter your username. Sleeper's API is public, so no password is needed. All of your leagues for the season appear in the league picker.
- **ESPN, public league**: paste your league ID, or the league URL (the number after `leagueId=`).
- **ESPN, private league**: run `python3 update.py --espn-login`. A browser window opens on ESPN; sign in there as you normally would (captchas and email codes work). The script then lists your ESPN football leagues, adds the ones you pick to `leagues.json`, and runs the usual update so they appear on the page. Your password only ever goes into ESPN's own page; what's saved is the two login cookies ESPN uses (`espn_s2` and `SWID`). When ESPN signs you out (every few months, or if the league stops loading with "ESPN refused access"), run `--espn-login` again to refresh them. Keep `leagues.json` private: those cookies work like your ESPN login. They're never written into the page, but the league data is, so don't post `site/index.html` publicly.

  Needs Playwright once: `python3 -m pip install --user playwright && python3 -m playwright install chromium`. You can still fill in `leagues.json` by hand instead (copy `leagues.example.json`, cookies from DevTools → Application → Cookies on espn.com).

Connected leagues are remembered in your browser (local storage), not in any file.

How the league numbers work:

- **Suggested lineup**: once the week's games start, each player counts the points he has already scored plus the projection for what's left of his game, and players whose game has started are locked in place (a locked starter stays in his slot; a locked bench player can't be moved in), as in your league's app. Before then: the highest-projected legal lineup for the upcoming week from Sleeper's full-PPR projections. Players on bye, Out, Doubtful or on IR are skipped. Rows that differ from your current lineup are highlighted.
- **Projected finishing records**: every remaining regular-season matchup is simulated 5,000 times, using each team's best projected lineup for that week (so bye weeks count). Projections are scaled to your league's scoring using points scored so far, and week-to-week randomness comes from how much scores have actually varied in your league.
- **Roster value**: trades, pickups and position strengths all use one number: a roster's average weekly points from its best lineup, from the upcoming week through Week 17 (so fantasy playoffs count, and bye weeks count as zero). A player is worth what he adds to that, which is how position need comes in: a third good RB adds little if only two RBs can start. Position strengths count only each position's own slots, with FLEX as its own row, so a trade only moves the positions it touches.
- **Suggested trades**: every one-for-one and two-for-one swap with every team is scored, and only trades that raise your number *and* don't lower theirs are shown, so the other team has a reason to say yes. If a trade leaves a team over its roster size, its lowest-value player is assumed dropped.
- **Trade analyzer**: tick players on each side to see both teams' position strengths before and after, both teams' starting lineups before and after the trade (slot by slot, changes highlighted, with who drops out), and the whole league's power rankings and playoff odds after. The before and after simulations use the same random draws, so differences come from the trade, not luck.
- **Trade assistant**: a chat at the top of the Trades tab. It runs entirely in the page (no AI service, no key, no cost) by recognising the kind of request and the teams, players and positions named, then answering from the page's own numbers. It handles trades for a player ("how can I get X?", "fleece Team Y for X"), position upgrades ("improve my QB", "better RB from Team Y"), selling ("who should I sell?", "what can I get for X?", or "what can I get for X? I want a WR and an RB" for two players back), questions about your team, another team, a player or the league, this week's lineup and matchup, and pickups. It never suggests a trade that makes your team worse (this season's points, and long-term value in dynasty leagues) or one the other side would obviously refuse. Football trades follow how managers actually trade: mostly RBs and WRs for each other; tight ends only when you ask about TE; QBs only when you need one, as your QB plus a player for theirs plus a player, unless he is a top-3 QB; never kickers or defenses. Whether the other side would accept is judged by how the deal looks to them on the consensus rest-of-season rankings (dynasty market values in dynasty leagues): value falls off steeply with rank, so stars are worth more than their points (people overpay for them, so two good starters for a star is realistic), backups next to nothing as sweeteners, RB5 and WR5 about the same, and one-QB leagues discount QBs. A straight swap at one position never gets you a player ranked more than two spots higher. Searches include two-for-two deals (depth at one position for a starter at another). Nobody gives up the better player on both ends, so in a two-for-two the other side must clearly win one of the pairs (matched by position), and when one player goes for two, the one must be the best player in the deal. Just asking for "trade ideas" targets your weakest position. Also, and asking to improve a position only returns trades that actually improve it. A search shows the best deal with each team, filled out to about eight ideas; "more" shows the next ones, and "focus on [team]" shows up to six with that team. "Fleece" style aims for the most value the other team might still accept. Every trade it suggests shows up as a card that opens in the analyzer. Players can be named in full, by first or last name ("Jaxon", "Gibbs") or by initials ("JSN", "CMC"); if a short name fits several players it asks which one. Typing "help" lists what it understands.
- **Draft picks**: in Sleeper dynasty leagues the analyzer lists each team's picks for the next three drafts, using the league's real traded picks. Other leagues can turn on **Include draft picks**, but ESPN doesn't share traded picks, so every team shows its own. The verdict then goes by dynasty trade value, with this season's points as a second line, and it suggests a pick that would even up a lopsided deal. Football values come from FantasyCalc (top player = 10,000, curved so two mid assets don't equal a star). No market prices basketball picks, so those values are the site's own estimates: tune them with `PICK_RANK`, `YEAR_DISCOUNT` and `RANK_DECAY` in `rankings/picks.py`. Next year's pick is early, mid or late by the original team's projected finish; later years count as mid.
- **Waivers**: available means not on any roster in the league. Each player's upcoming opponent is listed. Suggested pickups test each top free agent against every possible drop on your roster. A kicker or D/ST is only ever suggested in place of another kicker or D/ST, never a skill player.
- **Best-lineup win chances**: in football, this week's matchup also shows each team's chance to win if both teams set their best lineup from here, with the projected score that gives. Players whose game has started are locked, as in your league's app: a starter stays in his slot and a bench player can't come in, so only players who haven't played yet can be moved.
- **Matchup**: the ‹ › arrows step through this week and every remaining regular-season week. Future weeks use each team's best projected lineup; the current football week uses the lineups the managers have actually set, re-read about once a minute while the tab is open, so lineup changes show up on their own (Sleeper and public ESPN leagues). You and that week's opponent side by side: each team's best projected lineup, projected scores and your chance of winning. The chance comes from the gap between the two projections and how much weekly scores have varied in your league. In basketball, a week already under way keeps the points scored so far and only the remaining days are uncertain. The same matchup sits at the top of Overview.
- **Team rosters**: click any team name (power rankings, position strengths, projected records, matchups) for its record, power rank, playoff odds, this week's opponent, position ranks and full roster, with a button to start a trade with that team.
- **Power rankings**: a 0–100 score that blends all-play record and win-loss record with projected rest-of-season roster strength. Results get more weight as the season goes on, up to 60% after six games.

## Games: Blind Rank

The **Games** tab on both pages. Pick a position and a board (this week, rest of season or dynasty), and five players from the top of that board arrive one at a time; place each in a 1–5 ladder before you see the next. Every pair you put in the wrong order costs the gap between their real ranks, so swapping #9 and #10 costs 1 while putting #20 above #10 costs 10. The score is 100% minus your cost as a share of the worst possible order (fully reversed = 0%). Only a perfect order scores 100% (any mistake caps it at 99%) and only a fully reversed one scores 0%. Cards show age, team and injury status, but no stats. Best scores are remembered per position in your browser. Keys 1–5 place the current player.

## Games: Draft

Draft a standard starting lineup, one pick a round: 9 in football (QB, 2 RB, 2 WR, TE, FLEX, K, D/ST) and 10 in basketball (PG, SG, SF, PF, C, G, F, 3 UTIL, ESPN's default). Each round offers five players from the tier you'd be picking in during a 12-team snake draft: round 1 from about the top 30, round 2 from about picks 13–42, and so on, with everyone ranked above the tier treated as taken by other teams. That keeps the five close in value, so there's rarely an obvious pick. You get one respin per draft to swap a round's five for a new set from the same tier. A pick goes into the most specific open spot (a RB fills a RB spot before the FLEX), and a position stops appearing once no open spot can take it. Overall order is the basketball rest-of-season overall board; in football, where there's no overall board, players are ordered by projected points above a typical starter at their position.

The power score compares your lineup's projected points per week with the best and worst lineups you could have built from the sets you picked from (one player per round): 100 is the best possible team from those choices, 0 the worst.

## Games: Who's That?

Five players, one at a time, drawn from the top 150 on the rest-of-season board (football skips kickers and defenses; players with no college on file are left out). You see the face, position and team, and answer three questions: name and college (both boxes suggest matches as you type: "cle" shows Clemson; arrow keys and Enter pick one) and decade drafted (a dropdown). Each player's answers are revealed before the next. The score is correct answers out of 15. "Decade drafted" is the decade of the player's rookie season, worked out from Sleeper's years of experience: the draft year for drafted players, the year an undrafted player entered the league.

## Claude rankings

The **Claude rankings** tab (football) is the site's own board: **Week**, **Rest of season** and **Dynasty**, by position, built only from raw numbers. No other site's rankings, projections or trade values go into it. Click any player for the same profile and game logs as everywhere else.

- **Its own database.** Every NFL box score since 2012 (the first season with snap counts), one row per player per game: team, opponent, snaps, passing, rushing and receiving (attempts, targets, air yards, red-zone chances, touchdowns), kicking and defense. Points are worked out from those numbers with full-PPR scoring. Finished seasons are stored once in `data/claude/db/`; this season's weeks are added as they're played. The numbers come from Sleeper's public weekly stats feed (box scores only; its rankings and projections are never stored), ages from Sleeper's player file, and injuries and betting lines from ESPN.
- **Week:** players more likely than not to play are ranked on their projection if they play (lineups get set once their status is known), with the chance shown; players who probably won't are ranked on expected points. A model learned from about 100,000 past games predicts each player's points from what came before each game: recent points (recent games count more), snap share, target, carry and air-yard shares, red-zone chances, his team's scoring, how many points the opponent allows to the position, and age. This week's betting lines replace the team-scoring estimate with what Vegas expects the team to score. Points are scaled by the chance he plays (from ESPN's injury report). **Likely range** is the middle half of how past projections like it turned out. **Why** lists the numbers behind it.
- **Rest of season:** every remaining game through Week 17 against its opponent, home or away, with the QB expected to start that week, times the chance he plays: the injury report and expected return date for now, his last three seasons' availability (the share of games he played) after that. **Weeks 15–17** is the same projection for most leagues' fantasy playoffs, shown separately so the ranking itself isn't reweighted.
- **Schedule effects are only kept where history backs them.** Every change is tested by predicting 2023, 2024, 2025 and 2026 with models trained only on earlier seasons (`backtest` in `build.py` shows the current season on the Accuracy view).
  - *Home or away* (from Sleeper's schedule feed): since 2012 players scored more at home than away relative to their own average: QBs and RBs about 7%, kickers 7%, defenses 10%, WRs and TEs 2–3%. Adding it improved weekly accuracy at most positions.
  - *Opponent:* for QBs, RBs, WRs and TEs, "points allowed to the position" predicted no better than ignoring the opponent; the defense's overall points allowed over its last 16 games is steadier and did slightly better, so that's what they use. Kickers use both; defenses use the points the opponent's offense has given up to defenses. Each position's choice is in `OPPONENT` in `features.py`.
  - Together these raised average weekly rank accuracy over 2023–2026 from 0.280 to 0.288 and were best or tied at every position. They move projections a few percent, not wholesale.
- **Quarterbacks:** every team-game's starting QB is rated by adjusted yards per attempt (yards + 20 per TD − 45 per interception) over his last 32 games, pulled toward the level of an unproven QB (about 1 yard per attempt below league average, which is how backups and rookies have actually played). History says a player's scoring moves with his QB: the same player in the same season with two different starters scored about 5% (WR), 9% (TE) and 2% (RB) more per yard of QB quality, and right after a QB change receivers scored 90% of their usual with a QB one yard worse and about 78% with one two yards worse. The site uses 7.5% (WR), 8% (TE) and 4% (RB) per yard (`QB_EFFECT` in `rankings/claude/build.py`), capped at ±25%. Each team's expected starter is its opening-day QB unless he was benched or traded; if he's hurt, the better of him and the current starter, back from his expected return date. A QB on IR with no return date who hasn't played in four team games is out for the season. A QB only gets projected points in weeks he's expected to start.
- **Dynasty:** expected points over the next five seasons, later seasons counting for less. Production is measured with the QB's effect taken out (what he'd score with an average QB), so a receiver stuck with backups isn't marked down for it, and the QB he's expected to have next season is put back in (fading toward average in later seasons, since QBs change). One model per position, trained on what players actually scored one to four seasons later (with the years ahead and his age then as inputs), predicts points per game; another predicts the share of games played. Its inputs are this season, last season and the best of the last three, how close that is to an elite season (top 12 at the position, top 6 at TE), usage, age, experience and injury history. Fitting the real multi-year outcomes, rather than repeating a one-year projection, matters: since 2012 elite QBs and WRs aged 25 or younger kept about 93% of their scoring a year later and 87–96% three years out, while running backs fell to about 75% within three years. The model's paths for young elite players follow that. **★ Star premium:** a player with a top-3 season at his position (points per game, QB effect removed; 8+ games, or 6+ this season) in the last three years gets +20% dynasty value, shown as a ★ next to his name (hover it for the details). It's for the elite years ahead, so it's full through age 28 and fades to nothing by 32 at every position: since 2012, players with a top-3 season at 28 or younger went on to about 1.3–2.2 more top-5 seasons in the next five, and older ones far fewer (QBs 32+: 1.2, against 2.2 for 25 and under). Unlike everything else on the board this is a valuation choice, not a prediction: dynasty managers pay extra for players who can finish at the very top, and backtests showed the data doesn't support simply projecting them to score more (players returning from an injury or a dip historically scored *less* than projected). Tune it with `STAR_PREMIUM`, `STAR_TOP`, `PRIME_END` and `STAR_FADE` in `rankings/claude/dynasty.py`. Draft position was tested too (nflverse's open draft data): once a player has NFL production it didn't rank future points any better (0.430 vs 0.433 overall, 0.410 vs 0.435 for players in their first three seasons), so it isn't used. **Availability** is the share of games played over the last three seasons; **QB next season** is who he's expected to play with. Players who haven't played an NFL game aren't ranked yet. **Aging** follows each position's age curve, measured from every player's change from one season to the next since 2012 (scoring as a % of the position's peak, shown on the Accuracy view under "How players age"): QBs climb until about 24 and stay near their peak until about 33 (top around 29–31) before falling off; TEs develop the most, from about 54% of peak at 22 to their peak at 25–26, then decline steadily; WRs peak around 24–26 and RBs around 24, both falling quickly after 27. The model gets the change the curve expects between his age now and each future season (alone and times his current level) plus plain age terms, and learns from history how closely players like him followed the curve: a young TE already producing grows less than the average young TE. Tested on 2017–2021 starting points, adding the curve ranked the next four seasons' points better at every position (0.433 overall vs 0.425 without it). A games-played table by age and level was also tried and rejected (0.281): older players kept playing longer in 2012–2017 than since, so it misled.
- **Consensus** shows the main Player rankings board's rank next to Claude's (▲ means Claude ranks the player higher), only for comparison.
- **Accuracy:** "This season, tested blind" re-predicts every week of this season with a model trained only on earlier seasons and compares it with a plain average of recent points. "Claude vs consensus" saves both weekly boards before kickoff (`data/claude/boards/`) and scores them once the games are played.

**How it learns over time.** The models retrain on every run with every game played so far, so each finished week becomes training data. Once a week (the first build after a new week of games), it also re-tests its own settings for each position: how strongly projections are pulled toward typical outcomes, how the opponent is measured, whether home/away is used, whether games a player left early (an injury exit, judged by his snap share) count, and how much recent games weigh against the whole season. Each option is scored by predicting the last four seasons (each with a model trained only on the seasons before) and a setting changes only if it's better on average by 0.005 *and* better in at least 3 of the 4 seasons, one change per position per week. One odd game (a rain game, an injury exit) moves a season's score by almost nothing, so it can't change anything by itself. The first pass, for example, switched QBs and WRs to ignore games a player left early (+0.016 and +0.013) and kickers to ignore home/away (+0.007). Settings and a log of every change are in `data/claude/tuning.json` and on the **Accuracy** view under "How it learns"; the rules are in `rankings/claude/tuning.py`. Tuning takes about two minutes; other runs skip it. The Accuracy view also scores each played week: rank accuracy, **hits** (how many of each board's top players really finished in the top that many) and how far Claude's point projections were off.

The models retrain on every run (about 25 seconds). Tested on seasons they never saw, they beat a plain recent average at every position, and the dynasty model ordered 2023–2025 points better than 2022 points did. Known weak spots: very old players (few QBs play past 38, so the data is thin there), rookies before their first game, and anything the box score can't see (coaching changes, a starter's return). The code is in `rankings/claude/`; `ALPHA`, `LIMITS` and `LAST_FANTASY_WEEK` are in `build.py`, `DISCOUNT` and `YEARS` in `dynasty.py`.

## Install as an app

Both pages can be installed to a phone's home screen or a computer's dock, and open in their own window like an app. Football and basketball install as separate apps.

- **iPhone / iPad (Safari):** Share → **Add to Home Screen**.
- **Android (Chrome):** menu → **Install app** (or **Add to Home screen**).
- **Computer (Chrome or Edge):** the install icon at the right of the address bar, or menu → **Install**.

The installed app always loads the latest update when online. Offline, it opens the last copy it loaded (live scores, leagues and player photos need a connection). Each build writes `<page>.webmanifest` and copies the service worker (`sw.js`) and icons from `rankings/static/` into `site/`. To change the icon, edit and run `rankings/static/make_icons.py`. Installing only works from the hosted site, not from a page opened straight from disk.

## Settings

The gear at the top right sets the theme (dark or light) and the accent color (blue, red, green, orange, purple or yellow). The choice is saved in your browser and applies to both pages; until you pick a theme, the site follows your device's light/dark setting.

## Hosted on GitHub Pages

`.github/workflows/update-site.yml` rebuilds both pages every day at 11 am US Eastern on GitHub's servers and publishes them with GitHub Pages, so your computer doesn't need to be on. The football page is the site's front page; basketball is `basketball.html`.

- **Run it now:** the repository's **Actions** tab → **Update site** → **Run workflow**.
- **Timing:** GitHub schedules run on UTC, so there are two triggers (15:00 and 16:00 UTC) and the job skips whichever isn't 11 am in New York that day. Runs can start a few minutes late when GitHub is busy.
- **What's uploaded:** the code only. `site/` and `data/` are built fresh on GitHub (`data/` is carried between runs in the Actions cache, so past seasons download only once), and `leagues.json` is never committed (see `.gitignore`).
- **Private ESPN leagues:** paste the contents of your `leagues.json` into a repository secret named `LEAGUES_JSON` (Settings → Secrets and variables → Actions). The site is public, so the league data it fetches will be visible to anyone with the link; your cookies stay in the secret.
- **It's public:** anyone with the link can open the site, and it republishes rankings collected from other sites whose terms restrict scraping. Delete the repository or turn off Pages (Settings → Pages) to take it down.

## Things to know

- These are public but unofficial endpoints and pages. They can change without notice, and scraping may be restricted by a site's terms. Keep it to personal use and the once-a-week schedule.
- The fetchers were written without being able to reach those sites, so the first live run is the real test. Failures print to the terminal, and the page footer names any source that was unavailable. If one breaks, its adapter in `rankings/sources.py` is the only place to fix.
- The season opener is calculated as the Thursday after Labor Day, which gives September 10 for 2026.
- If two sites spell a player differently and he shows up twice, add a line to `ALIASES` in `rankings/aggregate.py`. ESPN roster players are matched by ESPN id where Sleeper has one, otherwise by name using the same rules.
- Injuries come from ESPN's league-wide injury report: status, ESPN's expected return date and the latest practice note. The **chance to play** next to Questionable and Doubtful players is measured from history: every official NFL injury report from 2012 to 2025 (nflverse's open copy) joined to who actually played. It depends on the status, the last practice (full, limited, did not practice, read from ESPN's note) and how much the player scores, since teams get their stars on the field more often: a Questionable star (15+ points a game) after a limited practice played 77% of the time, after a full practice 87%, after missing practice 52%; Doubtful players played 1–2%. It's capped at 5% when ESPN expects the player back after the game. The table is `PLAY_RATES` in `rankings/players.py`. These are game-day (Friday) report numbers, so early in the week they're on the cautious side.
- **QBs show their chance to start**, and a team's QBs add up to 100%: the expected starter (the opening-day QB, or if he's hurt, the better of him and whoever started last) starts if he plays, the QB who started last game if he doesn't, and so on. So with Burrow at 77%, Flacco shows 23%.
- Player faces and team logos load from Sleeper's image server when the page is open, so they need an internet connection; offline, initials show instead.
- Game logs, projections and injury statuses are a snapshot from the last `update.py` run. League rosters, scores and matchups are fetched live when you open the tab (except private ESPN leagues, which are as of the last run).

## Adding a source or changing the board

- New source: write a function in `rankings/sources.py` returning rows with `name`, `pos`, `team`, and either `score` (higher is better) or `rank`, then add it to `source_registry`.
- Players shown per position: `LIMITS` in `rankings/aggregate.py`.
- The page itself (HTML, CSS and JavaScript) is `rankings/template.html`.
- Tests: `python3 -m unittest discover -s tests -t .`
