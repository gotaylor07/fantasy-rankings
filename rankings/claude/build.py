"""Claude rankings: the site's own week, rest-of-season and dynasty boards.

Built only from raw numbers: the box-score database (db.py), ages, ESPN's injury report and
ESPN's betting lines. No other site's rankings, projections or trade values go in. The
site's consensus board is used only afterwards, to show where the two disagree and to keep
score of which one was more accurate each week.
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import date

from . import db as DB
from . import dynasty as DY
from .features import C, SKILL, FEATURES, Index, vector
from .model import Ridge, spearman

POSITIONS = SKILL + ("K", "DEF")
LIMITS = {"QB": 36, "RB": 72, "WR": 96, "TE": 36, "K": 32, "DEF": 32}
ALPHA = 20.0
LAST_FANTASY_WEEK = 17
SCORE_TOP = {"QB": 12, "RB": 24, "WR": 36, "TE": 12, "K": 12, "DEF": 12}   # accuracy is judged on each board's top N
BOARDS_DIR = DB.ROOT / "data" / "claude" / "boards"
NO_PLAY = {"Out", "IR", "PUP", "Sus", "NA"}
STATUS_PLAY = {"Doubtful": 0.2, "Questionable": 0.75}
ESPN_ABBR = {"WSH": "WAS", "JAC": "JAX"}


def _date(s):
    try:
        return date.fromisoformat(s)
    except (TypeError, ValueError):
        return None


def implied_totals(slate: dict, games: dict, week: int) -> dict:
    """{team: points Vegas expects it to score} from each game's spread and over/under."""
    out = {}
    for o in (slate or {}).get("odds", {}).values():
        m = re.match(r"([A-Z]{2,3})\s+(-[\d.]+)", o.get("details") or "")
        ou = o.get("ou")
        if not m or not ou:
            continue
        fav = ESPN_ABBR.get(m.group(1), m.group(1))
        spread = -float(m.group(2))
        g = (games.get(fav) or {}).get(str(week))
        if not g:
            continue
        out[fav] = (ou + spread) / 2
        out[g[0]] = (ou - spread) / 2
    return out


