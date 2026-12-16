"""Claude rankings: the site's own week, rest-of-season and dynasty boards.

Built only from raw numbers: the box-score database (db.py), ages, ESPN's injury report and
ESPN's betting lines. No other site's rankings, projections or trade values go in. The
site's consensus board is used only afterwards, to show where the two disagree and to keep
score of which one was more accurate each week.
"""
from __future__ import annotations

import json
import math
import os
import re
from collections import defaultdict
from datetime import date

from . import db as DB
from . import dynasty as DY
from . import tuning
from .features import C, SKILL, Index, _f, feature_names, vector
from .model import Ridge, spearman

POSITIONS = SKILL + ("K", "DEF")
LIMITS = {"QB": 36, "RB": 72, "WR": 96, "TE": 36, "K": 32, "DEF": 32}
LAST_FANTASY_WEEK = 17
PLAYOFF_WEEKS = (15, 16, 17)   # most leagues' fantasy playoffs, shown as their own column
SCORE_TOP = {"QB": 12, "RB": 24, "WR": 36, "TE": 12, "K": 12, "DEF": 12}   # accuracy is judged on each board's top N
BOARDS_DIR = DB.ROOT / "data" / "claude" / "boards"
NO_PLAY = {"Out", "IR", "PUP", "Sus", "NA", "Retired", "Retiring"}   # the last two from rankings/news.py
STATUS_PLAY = {"Doubtful": 0.2, "Questionable": 0.75}
ESPN_ABBR = {"WSH": "WAS", "JAC": "JAX"}
# Scoring change per 1.0 adjusted yard per attempt of QB quality, measured from history: the same player in the same
# season with two different starting QBs, and games right after a QB change (see README).
QB_EFFECT = {"WR": 0.075, "TE": 0.08, "RB": 0.04}
QB_LIMIT = 0.25   # never move a projection more than 25% for the QB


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


def _fit_week_models(index, seasons, cfgs):
    rows = index.training_rows(POSITIONS, seasons)
    models, spread = {}, {}
    for pos in POSITIONS:
        tr = [r for r in rows if r[0] == pos]
        m = Ridge(cfgs[pos]["alpha"]).fit([vector(r[4], pos, cfgs[pos]) for r in tr], [r[5] for r in tr])
        models[pos] = m
        # How far actual scores land from the projection (25th and 75th percentile, as a share of it).
        ratios = sorted(r[5] / p for r in tr for p in [m.predict(vector(r[4], pos, cfgs[pos]))] if p >= 5)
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


def _out_for_season(p, index, sid, season, week):
    """Leaving football (rankings/news.py), or on IR with no return date and no game in his team's last four."""
    if p.get("news"):
        return True
    if p.get("i") not in ("IR", "PUP") or (p.get("inj") or {}).get("ret"):
        return False
    team_recent = [g for g in index.team_games.get(p.get("t"), []) if g[0] == season][-4:]
    mine = {(g[0], g[1]) for g in index.games.get(sid, [])}
    return len(team_recent) >= 4 and not any(g in mine for g in team_recent)


