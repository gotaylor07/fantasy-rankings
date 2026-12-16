import time
import unittest

from rankings.claude import build, db
from rankings.claude.model import Ridge, spearman


class ScoringTests(unittest.TestCase):
    def test_full_ppr_from_raw_numbers(self):
        st = {"rec": 6, "rec_yd": 85, "rec_td": 1, "rush_yd": 10, "fum_lost": 1}
        self.assertAlmostEqual(db.ppr_points(st, "WR"), 6 + 8.5 + 6 + 1 - 2)
        self.assertAlmostEqual(db.ppr_points({"pass_yd": 250, "pass_td": 2, "pass_int": 1}, "QB"), 10 + 8 - 2)

    def test_kicker_and_defense(self):
        self.assertEqual(db.ppr_points({"fgm": 2, "fga": 3, "fgm_50p": 1, "xpm": 3, "xpa": 3}, "K"), 6 + 2 + 3 - 1)
        self.assertEqual(db.ppr_points({"pts_allow": 0, "sack": 3, "int": 1}, "DEF"), 10 + 3 + 2)


class ModelTests(unittest.TestCase):
    def test_ridge_recovers_a_linear_rule(self):
        xs = [[i, (i * 7) % 5] for i in range(40)]
        ys = [2 * a - 3 * b + 1 for a, b in xs]
        m = Ridge(0.0001).fit(xs, ys)
        self.assertAlmostEqual(m.predict([10, 2]), 15, places=2)

    def test_spearman(self):
        self.assertAlmostEqual(spearman([1, 2, 3, 4], [10, 20, 30, 40]), 1.0)
        self.assertAlmostEqual(spearman([1, 2, 3, 4], [4, 3, 2, 1]), -1.0)


class BuildTests(unittest.TestCase):
    def test_implied_totals_from_spread_and_total(self):
        games = {"KC": {"13": ["DEN", "2026-12-06"]}}
        out = build.implied_totals({"odds": {"1": {"details": "KC -3.5", "ou": 44.5}}}, games, 13)
        self.assertEqual(out, {"KC": 24.0, "DEN": 20.5})

    def test_play_chance(self):
        q = {"i": "Questionable"}
        self.assertEqual(build._play_chance(q, 13, 13, None, 0.9), 0.75)      # this week: the injury report
        self.assertEqual(build._play_chance(q, 14, 13, None, 0.9), 0.9)       # later: availability history
        ir = {"i": "IR"}
        self.assertEqual(build._play_chance(ir, 15, 13, None, 0.9), 0.0)      # IR is at least four games
        self.assertEqual(build._play_chance(ir, 17, 13, 16, 0.9), 0.9)        # back from his return week on
        self.assertEqual(build._play_chance({"inj": {"play": 40}}, 13, 13, None, 0.9), 0.4)


class OpeningTests(unittest.TestCase):
    def setUp(self):
        from rankings.claude.db import COLS
        from rankings.claude.features import Index
        def row(pid, w, touches):
            r = dict.fromkeys(COLS, 0)
            r.update(pid=pid, pos="RB", team="TB", opp="NO", week=w, date="2026-10-01", pts=touches, rush_att=touches, off_snp=touches, tm_off_snp=60)
            return [r[c] for c in COLS]
        self.index = Index({2026: [row(p, w, t) for w in range(1, 5) for p, t in (("lead", 20), ("a", 3), ("b", 2), ("c", 0))]}, {})

    def test_next_in_line_gets_the_missing_backs_touches(self):
        left, place, by = self.index.opening("a", 2026, 5, "TB", {"a", "b", "c"})
        self.assertEqual((round(left), place, list(by)), (20, 1, ["lead"]))
        self.assertEqual(self.index.opening("b", 2026, 5, "TB", {"a", "b", "c"})[1], 2)
        self.assertEqual(self.index.opening("a", 2026, 5, "TB", {"lead", "a", "b", "c"})[0], 0.0)   # he's playing

    def test_depth_chart_only_settles_near_ties(self):
        self.assertEqual(self.index.opening("b", 2026, 5, "TB", {"a", "b", "c"}, {"b": 0, "a": 1})[1], 1)
        self.assertEqual(self.index.opening("c", 2026, 5, "TB", {"a", "b", "c"}, {"c": 0, "a": 1, "b": 2})[1], 3)