def _fit_week_models(index, seasons):
    rows = index.training_rows(POSITIONS, seasons)
    models, spread = {}, {}
    for pos in POSITIONS:
        tr = [r for r in rows if r[0] == pos]
        m = Ridge(ALPHA).fit([vector(r[4]) for r in tr], [r[5] for r in tr])
        models[pos] = m
        # How far actual scores land from the projection (25th and 75th percentile, as a share of it).
        ratios = sorted(r[5] / p for r in tr for p in [m.predict(vector(r[4]))] if p >= 5)
        spread[pos] = (ratios[len(ratios) // 4], ratios[3 * len(ratios) // 4]) if ratios else (0.6, 1.4)
    return models, spread


def _fit_availability(index, season):
    """Share of a team's remaining games a player plays, from his last three seasons' availability (per position)."""
    lines = DY.season_lines(index)
    out = {}
    for pos in SKILL:
        xs, ys = [], []
        for pid, L in lines.items():
            if index.pos_of.get(pid) != pos:
                continue
            for s in L:
                if s >= season or L[s]["gp"] < 4:
                    continue
                hist = [min(1.0, L[y]["gp"] / (DB.weeks_in(y) - 1)) if y in L else 0.0 for y in range(max(min(L), s - 3), s)]
                if not hist:
                    continue
                weeks = {g[1] for g in index.games[pid] if g[0] == s}
                if not {7, 8} & weeks:
                    continue
                ys.append(len([w for w in weeks if 9 <= w <= 17]) / 8)   # 9 team games in weeks 9-17, minus a bye
                xs.append([sum(hist) / len(hist)])
        out[pos] = Ridge(1.0).fit(xs, [min(1.0, y) for y in ys]) if xs else None
    return out, lines


def _avail3(lines, pid, season):
    L = lines.get(pid) or {}
    if not L:
        return None
    hist = [min(1.0, L[y]["gp"] / (DB.weeks_in(y) - 1)) if y in L else 0.0 for y in range(max(min(L), season - 3), season)]
    return sum(hist) / len(hist) if hist else None


def _return_week(p, games_for_team: dict):
    """First week the player is expected back, from ESPN's return date; None if unknown."""
    ret = _date(((p.get("inj") or {}).get("ret")))
    if not ret:
        return None
    for w in sorted(games_for_team, key=int):
        d = _date(games_for_team[w][1])
        if d and d >= ret:
            return int(w)
    return LAST_FANTASY_WEEK + 1


def _play_chance(p, week, first_week, ret_week, base):
    """Chance the player plays in `week`: the injury report for the coming game, his availability history after that."""
    status = p.get("i")
    if ret_week and week < ret_week:
        return 0.0
    if week == first_week:
        play = (p.get("inj") or {}).get("play")
        if play is not None:
            return play / 100
        return 0.0 if status in NO_PLAY else STATUS_PLAY.get(status, 1.0)
    if status in ("IR", "PUP") and not ret_week and week < first_week + 4:   # IR is at least four games
        return 0.0
    return base


def _notes(f, pos, implied):
    out = []
    if pos in SKILL:
        out.append(f"Snaps {round(100 * f['snap'])}%")
        if pos in ("WR", "TE") or f["tgt_sh"] >= 0.1:
            out.append(f"Target share {round(100 * f['tgt_sh'])}%")
        if pos in ("RB", "QB") and f["rush_sh"] >= 0.1:
            out.append(f"Carry share {round(100 * f['rush_sh'])}%")
    d = round(100 * (f["opp_ratio"] - 1))
    if abs(d) >= 5:
        out.append(f"Opponent allows {'+' if d > 0 else ''}{d}% to {pos if pos != 'DEF' else 'defenses'}")
    if implied is not None:
        out.append(f"{'Opponent' if pos == 'DEF' else 'Team'} expected to score {implied:.1f}")
    return out


def _consensus(types: dict, kind: str) -> dict:
    """{sid: consensus position rank} from the site's main board of this kind."""
    out = {}
    for pos, rows in ((types.get(kind) or {}).get("rankings") or {}).items():
        for r in rows:
            if r.get("sid"):
                out[r["sid"]] = r["rank"]
    return out


def build(season: int, week: int, player_data: dict, meta: dict, slate: dict, types: dict) -> dict:
    P = player_data.get("players") or {}
    games = player_data.get("games") or {}
    data = DB.load(season, week)
    birth = {k: v.get("birth_date") for k, v in meta.items() if v.get("birth_date")}
    years_exp = {k: v.get("years_exp") for k, v in meta.items()}
    index = Index(data, birth)
    train_seasons = set(range(DB.FIRST_SEASON + 1, season + 1))
    models, spread = _fit_week_models(index, train_seasons)
    avail_models, lines = _fit_availability(index, season)
    implied = implied_totals(slate, games, week)

    dyn_models = DY.train(index, lines, years_exp, season)
    cons_w, cons_r = _consensus(types, "week"), _consensus(types, "ros")
    week_rows, ros_rows, dyn_rows = defaultdict(list), defaultdict(list), defaultdict(list)
    for sid, p in P.items():
        pos = p.get("p")
        team = p.get("t")
        if pos not in POSITIONS or not team:
            continue
        tgames = {w: g for w, g in (games.get(team) or {}).items() if week <= int(w) <= LAST_FANTASY_WEEK}
        base = 0.93
        a3 = _avail3(lines, sid, season)
        if pos in SKILL and avail_models.get(pos) and a3 is not None:
            base = min(1.0, max(0.5, avail_models[pos].predict([a3])))
        ret_week = _return_week(p, tgames) if p.get("i") in NO_PLAY else None
        ros_total, ros_games, f_week = 0.0, 0.0, None
        for w in sorted(tgames, key=int):
            opp, day = tgames[w][0], _date(tgames[w][1]) or date(season, 10, 1)
            imp = implied.get(team) if int(w) == week and pos != "DEF" else (implied.get(opp) if int(w) == week else None)
            f = index.features(sid, pos, season, int(w), team, opp, day, team_pts_override=imp)
            if f is None:
                break
            proj = max(0.0, models[pos].predict(vector(f)))
            chance = _play_chance(p, int(w), week, ret_week, base)
            ros_total += proj * chance
            ros_games += chance
            if int(w) == week:
                f_week = (f, proj, chance, imp)
        if f_week and f_week[2] > 0:
            f, proj, chance, imp = f_week
            lo, hi = spread[pos]
            week_rows[pos].append({
                "sid": sid, "name": p.get("n"), "team": team, "proj": round(proj * chance, 1),
                "lo": round(proj * lo, 1), "hi": round(proj * hi, 1), "play": round(100 * chance) if chance < 1 else None,
                "notes": _notes(f, pos, imp), "cons": cons_w.get(sid)})
        if ros_total > 0:
            ros_rows[pos].append({"sid": sid, "name": p.get("n"), "team": team, "proj": round(ros_total, 1),
                                  "games": round(ros_games, 1), "ppg": round(ros_total / ros_games, 1) if ros_games else 0,
                                  "cons": cons_r.get(sid)})
        if pos in SKILL and lines.get(sid):
            L = lines[sid]
            last = max(L)
            team_games = len([g for g in index.team_games.get(team, []) if g[0] == last]) or (DB.weeks_in(last) - 1)
            exp = years_exp.get(sid)
            f = DY.state(index, lines, sid, last, team_games if last == season else DB.weeks_in(last) - 1,
                         exp - (season - last) if isinstance(exp, int) else None, date(season + 1, 9, 1) if last == season else date(season, 9, 1))
            if last < season:   # missed this whole season so far
                f["avail"] = 0.0
                f["avail3"] = (2 * f["avail3"]) / 3
            path = DY.project(dyn_models, pos, f)
            val = DY.value(path) + ros_total
            dyn_rows[pos].append({"sid": sid, "name": p.get("n"), "team": team, "value": round(val),
                                  "age": round(index.age(sid, date.today()) or 0, 1) or None,
                                  "avail": round(100 * f["avail3"]), "next": round(17 * path[0][1] * path[0][2]),
                                  "path": [round(17 * ppg * g) for k, ppg, g in path], "cons": None})

    cons_d = _consensus(types, "dynasty")
    out = {}
    for kind, rows, key in (("week", week_rows, "proj"), ("ros", ros_rows, "proj"), ("dynasty", dyn_rows, "value")):
        board = {}
        for pos, rs in rows.items():
            rs.sort(key=lambda r: -r[key])
            rs = rs[:LIMITS[pos]]
            for i, r in enumerate(rs, 1):
                r["rank"] = i
                if kind == "dynasty":
                    r["cons"] = cons_d.get(r["sid"])
            board[pos] = rs
        out[kind] = board

    accuracy = track_accuracy(season, week, out["week"], types, data)
    holdout = backtest(index, season, week)
    return {
        "week": {"tab": f"Week {week}", "rankings": out["week"],
                 "description": f"Projected full-PPR points for Week {week}, from each player's recent usage and production, "
                                "his team's scoring, the opponent's defense against the position and the betting lines."},
        "ros": {"tab": "Rest of season", "rankings": out["ros"],
                "description": f"Projected full-PPR points from Week {week} through Week {LAST_FANTASY_WEEK}: every remaining game "
                               "against its opponent, times the chance he plays (injury report now, injury history after)."},
        "dynasty": {"tab": "Dynasty", "rankings": out["dynasty"],
                    "description": "Expected full-PPR points over the next five seasons (each later season counts for less), "
                                   "from production, usage, age and injury history. Players who haven't played an NFL game yet aren't ranked."},
        "accuracy": accuracy,
        "backtest": holdout,
        "model": {"seasons": [min(data), season], "games": sum(len(v) for v in data.values()),
                  "weights": {pos: models[pos].weights(FEATURES) for pos in POSITIONS}},
    }


def backtest(index, season, week):
    """This season so far, scored by models trained only on earlier seasons: model vs a plain recent average."""
    if week <= 2:
        return None
    models, _ = _fit_week_models(index, set(range(DB.FIRST_SEASON + 1, season)))
    rows = [r for r in index.training_rows(POSITIONS, {season})]
    out = {}
    for pos in POSITIONS:
        by = defaultdict(list)
        for r in rows:
            if r[0] == pos:
                by[r[2]].append(r)
        cm, cb = [], []
        for w, g in by.items():
            pr = [models[pos].predict(vector(r[4])) for r in g]
            common = sorted(range(len(g)), key=lambda i: -(g[i][4]["pts"] + pr[i]))[:LIMITS[pos] // 2]
            a = spearman([pr[i] for i in common], [g[i][5] for i in common])
            b = spearman([g[i][4]["pts"] for i in common], [g[i][5] for i in common])
            if a is not None and b is not None:
                cm.append(a)
                cb.append(b)
        if cm:
            out[pos] = {"model": round(sum(cm) / len(cm), 3), "average": round(sum(cb) / len(cb), 3), "weeks": len(cm)}
    return out


def track_accuracy(season, week, claude_week: dict, types: dict, data: dict) -> dict:
    """Save this week's Claude and consensus boards; score every saved week that has been played."""
    BOARDS_DIR.mkdir(parents=True, exist_ok=True)
    cons = (types.get("week") or {}).get("rankings") or {}
    saved = {"claude": {pos: [r["sid"] for r in rs] for pos, rs in claude_week.items()},
             "consensus": {pos: [r["sid"] for r in rs if r.get("sid")] for pos, rs in cons.items()}}
    path = BOARDS_DIR / f"{season}-{week:02d}.json"
    if saved["consensus"] or not path.exists():
        path.write_text(json.dumps(saved))
    actual = defaultdict(dict)
    for r in data.get(season, []):
        actual[r[C["week"]]][r[C["pid"]]] = r[C["pts"]]
    weeks = []
    for f in sorted(BOARDS_DIR.glob(f"{season}-*.json")):
        w = int(f.stem.split("-")[1])
        if w >= week or w not in actual:
            continue
        b = json.loads(f.read_text())
        row = {"week": w}
        for who in ("claude", "consensus"):
            row[who] = {}
            for pos, sids in (b.get(who) or {}).items():
                top = sids[:SCORE_TOP.get(pos, 12)]
                if len(top) < 3:
                    continue
                pts = [actual[w].get(s, 0.0) for s in top]
                corr = spearman([-i for i in range(len(top))], pts)
                row[who][pos] = {"corr": round(corr, 3) if corr is not None else None, "pts": round(sum(pts), 1)}
        weeks.append(row)
    return {"weeks": weeks, "top": SCORE_TOP}
