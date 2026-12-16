"""Turn the raw box-score database into model features.

Everything for a game is built only from games before it, so the same code makes the
training set (every past game) and the inputs for upcoming games.
"""
from __future__ import annotations

from bisect import bisect_left
from collections import defaultdict
from datetime import date

from .db import COLS

C = {c: i for i, c in enumerate(COLS)}
SKILL = ("QB", "RB", "WR", "TE")
DECAY = 0.94         # default weight of each older game relative to the next newer one (tuning.py adjusts it)
TEAM_DECAY = 0.8     # the same, for team and defense averages
PRIOR_SEASON = 0.6   # extra weight cut for games from earlier seasons
WINDOW = 16          # games looked back over
TEAM_WINDOW = 8

# Model inputs, in order. Shares are of the player's team's total in the same games.
FEATURES = [
    "pts", "prev_ppg", "snap", "tgt", "tgt_sh", "rush", "rush_sh", "air_sh", "rz", "pass_att", "yds", "tds",
    "team_pts", "pts_x_team", "games", "age", "pts3", "snap3", "touch3",
]
HOME = ["home", "pts_x_home"]
# Running backs only: the touches per game left behind by teammates who are now missing, if he's next in line, second, or lower.
OPEN = ["open1", "open2", "open3"]
NEAR_TIE = 4.0   # backs this close in recent touches are ordered by the depth chart; otherwise the busier one is next in line
# Ways to measure the opponent. Which one each position uses is a tuned setting (tuning.py).
OPPONENT_OPTIONS = {
    "none": [], "overall": ["opp_def", "pts_x_oppdef"], "position": ["opp_ratio", "pts_x_opp"],
    "both": ["opp_ratio", "pts_x_opp", "opp_def", "pts_x_oppdef"],
}
# Starting settings per position, from the 2023-2026 backtests; tuning.py moves them when history says to.
#   alpha: how strongly projections are pulled toward typical outcomes; opponent: see above; home: use home/away;
#   exit: weight of a game he left early (snap share under half his usual), 1 = like any game, 0 = ignored.
DEFAULT_POSITION = {
    "QB": {"alpha": 20.0, "opponent": "overall", "home": True, "exit": 1.0},
    "RB": {"alpha": 20.0, "opponent": "overall", "home": True, "exit": 1.0},
    "WR": {"alpha": 20.0, "opponent": "overall", "home": True, "exit": 1.0},
    "TE": {"alpha": 20.0, "opponent": "overall", "home": True, "exit": 1.0},
    "K": {"alpha": 20.0, "opponent": "both", "home": True, "exit": 1.0},
    "DEF": {"alpha": 20.0, "opponent": "position", "home": True, "exit": 1.0},
}


def feature_names(pos: str, cfg: dict | None = None) -> list:
    cfg = cfg or DEFAULT_POSITION[pos]
    return FEATURES + (OPEN if pos == "RB" else []) + (HOME if cfg.get("home", True) else []) + OPPONENT_OPTIONS[cfg.get("opponent", "overall")]
# Also computed for every game but applied separately (build.QB_EFFECT), because QB changes are too rare for
# the regression to weigh them properly: qb_hist (QB quality he's had), qb_now (the QB he'll have), qb_change.
QB_WINDOW = 32        # a QB's quality is judged on his last 32 games...
QB_PRIOR_ATT = 200    # ...plus 200 attempts at the level of an unproven QB, so a few games can't swing it far
QB_PRIOR_LEVEL = -1.0 # unproven QBs (backups, rookies) have historically passed about this far below league average


def _f(row, col):
    return float(row[C[col]] or 0)