class QBTests(unittest.TestCase):
    def test_qb_adjustment_both_ways_and_capped(self):
        f = {"qb_hist": -1.0}
        self.assertAlmostEqual(build._qb_adjust("WR", f, 0.0), 1 + build.QB_EFFECT["WR"])       # backup -> average QB
        self.assertAlmostEqual(build._qb_adjust("WR", f, -2.0), 1 - build.QB_EFFECT["WR"])      # downgrade
        self.assertEqual(build._qb_adjust("WR", f, 9.0), 1 + build.QB_LIMIT)
        self.assertEqual(build._qb_adjust("QB", f, 2.0), 1.0)

    def test_dynasty_production_is_qb_neutral(self):
        from rankings.claude import dynasty
        self.assertGreater(dynasty.qb_factor("WR", 1.0), 1.0)
        self.assertLess(dynasty.qb_factor("WR", -1.0), 1.0)
        self.assertEqual(dynasty.qb_factor("QB", -1.0), 1.0)


class ScheduleTests(unittest.TestCase):
    def test_schedule_marks_home_and_away(self):
        import tempfile
        from pathlib import Path
        from unittest import mock
        feed = [{"week": 1, "home": "BUF", "away": "NE", "status": "complete"}]
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(db, "DB_DIR", Path(tmp)):
            out = db.schedule(2013, fetch=lambda s: feed)
        self.assertEqual(out, {(1, "BUF"): True, (1, "NE"): False})

    def test_current_season_stops_at_finished_weeks(self):
        import tempfile
        from pathlib import Path
        from unittest import mock
        row = lambda d: {"player_id": "1", "player": {"position": "RB"}, "team": "KC", "date": d, "stats": {"gp": 1, "rush_yd": 50}}
        feed = lambda s, w: [row(f"2026-11-{10 + w:02d}")]
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(db, "DB_DIR", Path(tmp)):
            self.assertEqual(len(db.load_season(2026, 3, fetch=feed)), 3)
            self.assertEqual(len(db.load_season(2026, 2, fetch=feed)), 2)   # a later week cached earlier isn't counted
        # A week first fetched mid-week (only Thursday's game) is fetched again once it's over; a final one isn't.
        calls = []
        def partial(s, w):
            calls.append(w)
            return [row("2026-11-12")] + ([row("2026-11-15")] if len(calls) > 1 else [])
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(db, "DB_DIR", Path(tmp)):
            with mock.patch.object(db.time, "time", return_value=time.mktime((2026, 11, 13, 12, 0, 0, 0, 0, -1))):
                self.assertEqual(len(db.load_season(2026, 1, fetch=partial)), 1)
            with mock.patch.object(db.time, "time", return_value=time.mktime((2026, 11, 22, 12, 0, 0, 0, 0, -1))):
                self.assertEqual(len(db.load_season(2026, 1, fetch=partial)), 2)
                self.assertEqual(len(db.load_season(2026, 1, fetch=partial)), 2)
            self.assertEqual(calls, [1, 1])
        self.assertEqual(len(db.played_this_week(2026, 4, "2026-11-15", fetch=feed)), 1)   # played on the 14th
        self.assertEqual(db.played_this_week(2026, 4, "2026-11-14", fetch=feed), [])
        self.assertEqual(db.played_this_week(2026, 4, "2026-11-15", fetch=lambda s, w: 1 / 0), [])

    def test_every_position_has_an_opponent_measure(self):
        from rankings.claude import features
        for pos in build.POSITIONS:
            names = features.feature_names(pos)
            self.assertIn("home", names)
            self.assertTrue(set(names) & {"opp_def", "opp_ratio"})