class QBSituation:
    """Who is expected to start at QB for each team, week by week, and how good he is.

    The team's main QB is the one who started its first game this season, unless he was benched (healthy but not
    starting) or traded. If he's hurt, the main QB is the better of him and whoever is starting now, since teams go
    back to the better QB. The main QB starts every
    week he's available (the injury report now, his expected return date after); while he's out, the QB who
    started the team's last game does, or else the next healthy QB on ESPN's depth chart. Next season, the main
    QB is assumed to be back.
    """

    def __init__(self, P, index, season, week, games, depth, espn_ids):
        self.index, self.season, self.week = index, season, week
        self.by_team = {}
        roster = defaultdict(list)
        for sid, p in P.items():
            if p.get("p") == "QB" and p.get("t"):
                roster[p["t"]].append(sid)
        starts = defaultdict(int)
        for (s, w, t), q in index.starter.items():
            if s == season:
                starts[(q, t)] += 1
        for team, qbs in roster.items():
            tg = {w: g for w, g in (games.get(team) or {}).items() if week <= int(w) <= LAST_FANTASY_WEEK}
            order = []
            for grp in depth.get(team, []):
                for label, people in grp.get("pos", []):
                    if label == "QB":
                        order += [espn_ids.get(str(e)) for _, e, _ in people]
            order = [s for s in order if s in qbs]
            season_games = [g for g in index.team_games.get(team, []) if g[0] == season]
            opener = index.starter.get((season, season_games[0][1], team)) if season_games else None
            last_starter = index.starter.get((season, season_games[-1][1], team)) if season_games else None
            hurt = opener in qbs and (P[opener].get("i") in NO_PLAY or P[opener].get("i") in STATUS_PLAY)
            if opener in qbs and opener == last_starter:
                main = opener
            elif hurt:
                pair = [q for q in (opener, last_starter) if q in qbs]
                main = max(pair, key=lambda q: index.qb_quality(q, season, week))
            elif last_starter in qbs:
                main = last_starter                    # the opener was benched or traded
            else:
                main = max(qbs, key=lambda q: (starts[(q, team)], -order.index(q) if q in order else -99))
            avail = {}
            for q in qbs:
                p = P[q]
                out_season = _out_for_season(p, index, q, season, week)
                ret = _return_week(p, tg) if p.get("i") in NO_PLAY else None
                avail[q] = (out_season, ret)
            self.by_team[team] = {"main": main, "order": order, "last": last_starter, "avail": avail, "P": P}
            self._start_chances(team)

    def _start_chances(self, team):
        """This week's chance each QB starts, adding up to 100% for the team: the main QB if he plays, else the QB
        who started last game if he plays, else the depth chart. Stored on the player as "qbs" (percent) for the
        whole site when the starter isn't certain."""
        t = self.by_team[team]
        P = t["P"]
        order = list(dict.fromkeys([t["main"]] + ([t["last"]] if t["last"] else []) + t["order"] + list(t["avail"])))
        order = [q for q in order if q in t["avail"]]
        left, chances = 1.0, {}
        for q in order:
            p = P[q]
            out_season, ret = t["avail"][q]
            play = (p.get("inj") or {}).get("play")
            if out_season or (ret and ret > self.week):
                play = 0
            elif play is None:
                play = 0 if p.get("i") in NO_PLAY else 100
            chances[q] = left * play / 100
            left -= chances[q]
        t["chances"] = chances
        if order and chances[order[0]] < 0.995:
            for q, c in chances.items():   # starter uncertain: every QB on the team shows his chance
                P[q]["qbs"] = int(round(100 * c))

    def _available(self, team, q, w):
        out_season, ret = self.by_team[team]["avail"][q]
        p = self.by_team[team]["P"][q]
        if out_season:
            return False
        if ret:
            return w >= ret
        if w == self.week:
            play = (p.get("inj") or {}).get("play")
            return (play if play is not None else (0 if p.get("i") in NO_PLAY else 100)) >= 50
        if p.get("i") in ("IR", "PUP"):
            return w >= self.week + 4
        return True

    def starter(self, team, w):
        t = self.by_team.get(team)
        if not t:
            return None
        if self._available(team, t["main"], w):
            return t["main"]
        for q in ([t["last"]] if t["last"] else []) + t["order"] + list(t["avail"]):
            if q in t["avail"] and q != t["main"] and self._available(team, q, w):
                return q
        return None

    def quality(self, q):
        return self.index.qb_quality(q, self.season, self.week) if q else None

    def next_season(self, team):
        """The QB expected to start next season: the team's main QB if he's still on the roster and not leaving football."""
        t = self.by_team.get(team)
        if not t:
            return None
        return next((q for q in [t["main"], t["last"]] + t["order"] if q and not t["P"][q].get("news")), None)


