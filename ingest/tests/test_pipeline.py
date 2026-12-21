"""Run with:  python -m unittest discover -s ingest/tests -t .   (or: pytest ingest/tests)"""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from ingest import export, make_sample, normalize


class SamplePipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        make_sample.make(root / "raw", 2019, 2023)
        cls.con = normalize.build(root / "raw", root / "league.db")
        cls.data = export.build_all(cls.con)
        export.write(cls.data, root / "out")
        cls.out = root / "out"

    @classmethod
    def tearDownClass(cls):
        cls.con.close()
        cls.tmp.cleanup()

    def test_records_match_espn(self):
        for season, page in self.data["seasons"].items():
            for r in page["standings"]:
                e = r["espn"]
                self.assertEqual((r["w"], r["l"], r["t"]), (e["w"], e["l"], e["t"]), (season, r["team"]))
                self.assertAlmostEqual(r["pf"], e["pf"], places=1)
                self.assertAlmostEqual(r["pa"], e["pa"], places=1)

    def test_h2h_sums_to_overall(self):
        m = self.data["h2h"]["matrix"]
        for a in self.data["alltime"]:
            cells = m[a["owner"]].values()
            self.assertEqual(sum(c["w"] for c in cells), a["w"])
            self.assertEqual(sum(c["l"] for c in cells), a["l"])
            self.assertEqual(sum(c["po_w"] for c in cells), a["po_w"])

    def test_h2h_is_symmetric(self):
        m = self.data["h2h"]["matrix"]
        for a, row in m.items():
            for b, c in row.items():
                self.assertEqual(c["w"], m[b][a]["l"])

    def test_all_play_expected_wins_total(self):
        for season, page in self.data["seasons"].items():
            n = len(page["standings"])
            total = sum(r["exp_w"] for r in page["standings"])
            self.assertAlmostEqual(total, page["reg_weeks"] * n / 2, delta=0.1)

    def test_one_champion_per_season(self):
        self.assertEqual(len(self.data["awards"]), 5)
        self.assertEqual(sum(a["titles"] for a in self.data["alltime"]), 5)
        for aw in self.data["awards"]:
            ranks = {r["owner"]: r["rank"] for r in self.data["seasons"][aw["season"]]["standings"]}
            self.assertEqual(ranks[aw["champion"]], 1)

    def test_trades_have_two_sides(self):
        trades = self.data["transactions"]["trades"]
        self.assertTrue(trades)
        for t in trades:
            self.assertEqual(len(t["sides"]), 2)
            self.assertTrue(all(s["received"] and s["sent"] for s in t["sides"]))

    def test_draft_value(self):
        d = self.data["drafts"][2021]
        self.assertEqual(len(d["picks"]), 150)
        self.assertTrue(all(p["pos_finish"] for p in d["picks"] if p["pts"] is not None))

    def test_no_member_ids_published(self):
        for f in self.out.glob("*.json"):
            text = f.read_text(encoding="utf-8")
            self.assertNotIn("{0000", text, f.name)
            self.assertNotIn("-0000-0000-", text, f.name)


class EdgeCases(unittest.TestCase):
    def _league(self, schedule):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        sd = Path(tmp.name) / "raw" / "2015"
        sd.mkdir(parents=True)
        teams = [{"id": i, "name": f"T{i}", "owners": ["{A%d}" % i], "rankCalculatedFinal": i,
                  "playoffSeed": i, "record": {"overall": {}}} for i in (1, 2, 3)]
        league = {"teams": teams, "members": [], "settings": {"scheduleSettings": {
            "matchupPeriodCount": 2, "playoffTeamCount": 2}}, "status": {"isActive": False}}
        (sd / "league.json").write_text(json.dumps(league))
        (sd / "matchups.json").write_text(json.dumps({"schedule": schedule}))
        con = normalize.build(Path(tmp.name) / "raw", Path(tmp.name) / "db.sqlite")
        self.addCleanup(con.close)
        return export.build_all(con)

    def test_tie_and_bye_and_untiered_playoff(self):
        data = self._league([
            {"id": 1, "matchupPeriodId": 1, "home": {"teamId": 1, "totalPoints": 100},
             "away": {"teamId": 2, "totalPoints": 100}, "winner": "TIE"},
            {"id": 2, "matchupPeriodId": 1, "home": {"teamId": 3, "totalPoints": 90}, "winner": "UNDECIDED"},
            {"id": 3, "matchupPeriodId": 3, "home": {"teamId": 1, "totalPoints": 120},
             "away": {"teamId": 2, "totalPoints": 80}, "winner": "HOME"},
            {"id": 4, "matchupPeriodId": 3, "home": {"teamId": 3, "totalPoints": 50},
             "away": {"teamId": 2, "totalPoints": 40}, "winner": "HOME"},
        ])
        st = {r["team"]: r for r in data["seasons"][2015]["standings"]}
        self.assertEqual((st["T1"]["w"], st["T1"]["t"]), (0, 1))
        self.assertEqual(st["T1"]["po_w"], 1)        # seed 1 v seed 2 -> winners bracket
        self.assertEqual(st["T3"]["po_w"], 0)        # seed 3 game -> consolation, not counted
        self.assertEqual(data["awards"][0]["champion_team"], "T1")


if __name__ == "__main__":
    unittest.main()