class InjuryTests(unittest.TestCase):
    def test_play_chance_from_history(self):
        from rankings.players import chance_to_play
        note = "Burrow (ankle) was listed as a limited participant on Wednesday's practice report."
        self.assertEqual(chance_to_play("Questionable", note, None, None, 25.0), 77)   # star, limited
        self.assertEqual(chance_to_play("Questionable", note, None, None, 5.0), 59)    # depth player, limited
        self.assertEqual(chance_to_play("Questionable", "did not practice", None, None, 25.0), 52)
        self.assertEqual(chance_to_play("Doubtful", "", None, None, 25.0), 2)
        self.assertEqual(chance_to_play("Questionable", note, "2026-12-20", "2026-12-07", 25.0), 5)   # back after the game

    def test_team_qb_start_chances_add_up(self):
        class Idx:
            starter, team_games, games = {}, {}, {}
            def qb_quality(self, *a):
                return 0.0
        P = {"a": {"p": "QB", "t": "CIN", "n": "A", "i": "Questionable", "inj": {"play": 77}},
             "b": {"p": "QB", "t": "CIN", "n": "B"}}
        build.QBSituation(P, Idx(), 2026, 13, {"CIN": {"13": ["PIT", "2026-12-07"]}}, {}, {})
        self.assertEqual(P["a"]["qbs"] + P["b"]["qbs"], 100)
        self.assertGreater(P["a"]["qbs"], P["b"]["qbs"])


class TuningTests(unittest.TestCase):
    def test_runs_once_per_new_week(self):
        from rankings.claude import tuning
        self.assertTrue(tuning.due({"tuned_through": "2026-11"}, 2026, 13))
        self.assertFalse(tuning.due({"tuned_through": "2026-12"}, 2026, 13))

    def test_change_needs_average_gain_and_most_seasons(self):
        from rankings.claude import tuning
        gain, wins, n = tuning._compare([0.30, 0.30, 0.30, 0.30], [0.36, 0.29, 0.29, 0.29])   # one lucky season
        self.assertFalse(gain >= tuning.MIN_GAIN and wins >= tuning.MIN_WINS)
        gain, wins, n = tuning._compare([0.30, 0.30, 0.30, 0.30], [0.31, 0.31, 0.31, 0.30])   # small but steady
        self.assertTrue(gain >= tuning.MIN_GAIN and wins >= tuning.MIN_WINS)

    def test_settings_choose_features(self):
        from rankings.claude import features
        off = features.feature_names("WR", {"opponent": "none", "home": False})
        self.assertNotIn("home", off)
        self.assertNotIn("opp_def", off)


class StarTests(unittest.TestCase):
    def test_star_premium_needs_a_top3_season_and_fades_with_age(self):
        from rankings.claude import dynasty
        young = {"age": 24.0}      # age next season
        self.assertEqual(dynasty.star_premium("WR", young, 2), dynasty.STAR_PREMIUM)
        self.assertEqual(dynasty.star_premium("WR", young, 4), 0.0)       # not a top-3 season
        self.assertEqual(dynasty.star_premium("WR", young, None), 0.0)
        self.assertEqual(dynasty.star_premium("WR", {"age": 31.0}, 1), round(dynasty.STAR_PREMIUM / 2, 3))   # 30 now: halfway
        self.assertEqual(dynasty.star_premium("QB", {"age": 34.3}, 3), 0.0)   # a 33-year-old QB is valued on points alone


class PedigreeTests(unittest.TestCase):
    def test_draft_weight_shrinks_as_he_plays(self):
        from rankings.claude import dynasty
        self.assertEqual(dynasty.pedigree_weight(0, 1), 1.0)
        self.assertAlmostEqual(dynasty.pedigree_weight(17, 2), 0.5)
        self.assertEqual(dynasty.pedigree_weight(0, dynasty.PEDIGREE_YEARS + 1), 0.0)

    def test_draft_curve_values_high_picks_more(self):
        from rankings.claude import dynasty
        picks = {f"p{i}": (2015, i) for i in range(1, 61)}
        pos_of = {k: "QB" for k in picks}
        pts = {(k, 2015 + j): 300.0 / (pk ** 0.5) for k, (_, pk) in picks.items() for j in range(5)}
        curve = dynasty.draft_curve(picks, pos_of, pts, 2025)
        first, later = dynasty.pedigree_path(curve, "QB", 1, 1), dynasty.pedigree_path(curve, "QB", 50, 1)
        self.assertGreater(first[0], later[0])


class RisingStarTests(unittest.TestCase):
    def test_young_first_round_pick_with_a_top8_season(self):
        from rankings.claude import dynasty
        f = {"age": 26.0}          # age at the start of next season: 25 this season
        self.assertEqual(dynasty.rising_premium("QB", f, 7, 1), dynasty.STAR_PREMIUM)
        self.assertEqual(dynasty.rising_premium("QB", f, 7, 40), 0.0)        # not a first-round pick
        self.assertEqual(dynasty.rising_premium("QB", f, 12, 1), 0.0)        # no top-8 season
        self.assertEqual(dynasty.rising_premium("QB", f, 2, 1), 0.0)         # already a star
        self.assertEqual(dynasty.rising_premium("QB", {"age": 28.5}, 7, 1), 0.0)   # 27.5 this season: too old