def _qb_adjust(pos, f, qb_q):
    """Multiplier for the QB he'll have compared with the QBs he's had (only for RB, WR, TE)."""
    if pos not in QB_EFFECT or qb_q is None:
        return 1.0
    return max(1 - QB_LIMIT, min(1 + QB_LIMIT, 1 + QB_EFFECT[pos] * (qb_q - f["qb_hist"])))


def _rb_depth(depth, espn_ids):
    """{team: {sid: place among running backs}} from ESPN's depth charts."""
    out = {}
    for team, groups in (depth or {}).items():
        for g in groups:
            for spot, names in g.get("pos") or []:
                if spot == "RB":
                    order = out.setdefault(team, {})
                    for i, n in enumerate(names):
                        if espn_ids.get(str(n[1])):
                            order.setdefault(espn_ids[str(n[1])], i)
    return out


def _opening_note(f, P):
    """Who left the work a running back is stepping into, when it's enough to matter."""
    by = f.get("open_by") or {}
    if not by or not (f["open1"] or f["open2"]) or sum(by.values()) < 4:
        return None
    top = max(by, key=by.get)
    if by[top] < 3 or top not in P:
        return None
    return f"{'Next in line' if f['open1'] else 'More work'} with {P[top]['n']} out"


def _notes(f, pos, implied, qb_note=None):
    out = []
    if pos in SKILL:
        out.append(f"Snaps {round(100 * f['snap'])}%")
        if pos in ("WR", "TE") or f["tgt_sh"] >= 0.1:
            out.append(f"Target share {round(100 * f['tgt_sh'])}%")
        if pos in ("RB", "QB") and f["rush_sh"] >= 0.1:
            out.append(f"Carry share {round(100 * f['rush_sh'])}%")
    if pos in SKILL:
        d = round(100 * (f["opp_def"] - 1))
        if abs(d) >= 8:
            out.append(f"Opponent's defense allows {'+' if d > 0 else ''}{d}% points")
    else:
        d = round(100 * (f["opp_ratio"] - 1))
        if abs(d) >= 5:
            out.append(f"Opponent allows {'+' if d > 0 else ''}{d}% to {'kickers' if pos == 'K' else 'defenses'}")
    if f.get("home") == -1.0:
        out.append("Away")
    if implied is not None:
        out.append(f"{'Opponent' if pos == 'DEF' else 'Team'} expected to score {implied:.1f}")
    if qb_note:
        out.append(qb_note)
    return out


def _consensus(types: dict, kind: str) -> dict:
    """{sid: consensus position rank} from the site's main board of this kind."""
    out = {}
    for pos, rows in ((types.get(kind) or {}).get("rankings") or {}).items():
        for r in rows:
            if r.get("sid"):
                out[r["sid"]] = r["rank"]
    return out


