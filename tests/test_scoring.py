import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from rankings import leagues, players, site

NODE = shutil.which("node")


class ScoringJsTests(unittest.TestCase):
    @unittest.skipUnless(NODE, "node isn't installed")
    def test_scoring_js(self):
        run = subprocess.run([NODE, "--test", str(Path(__file__).with_name("scoring.test.js"))], capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)

    @unittest.skipUnless(NODE, "node isn't installed")
    def test_page_scripts_parse(self):
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / "index.html"
            site.render({"sport": "football"}, page)
            scripts = re.findall(r"<script>(.*?)</script>", page.read_text(encoding="utf-8"), re.S)
            self.assertTrue(any("const Scoring" in s for s in scripts))
            for s in scripts:
                run = subprocess.run([NODE, "--check", "-"], input=s, capture_output=True, text=True)
                self.assertEqual(run.returncode, 0, run.stderr)


class WeekStatsTests(unittest.TestCase):
    def test_week_row_keeps_what_leagues_score(self):
        row = players.week_row({"gp": 1, "rush_yd": 88.0, "rec": 0, "pts_ppr": 14.799999, "pos_rank_ppr": 4, "off_snp": 40, "rush_ypa": 5.2})
        self.assertEqual(dict(zip(row[::2], row[1::2])), {"rush_yd": 88, "pts_ppr": 14.8})

    def test_weeks_go_in_their_own_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / "index.html"
            site.render({"sport": "football"}, page, None, {"1": {"9": ["rush_yd", 88]}})
            js = (Path(tmp) / "index.weeks.js").read_text()
            self.assertEqual(json.loads(js[len("window.WEEK_STATS = "):-2]), {"1": {"9": ["rush_yd", 88]}})
            self.assertIn('"weeks_file":"index.weeks.js"', page.read_text(encoding="utf-8"))
            self.assertNotIn("/*__SCORING__*/", page.read_text(encoding="utf-8"))

    def test_no_weeks_no_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / "basketball.html"
            site.render({"sport": "basketball"}, page)
            self.assertFalse((Path(tmp) / "basketball.weeks.js").exists())
            self.assertNotIn('"weeks_file"', page.read_text(encoding="utf-8"))


class EspnScoringTests(unittest.TestCase):
    def test_position_overrides_are_kept(self):
        raw = {"settings": {"scoringSettings": {"scoringItems": [{"statId": 53, "points": 1, "pointsOverrides": {"6": 1.5}, "x": 1}, {"statId": 42, "points": 0.1}]}}}
        self.assertEqual(leagues.trim_espn(raw)["settings"]["scoringSettings"]["scoringItems"],
                         [{"statId": 53, "points": 1, "pointsOverrides": {"6": 1.5}}, {"statId": 42, "points": 0.1, "pointsOverrides": {}}])


if __name__ == "__main__":
    unittest.main()