class TailTests(unittest.TestCase):
    def test_young_players_keep_more_value_after_year_five(self):
        from rankings.claude import dynasty
        flat = {a: 0.0 for a in range(18, 46)}
        falling = {a: (-0.15 * (a - 33) if a > 33 else 0.0) for a in range(18, 46)}
        models = {"curves": {"QB": {a: (flat[a] if a < 33 else falling[a]) for a in range(18, 46)}}}
        path = [(k, 18.0, 0.8) for k in range(1, 6)]
        young = dynasty.tail_points(models, "QB", {"age": 26.0}, path)    # 30-32 after year five
        old = dynasty.tail_points(models, "QB", {"age": 33.0}, path)      # 37-39 after year five
        self.assertEqual(len(young), dynasty.TAIL_YEARS)
        self.assertGreater(sum(young), sum(old))


class InjuryHistoryTests(unittest.TestCase):
    def test_one_off_vs_injury_prone(self):
        from rankings.claude import dynasty
        self.assertEqual(dynasty.injury_history({2024: 0.94, 2025: 0.25, 2026: 1.0}), ("one-off", 0.97))
        self.assertEqual(dynasty.injury_history({2024: 0.5, 2025: 0.6, 2026: 1.0})[0], "prone")
        self.assertEqual(dynasty.injury_history({2026: 0.5}), (None, None))      # a rookie's partial year
        self.assertEqual(dynasty.injury_history({2025: 1.0, 2026: 0.9}), (None, None))

    def test_rising_star_needs_a_steady_two_years(self):
        from rankings.claude import dynasty
        f = {"age": 26.0}
        self.assertEqual(dynasty.rising_premium("QB", f, 7, 1, [7, 7]), dynasty.STAR_PREMIUM)
        self.assertEqual(dynasty.rising_premium("QB", f, 5, 2, [5, 21]), 0.0)   # one hot year after a poor one


class ValueRuleTests(unittest.TestCase):
    def test_backup_factor(self):
        from rankings.claude import dynasty
        self.assertAlmostEqual(dynasty.backup_factor(0.69, 0.51, 12.8, 17.5), 0.51 / 0.69)   # fill-in, starter back
        self.assertEqual(dynasty.backup_factor(0.69, 0.51, 18.0, 12.0), 1.0)                 # he still leads in touches
        self.assertEqual(dynasty.backup_factor(0.40, 0.25, 5.0, 15.0), 1.0)                  # never had a real role
        self.assertEqual(dynasty.backup_factor(0.90, 0.20, 3.0, 20.0), dynasty.BACKUP_FLOOR)

    def test_win_now_premium(self):
        from rankings.claude import dynasty
        self.assertEqual(dynasty.win_now_premium("RB", {"age": 28.2}, [8, 6]), dynasty.WIN_NOW_PREMIUM)
        self.assertEqual(dynasty.win_now_premium("RB", {"age": 28.2}, [8]), 0.0)          # needs two seasons
        self.assertEqual(dynasty.win_now_premium("RB", {"age": 28.2}, [12, 6]), 0.0)
        self.assertEqual(dynasty.win_now_premium("QB", {"age": 35.0}, [2, 3]), 0.0)       # 34 this season
        self.assertEqual(dynasty.win_now_premium("WR", {"age": 28.7}, [3, 14, 6]), dynasty.WIN_NOW_PREMIUM)  # one down year
        self.assertEqual(dynasty.win_now_premium("WR", {"age": 28.7}, [14, 3, 6]), 0.0)   # must be top 8 now
        self.assertEqual(dynasty.win_now_premium("RB", {"age": 27.1}, [2, 31, 13], new_team=True), dynasty.WIN_NOW_PREMIUM)
        self.assertEqual(dynasty.win_now_premium("RB", {"age": 27.1}, [2, 31, 13]), 0.0)
        self.assertEqual(dynasty.win_now_premium("RB", {"age": 27.1}, [6, 31], new_team=True), 0.0)   # top 3 with the new team


if __name__ == "__main__":
    unittest.main()