def build(season: int, week: int, player_data: dict, meta: dict, slate: dict, types: dict, depth: dict | None = None) -> dict:
    P = player_data.get("players") or {}
    games = player_data.get("games") or {}
    data = DB.load(season, week)
    birth = {k: v.get("birth_date") for k, v in meta.items() if v.get("birth_date")}
    years_exp = {k: v.get("years_exp") for k, v in meta.items()}
    sched = {}
    for s_ in data:
        try:
            sched[s_] = DB.schedule(s_)
        except Exception as exc:   # without it, games just count as neither home nor away
            print(f"  FAIL claude   schedule {s_}: {type(exc).__name__}: {exc}")
    # Weekly self-tuning (tuning.py): once a new week of games is in, re-test the settings against history.
    settings = tuning.load()
    if tuning.due(settings, season, week) and os.environ.get("CLAUDE_TUNE", "1") != "0":
        settings = tuning.tune(data, birth, sched, season, week, settings)
        tuning.save(settings)
        last = settings["log"][-1]
        print(f"  ok   claude   tuning        {len(last['changes'])} change(s) after testing {last['tested'][0]}-{last['tested'][-1]}"
              + "".join(f"; {c['what']}" for c in last["changes"]))
    cfgs = settings["positions"]
    index = Index(data, birth, sched, decay=settings["decay"], exit_weight={p: c["exit"] for p, c in cfgs.items()})
    train_seasons = set(range(DB.FIRST_SEASON + 1, season + 1))
    models, spread = _fit_week_models(index, train_seasons, cfgs)
    avail_models, lines = _fit_availability(index, season)
    implied = implied_totals(slate, games, week)

    dyn_models = DY.train(index, lines, years_exp, season)
    dyn_lines = lines
    star_ranks = DY.season_ranks(index, dyn_lines, [season - 2, season - 1, season])
    # Draft pedigree for young players (dynasty.PEDIGREE_GAMES): what each draft slot has historically scored.
    try:
        picks = DY.match_draft(meta, DB.draft_picks())
    except Exception as exc:   # without it, young players are valued on their stats alone
        print(f"  FAIL claude   draft picks: {type(exc).__name__}: {exc}")
        picks = {}
    season_points, career_games = defaultdict(float), defaultdict(int)
    for s_, rows_ in data.items():
        for r in rows_:
            season_points[(r[C["pid"]], s_)] += r[C["pts"]]
            career_games[r[C["pid"]]] += 1
    pos_of = dict(index.pos_of)
    for k_, v_ in meta.items():
        pos_of.setdefault(k_, v_.get("position"))
    draft_curve = DY.draft_curve(picks, pos_of, season_points, season - 1)
    qbs = QBSituation(P, index, season, week, games, depth or {}, player_data.get("espn_ids") or {})
    rb_depth = _rb_depth(depth, player_data.get("espn_ids") or {})
    # Who can play each remaining week, for the touches a missing back leaves to his teammates (features.Index.opening).
    rb_now = defaultdict(set)
    for sid, p in P.items():
        if p.get("p") == "RB" and p.get("t") and not _out_for_season(p, index, sid, season, week):
            tg = {w: g for w, g in (games.get(p["t"]) or {}).items() if week <= int(w) <= LAST_FANTASY_WEEK}
            back = _return_week(p, tg) if p.get("i") in NO_PLAY else None
            for w in tg:
                if _play_chance(p, int(w), week, back, 1.0) >= 0.5:
                    rb_now[(p["t"], int(w))].add(sid)
    # Games already played this week (Thursday night's), so the backup check sees a starter who just returned.
    this_week = defaultdict(list)
    for r in DB.played_this_week(season, week, date.today().isoformat()):
        this_week[r[C["pid"]]].append((season, week, r))
    teams_this_week = {g[2][C["team"]] for gs in this_week.values() for g in gs}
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
        ros_total, ros_games, f_week, playoff, role = 0.0, 0.0, None, 0.0, None
        for w in sorted(tgames, key=int):
            opp, day = tgames[w][0], _date(tgames[w][1]) or date(season, 10, 1)
            imp = implied.get(team) if int(w) == week and pos != "DEF" else (implied.get(opp) if int(w) == week else None)
            qb = qbs.starter(team, int(w))
            f = index.features(sid, pos, season, int(w), team, opp, day, team_pts_override=imp, qb_now=qbs.quality(qb),
                               rb_now=rb_now[(team, int(w))], rb_depth=rb_depth.get(team))
            if f is None:
                break
            proj = max(0.0, models[pos].predict(vector(f, pos, cfgs[pos]))) * _qb_adjust(pos, f, qbs.quality(qb))
            chance = 0.0 if _out_for_season(p, index, sid, season, week) else _play_chance(p, int(w), week, ret_week, base)
            if pos == "QB":
                if int(w) == week and p.get("qbs") is not None:
                    chance = p["qbs"] / 100            # this week: chance to start (the team's QBs add up to 100%)
                elif qb and qb != sid:                 # a QB only scores in the weeks he's expected to start
                    chance = 0.0
            if pos == "RB" and chance > 0:
                role = role or _opening_note(f, P)
            ros_total += proj * chance
            ros_games += chance
            if int(w) in PLAYOFF_WEEKS:
                playoff += proj * chance
            if int(w) == week:
                f_week = (f, proj, chance, imp, qb)
        if f_week and f_week[2] > 0:
            f, proj, chance, imp, qb = f_week
            lo, hi = spread[pos]
            adj = _qb_adjust(pos, f, qbs.quality(qb))
            qb_note = f"QB {P[qb]['n']}: {'+' if adj > 1 else ''}{round(100 * (adj - 1))}%" if qb and abs(adj - 1) >= 0.03 else None
            # Ranked on his projection if he plays when he's more likely than not to, as lineups are set once his
            # status is known; on expected points (projection x chance) when he probably won't.
            week_rows[pos].append({
                "sid": sid, "name": p.get("n"), "team": team, "proj": round(proj if chance >= 0.5 else proj * chance, 1),
                "exp": round(proj * chance, 1),
                "lo": round(proj * lo, 1), "hi": round(proj * hi, 1), "play": round(100 * chance) if chance < 1 else None,
                "start": pos == "QB" and p.get("qbs") is not None,
                "notes": _notes(f, pos, imp, qb_note) + ([_opening_note(f, P)] if pos == "RB" and _opening_note(f, P) else []), "cons": cons_w.get(sid)})
        if ros_total > 0:
            ros_rows[pos].append({"sid": sid, "name": p.get("n"), "team": team, "proj": round(ros_total, 1),
                                  "games": round(ros_games, 1), "ppg": round(ros_total / ros_games, 1) if ros_games else 0,
                                  "playoff": round(playoff, 1), "role": role,
                                  "cons": cons_r.get(sid)})
        drafted = picks.get(sid)
        young_pick = drafted and season - drafted[0] + 1 <= DY.PEDIGREE_YEARS
        if pos in SKILL and (dyn_lines.get(sid) or young_pick):
            L = dyn_lines.get(sid) or {}
            nq = qbs.next_season(team) if pos != "QB" else None
            f, model_pts, path, tail, injury = None, [0.0] * DY.YEARS, None, [], None
            if L:
                last = max(L)
                # A latest season of only a few games (hurt early) says little: build on his last real season,
                # and count the missed season against his availability.
                short = L[last]["gp"] < 4 and last == season and any(y < last and L[y]["gp"] >= 4 for y in L)
                base_s = max(y for y in L if y < last and L[y]["gp"] >= 4) if short else last
                team_games = len([g for g in index.team_games.get(team, []) if g[0] == base_s]) or (DB.weeks_in(base_s) - 1)
                exp = years_exp.get(sid)
                f = DY.state(index, dyn_lines, dyn_models["bars"], sid, base_s, team_games if base_s == season else DB.weeks_in(base_s) - 1,
                             exp - (season - base_s) if isinstance(exp, int) else None, date(season + 1, 9, 1))
                if base_s < season:   # missed all or most of this season so far
                    now = len([g for g in index.team_games.get(team, []) if g[0] == season]) or 1
                    share = (L[season]["gp"] / now) if season in L else 0.0
                    f["avail"] = min(1.0, share)
                    f["avail3"] = (2 * f["avail3"] + f["avail"]) / 3
                # One injury-shortened season isn't held against him (dynasty.injury_history); injury-prone history stands.
                shares = {}
                for y in range(max(min(L), season - 2), season + 1):
                    tg_y = len([g for g in index.team_games.get((L[y]["team"] if y in L else team), []) if g[0] == y]) or (DB.weeks_in(y) - 1)
                    gp_y = L[y]["gp"] if y in L else 0
                    if y == season and teams_this_week:   # count games already played this week (a starter just back)
                        tm_y = L[y]["team"] if y in L else team
                        tg_y += tm_y in teams_this_week
                        gp_y += any(g[2][C["team"]] == tm_y for g in this_week.get(sid, []))
                    if pos == "QB" and y in L:   # a QB who didn't start the games he played lost the job, not his health
                        started = sum(1 for (a_, w_) in index.team_games.get(L[y]["team"], []) if a_ == y and index.starter.get((y, w_, L[y]["team"])) == sid)
                        if started < 0.9 * gp_y:
                            continue
                    shares[y] = min(1.0, gp_y / tg_y)
                injury, healthy = DY.injury_history(shares)
                if injury == "one-off":
                    f["avail"] = max(f["avail"], healthy)
                    f["avail3"] = max(f["avail3"], healthy)
                    if pos == "QB":
                        f["starts"] = max(f["starts"], healthy)
                if pos == "QB" and qbs.next_season(team) == sid:
                    f["starts"] = 1.0   # his team's expected starter next season (QBSituation), even if hurt now
                path = DY.project(dyn_models, pos, f, qbs.quality(nq) if nq else None)
                model_pts = [17 * ppg * g for k, ppg, g in path]
                tail = DY.tail_points(dyn_models, pos, f, path)
            # Draft pedigree: blend in what his draft slot has historically scored, counting less as he plays.
            w, prior = 0.0, None
            if young_pick and draft_curve:
                years_in = season - drafted[0] + 1
                w = DY.pedigree_weight(career_games.get(sid, 0), years_in)
                prior = DY.pedigree_path(draft_curve, pos, drafted[1], years_in + 1)
            # Only ever a lift: a high pick is valued like one until he shows otherwise, and a late pick who has
            # outplayed his slot keeps the value his play has earned.
            seasons_pts = [max(m, w * pr + (1 - w) * m) for pr, m in zip(prior, model_pts)] if prior else model_pts
            points = sum(DY.DISCOUNT ** k * x for k, x in enumerate(seasons_pts + tail)) + ros_total
            if points <= 0:
                continue
            ranks = [star_ranks[(sid, y)] for y in (season - 2, season - 1, season) if (sid, y) in star_ranks]
            best = min(ranks) if ranks else None
            star = DY.star_premium(pos, f, best) if f else 0.0
            ranked_y = [y for y in (season, season - 1, season - 2) if (sid, y) in star_ranks]
            ranked3 = [star_ranks[(sid, y)] for y in ranked_y]
            ranked = ranked3[:2]
            rising = DY.rising_premium(pos, f, best, drafted[1] if drafted else None, ranked) if f and not star else 0.0
            # Changed teams: his latest ranked season is with his current team and the earlier ones were elsewhere.
            new_team = bool(ranked_y) and L.get(ranked_y[0], {}).get("team") == team and \
                all(L.get(y, {}).get("team") != team for y in ranked_y[1:])
            win = DY.win_now_premium(pos, f, ranked3, new_team) if f else 0.0
            kind = "star" if star else "rising" if rising else "win" if win else None
            star = max(star, rising, win)
            # Running backs who've lost the job back to a healthy teammate (dynasty.backup_factor).
            backup = None
            if pos == "RB" and f:
                mine = [g for g in index.games.get(sid, []) if g[0] == season] + this_week.get(sid, [])
                snap = lambda r: _f(r, "off_snp") / _f(r, "tm_off_snp") if _f(r, "tm_off_snp") else 0.0
                touch = lambda r: _f(r, "rush_att") + _f(r, "rec_tgt")
                avg = lambda f_, gs: sum(f_(r) for _, _, r in gs) / len(gs)
                mates = []
                for o, op in P.items():
                    if o != sid and op.get("p") == "RB" and op.get("t") == team and op.get("i") not in NO_PLAY:
                        og = [g for g in index.games.get(o, []) if g[0] == season] + this_week.get(o, [])
                        if og:
                            mates.append((avg(touch, og[-4:]), op.get("n"), {g[1]: g[2] for g in og}))
                top = max(mates, key=lambda m: m[0]) if mates else None
                factor, earlier, late = 1.0, 0.0, 0.0
                if top and mine:
                    with_ = [g for g in mine if g[1] in top[2]]
                    without = [g for g in mine if g[1] not in top[2]]
                    if len(without) >= 2 and len(with_) >= 2 and mine[-1][1] in top[2]:
                        # The teammate missed games and is back: his role alongside him vs while he was out.
                        both = with_[-4:]
                        earlier, late = avg(snap, without), avg(snap, both)
                        factor = DY.backup_factor(earlier, late, avg(touch, both),
                                                  sum(touch(top[2][g[1]]) for g in both) / len(both))
                    elif len(mine) >= 7:
                        earlier, late = avg(snap, mine[:-4]), avg(snap, mine[-4:])
                        factor = DY.backup_factor(earlier, late, avg(touch, mine[-4:]), top[0])
                if factor < 1.0:
                    backup = {"from": round(100 * earlier), "to": round(100 * late), "behind": top[1], "cut": round(100 * (1 - factor))}
                    points *= factor
            if p.get("news"):   # retired, or reported to be retiring: nothing, or a small allowance for a change of heart
                points *= p["news"]["keep"]
                if not points:
                    continue
            val = points * (1 + star)
            dyn_rows[pos].append({"sid": sid, "name": p.get("n"), "team": team, "value": round(val),
                                  "points": round(points), "star": star or None, "best": best, "rising": kind == "rising",
                                  "kind": kind, "backup": backup, "recent": ranked3 if kind == "win" else ranked, "moved": kind == "win" and new_team and sum(1 for r_ in ranked3 if r_ <= DY.WIN_NOW_TOP[pos]) < 2,
                                  "injury": injury,
                                  "age": round(index.age(sid, date.today()) or 0, 1) or None,
                                  "avail": round(100 * f["avail3"]) if f else None,
                                  "next": round(seasons_pts[0]),
                                  "path": [round(x) for x in seasons_pts], "cons": None,
                                  "qb": P[nq]["n"] if nq and nq in P else None,
                                  "draft": {"year": drafted[0], "pick": drafted[1], "w": round(w, 2)} if drafted else None})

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
    holdout = backtest(index, season, week, cfgs)
    return {
        "week": {"tab": f"Week {week}", "rankings": out["week"],
                 "description": f"Projected full-PPR points for Week {week}, from each player's recent usage and production, "
                                "his team's scoring, the opponent's defense, home or away, the betting lines and the QB "
                                "expected to start compared with the QBs he's played with."},
        "ros": {"tab": "Rest of season", "rankings": out["ros"],
                "description": f"Projected full-PPR points from Week {week} through Week {LAST_FANTASY_WEEK}: every remaining game "
                               "against its opponent (home or away) with the QB expected to start that week (an injured starter counts again "
                               "from his expected return), times the chance he plays (injury report now, injury history after)."},
        "dynasty": {"tab": "Dynasty", "rankings": out["dynasty"],
                    "description": "Expected full-PPR points over the next five seasons, plus three more carried on along his age curve "
                                   "(each later season counts for less), "
                                   "from production with his QB's effect taken out, usage, age and injury history, learned from how "
                                   "players really aged since 2012, then adjusted for the QB he's expected to have. "
                                   "★ Stars (a top-3 season at the position in the last three) get a 20% premium through age 28, "
                                   "as dynasty managers pay extra for young top-tier players; it fades to nothing by 32. Rising stars "
                                   "(first-round picks 26 or younger with a top-8 season and a top-12 average over their last two) get the same. "
                                   "⚡ Proven producers (top 8, top 5 at TE, in their latest season and two of their last three, or top 3 with a new team; "
                                   "30 or younger) get 35% for helping win now. Running backs who've lost the job back to a healthy teammate are valued as backups. "
                                   "One injury-shortened season isn't held against a player; two or more in three years is. "
                                   "Young drafted players blend in what their draft slot has historically scored, counting less as they play."},
        "accuracy": accuracy,
        "backtest": holdout,
        "curves": {pos: _curve_pct(c) for pos, c in dyn_models.get("curves", {}).items()},
        "tuning": {"positions": cfgs, "decay": settings["decay"], "scores": settings.get("scores", {}),
                   "through": settings.get("tuned_through"), "log": settings.get("log", [])[-12:]},
        "model": {"seasons": [min(data), season], "games": sum(len(v) for v in data.values()),
                  "weights": {pos: models[pos].weights(feature_names(pos, cfgs[pos])) for pos in POSITIONS}},
    }