class Index:
    """Per-player game lists and per-team context, for every season in the database."""

    def __init__(self, db: dict, birth: dict, schedule: dict | None = None, decay: float = DECAY,
                 exit_weight: dict | None = None):
        self.birth = birth
        self.decay = decay                             # weight of each older game (tuned)
        self.exit_weight = exit_weight or {}           # pos -> weight of games he left early (tuned)
        self.schedule = schedule or {}                 # season -> {(week, team): True if home}
        self.games = defaultdict(list)                 # pid -> [(season, week, row)] in order
        team_tot = defaultdict(lambda: defaultdict(float))   # (s, w, team) -> totals
        self.team_pts = {}                             # (s, w, team) -> points scored
        allow = defaultdict(float)                     # (s, w, defense, pos) -> points allowed
        played = set()                                 # (s, w, team) with a game
        self.pos_of = {}
        self.room = defaultdict(dict)                  # (s, w, team) -> {running back: touches}
        self._usage = {}
        self.def_allow = {}                            # (s, w, defense) -> points it allowed
        for s in sorted(db):
            for r in db[s]:
                pid, pos, team, opp, w = r[C["pid"]], r[C["pos"]], r[C["team"]], r[C["opp"]], r[C["week"]]
                self.games[pid].append((s, w, r))
                self.pos_of[pid] = pos
                played.add((s, w, team))
                allow[(s, w, opp, pos)] += r[C["pts"]]
                if pos == "RB":
                    self.room[(s, w, team)][pid] = _f(r, "rush_att") + _f(r, "rec_tgt")
                if pos == "DEF":
                    self.team_pts[(s, w, opp)] = _f(r, "pts_allow")
                    self.def_allow[(s, w, team)] = _f(r, "pts_allow")
                    continue
                t = team_tot[(s, w, team)]
                for k in ("rec_tgt", "rush_att", "rec_air_yd", "pass_att"):
                    t[k] += _f(r, k)
                t["rz"] += _f(r, "rush_rz_att") + _f(r, "rec_rz_tgt")
        for g in self.games.values():
            g.sort(key=lambda x: (x[0], x[1]))
        self.game_keys = {pid: [(a, b) for a, b, _ in g] for pid, g in self.games.items()}
        self.team_tot = team_tot
        # Team games in order, for trailing team averages.
        self.team_games = defaultdict(list)
        for (s, w, team) in sorted(played):
            self.team_games[team].append((s, w))
        self.allow = allow
        # League average points allowed to each position per team-game, by season.
        tot, cnt = defaultdict(float), defaultdict(int)
        for (s, w, d, pos), v in allow.items():
            tot[(s, pos)] += v
        for (s, w, team) in played:
            for pos in SKILL + ("K", "DEF"):
                cnt[(s, pos)] += 1
        self.league_allow = {k: tot[k] / cnt[k] for k in tot if cnt.get(k)}
        self.seasons = sorted(db)
        # Starting QB of each team-game (most pass attempts) and each QB's game-by-game passing value.
        starter = {}
        qb_rate = defaultdict(lambda: [0.0, 0.0])
        for s_ in sorted(db):
            for r in db[s_]:
                if r[C["pos"]] != "QB" or not _f(r, "pass_att"):
                    continue
                key = (s_, r[C["week"]], r[C["team"]])
                if key not in starter or _f(r, "pass_att") > starter[key][1]:
                    starter[key] = (r[C["pid"]], _f(r, "pass_att"))
                qb_rate[s_][0] += _qb_value(r)
                qb_rate[s_][1] += _f(r, "pass_att")
        self.starter = {k: v[0] for k, v in starter.items()}
        self.league_qb = {k: v[0] / v[1] for k, v in qb_rate.items() if v[1]}
        self._qbq = {}

    # ------------------------------------------------------------------ quarterbacks

    def qb_quality(self, pid, s, w):
        """Adjusted yards per pass attempt over the QB's last QB_WINDOW games before (s, w), pulled toward league average."""
        if not pid:
            return None
        key = (pid, s, w)
        if key in self._qbq:
            return self._qbq[key]
        games = self.games.get(pid, [])
        i = bisect_left(self.game_keys.get(pid, []), (s, w))
        val = att = 0.0
        for gs, gw, r in games[max(0, i - QB_WINDOW):i]:
            val += _qb_value(r)
            att += _f(r, "pass_att")
        lg = self.league_qb.get(s) or self.league_qb.get(s - 1) or 6.0
        q = (val + QB_PRIOR_ATT * (lg + QB_PRIOR_LEVEL)) / (att + QB_PRIOR_ATT) - lg   # 0 = league average
        self._qbq[key] = q
        return q

    def game_qb(self, s, w, team):
        """Quality of the QB who started this team-game (as known before it), or None."""
        pid = self.starter.get((s, w, team))
        return self.qb_quality(pid, s, w) if pid else None

    # ------------------------------------------------------------------ running back rooms

    def rb_usage(self, pid, s, w):
        """Recent touches before (s, w), for ordering a team's backs: last-three average plus the longer weighted one."""
        key = (pid, s, w)
        if key not in self._usage:
            i = bisect_left(self.game_keys.get(pid, []), (s, w))
            hist = self.games.get(pid, [])[max(0, i - WINDOW):i]
            t = [_f(r, "rush_att") + _f(r, "rec_tgt") for _, _, r in hist]
            wts = [self.decay ** k * (PRIOR_SEASON if g[0] != s else 1) for k, g in enumerate(reversed(hist))][::-1]
            self._usage[key] = sum(t[-3:]) / len(t[-3:]) + sum(a * b for a, b in zip(wts, t)) / sum(wts) if t else None
        return self._usage[key]

    def opening(self, pid, s, w, team, now=None, depth=None):
        """(touches per game left by missing backs, his place in line, {missing back: touches}) for a running back.

        Counts touches in the games of his window this season, for this team, that went to backs not among `now` (those
        available for this game; for past games, whoever played). As he plays without them it fades and his own usage takes over."""
        now = set(self.room.get((s, w, team), ())) if now is None else set(now) | {pid}
        i = bisect_left(self.game_keys.get(pid, []), (s, w))
        hist = self.games.get(pid, [])[max(0, i - WINDOW):i]
        gone, den = defaultdict(float), 0.0
        for k, (gs, gw, r) in enumerate(reversed(hist)):
            wt = self.decay ** k * (PRIOR_SEASON if gs != s else 1)
            den += wt
            if now and gs == s and r[C["team"]] == team:
                for q, t in self.room[(gs, gw, team)].items():
                    if q not in now and t:
                        gone[q] += wt * t
        if not gone:
            return 0.0, None, {}
        use = {q: u for q in now for u in [self.rb_usage(q, s, w)] if u is not None}
        line = sorted(use, key=lambda q: (-use[q], q))
        if depth and len(line) > 1 and use[line[0]] - use[line[1]] < NEAR_TIE and depth.get(line[1], 99) < depth.get(line[0], 99):
            line[0], line[1] = line[1], line[0]
        gone = {q: t / den for q, t in gone.items()}
        return sum(gone.values()), line.index(pid) + 1, gone

    # ------------------------------------------------------------------ team context

    def _trailing(self, team, s, w, value):
        """Decay-weighted average of value(s, w) over the team's last TEAM_WINDOW games before (s, w)."""
        tg = self.team_games.get(team, [])
        i = bisect_left(tg, (s, w))
        gs = tg[max(0, i - TEAM_WINDOW):i]
        num = den = 0.0
        for k, (gs_, gw) in enumerate(reversed(gs)):
            v = value(gs_, gw)
            if v is None:
                continue
            wt = TEAM_DECAY ** k * (PRIOR_SEASON if gs_ != s else 1)
            num += wt * v
            den += wt
        return num / den if den else None

    def team_points(self, team, s, w):
        v = self._trailing(team, s, w, lambda a, b: self.team_pts.get((a, b, team)))
        return v if v is not None else 21.5

    def opp_defense(self, defense, s, w):
        """Points the defense has allowed per game over its last 16 games, relative to 21.5 (1.0 = average)."""
        tg = self.team_games.get(defense, [])
        i = bisect_left(tg, (s, w))
        vals = [self.def_allow[(a, b, defense)] for a, b in tg[max(0, i - 16):i] if (a, b, defense) in self.def_allow]
        return (sum(vals) / len(vals)) / 21.5 if vals else 1.0

    def opp_ratio(self, defense, pos, s, w):
        """How many points the defense has allowed to this position, relative to an average defense (1.0)."""
        lg = self.league_allow.get((s, pos)) or self.league_allow.get((s - 1, pos)) or 1
        v = self._trailing(defense, s, w, lambda a, b: self.allow.get((a, b, defense, pos)) if (a, b, defense) in self._played_set else None)
        if v is None:
            return 1.0
        # Shrink toward average: a few games say little about a defense.
        return 0.6 * v / lg + 0.4

    @property
    def _played_set(self):
        if not hasattr(self, "_ps"):
            self._ps = {(s, w, t) for t, gs in self.team_games.items() for (s, w) in gs}
        return self._ps

    # ------------------------------------------------------------------ player features

    def age(self, pid, on: date):
        bd = self.birth.get(pid)
        if not bd:
            return None
        try:
            y, m, d = map(int, bd.split("-"))
            return (on - date(y, m, d)).days / 365.25
        except ValueError:
            return None

    def features(self, pid, pos, s, w, team, opp, on: date, team_pts_override=None, qb_now=None,
                 rb_now=None, rb_depth=None):
        """Feature dict for pid's game in season s, week w (using only earlier games), or None if no history."""
        games = self.games.get(pid, [])
        i = bisect_left(self.game_keys.get(pid, []), (s, w))
        hist = games[max(0, i - WINDOW):i]
        if not hist:
            return None
        acc = defaultdict(float)
        den = 0.0
        qb_num = qb_den = 0.0
        shares = [_f(r, "off_snp") / _f(r, "tm_off_snp") for _, _, r in hist if _f(r, "tm_off_snp")]
        usual = sorted(shares)[len(shares) // 2] if shares else 0.0
        exit_wt = self.exit_weight.get(pos, 1.0)
        for k, (gs, gw, r) in enumerate(reversed(hist)):
            wt = self.decay ** k * (PRIOR_SEASON if gs != s else 1)
            if exit_wt != 1.0 and usual >= 0.5 and _f(r, "tm_off_snp") and _f(r, "off_snp") / _f(r, "tm_off_snp") < usual / 2:
                wt *= exit_wt
            den += wt
            tt = self.team_tot.get((gs, gw, r[C["team"]]), {})
            acc["pts"] += wt * r[C["pts"]]
            snaps = _f(r, "tm_off_snp")
            acc["snap"] += wt * (_f(r, "off_snp") / snaps if snaps else 0)
            acc["tgt"] += wt * _f(r, "rec_tgt")
            acc["tgt_sh"] += wt * (_f(r, "rec_tgt") / tt["rec_tgt"] if tt.get("rec_tgt") else 0)
            acc["rush"] += wt * _f(r, "rush_att")
            acc["rush_sh"] += wt * (_f(r, "rush_att") / tt["rush_att"] if tt.get("rush_att") else 0)
            acc["air_sh"] += wt * (_f(r, "rec_air_yd") / tt["rec_air_yd"] if tt.get("rec_air_yd") else 0)
            acc["rz"] += wt * (_f(r, "rush_rz_att") + _f(r, "rec_rz_tgt") + _f(r, "pass_rz_att"))
            acc["pass_att"] += wt * _f(r, "pass_att")
            acc["yds"] += wt * (_f(r, "pass_yd") / 4 + _f(r, "rush_yd") + _f(r, "rec_yd"))
            acc["tds"] += wt * (_f(r, "pass_td") / 2 + _f(r, "rush_td") + _f(r, "rec_td"))
            q = self.game_qb(gs, gw, r[C["team"]])
            if q is not None:
                qb_num += wt * q
                qb_den += wt
        f = {k: v / den for k, v in acc.items()}
        # Last three games, for role changes the longer average is slow to see.
        last = [r for gs, gw, r in hist[-3:]]
        f["pts3"] = sum(r[C["pts"]] for r in last) / len(last)
        f["snap3"] = sum(_f(r, "off_snp") / _f(r, "tm_off_snp") if _f(r, "tm_off_snp") else 0 for r in last) / len(last)
        f["touch3"] = sum(_f(r, "rush_att") + _f(r, "rec_tgt") for r in last) / len(last)
        prev = [g[2][C["pts"]] for g in games[:i] if g[0] == s - 1]
        f["prev_ppg"] = sum(prev) / len(prev) if len(prev) >= 4 else f["pts"]
        f["games"] = min(len(hist), WINDOW) / WINDOW
        tp = team_pts_override if team_pts_override is not None else self.team_points(team if pos != "DEF" else opp, s, w)
        f["team_pts"] = tp
        f["opp_ratio"] = self.opp_ratio(opp, pos, s, w)
        f["pts_x_opp"] = f["pts"] * (f["opp_ratio"] - 1)
        f["pts_x_team"] = f["pts"] * (tp / 21.5 - 1)
        a = self.age(pid, on)
        f["age"] = a if a is not None else 26.5
        # The QB he's had vs the QB he'll have: for a QB himself both are his own play.
        f["qb_hist"] = qb_num / qb_den if qb_den else 0.0
        if qb_now is None:
            qb_now = self.game_qb(s, w, team)   # training: whoever actually started
        f["qb_now"] = qb_now if qb_now is not None else f["qb_hist"]
        f["qb_change"] = f["qb_now"] - f["qb_hist"]
        if pos == "RB":
            left, place, f["open_by"] = self.opening(pid, s, w, team, rb_now, rb_depth)
            for n, name in enumerate(OPEN, 1):
                f[name] = left if place and min(place, 3) == n else 0.0
        h = self.schedule.get(s, {}).get((w, team))
        f["home"] = 0.0 if h is None else (1.0 if h else -1.0)
        f["pts_x_home"] = f["pts"] * f["home"]
        f["opp_def"] = self.opp_defense(opp, s, w) if pos != "DEF" else 1.0
        f["pts_x_oppdef"] = f["pts"] * (f["opp_def"] - 1)
        return f

    def training_rows(self, positions, seasons):
        """(pos, season, week, features, actual points) for every game in the given seasons."""
        out = []
        for pid, games in self.games.items():
            pos = self.pos_of.get(pid)
            if pos not in positions:
                continue
            for s, w, r in games:
                if s not in seasons:
                    continue
                day = _day(r, s)
                f = self.features(pid, pos, s, w, r[C["team"]], r[C["opp"]], day)
                if f is not None:
                    out.append((pos, s, w, pid, f, r[C["pts"]]))
        return out


def _qb_value(r):
    """Adjusted passing yards: yards + 20 per TD - 45 per interception (per attempt, this is ANY/A without sacks)."""
    return _f(r, "pass_yd") + 20 * _f(r, "pass_td") - 45 * _f(r, "pass_int")


def _day(row, season):
    d = row[C["date"]]
    try:
        y, m, dd = map(int, d.split("-"))
        return date(y, m, dd)
    except (ValueError, AttributeError):
        return date(season, 10, 15)


def vector(f: dict, pos: str, cfg: dict | None = None) -> list:
    return [f[k] for k in feature_names(pos, cfg)]