def _curve_pct(c: dict) -> dict:
    """An age curve as % of its peak, ages 21-37."""
    peak = max(c[a] for a in range(21, 38))
    return {a: round(100 * math.exp(c[a] - peak)) for a in range(21, 38)}


def backtest(index, season, week, cfgs):
    """This season so far, scored by models trained only on earlier seasons: model vs a plain recent average."""
    if week <= 2:
        return None
    models, _ = _fit_week_models(index, set(range(DB.FIRST_SEASON + 1, season)), cfgs)
    rows = [r for r in index.training_rows(POSITIONS, {season})]
    out = {}
    for pos in POSITIONS:
        by = defaultdict(list)
        for r in rows:
            if r[0] == pos:
                by[r[2]].append(r)
        cm, cb = [], []
        for w, g in by.items():
            pr = [models[pos].predict(vector(r[4], pos, cfgs[pos])) for r in g]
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
    """Save this week's Claude board (with its projections) and the consensus board before the games; score every
    saved week that has been played: how well each board's order matched the points scored, how many of its top
    picks really finished in the top tier, and how far off Claude's point projections were."""
    BOARDS_DIR.mkdir(parents=True, exist_ok=True)
    cons = (types.get("week") or {}).get("rankings") or {}
    saved = {"claude": {pos: [r["sid"] for r in rs] for pos, rs in claude_week.items()},
             "consensus": {pos: [r["sid"] for r in rs if r.get("sid")] for pos, rs in cons.items()},
             "proj": {r["sid"]: r["proj"] for rs in claude_week.values() for r in rs}}
    path = BOARDS_DIR / f"{season}-{week:02d}.json"
    if saved["consensus"] or not path.exists():
        path.write_text(json.dumps(saved))
    actual = defaultdict(dict)
    pos_of = {}
    for r in data.get(season, []):
        actual[r[C["week"]]][r[C["pid"]]] = r[C["pts"]]
        pos_of[r[C["pid"]]] = r[C["pos"]]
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
                n = SCORE_TOP.get(pos, 12)
                top = sids[:n]
                if len(top) < 3:
                    continue
                pts = [actual[w].get(s, 0.0) for s in top]
                corr = spearman([-i for i in range(len(top))], pts)
                best = set(sorted((s for s in actual[w] if pos_of.get(s) == pos), key=lambda s: -actual[w][s])[:n])
                row[who][pos] = {"corr": round(corr, 3) if corr is not None else None, "pts": round(sum(pts), 1),
                                 "hits": sum(1 for s in top if s in best), "n": n}
                if who == "claude" and b.get("proj"):
                    errs = [b["proj"][s] - actual[w][s] for s in sids[:2 * n] if s in b["proj"] and s in actual[w]]
                    if errs:
                        row[who][pos]["miss"] = round(sum(abs(e) for e in errs) / len(errs), 1)
                        row[who][pos]["bias"] = round(sum(errs) / len(errs), 1)
        weeks.append(row)
    return {"weeks": weeks, "top": SCORE_TOP}
