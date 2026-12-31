import contextlib
import io
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import recruit


class RecruitTests(unittest.TestCase):
    def test_decisions_are_separate(self):
        dev = dict(pairs={"3": dict(changed_pct=4, only_first=80, only_second=80, changed=160),
                          "5": dict(changed_pct=5, only_first=160, only_second=40, changed=200)},
                   runs={"3": dict(win=800), "5": dict(win=880)})
        self.assertEqual(recruit.screen(dev), "5")
        dev["pairs"]["5"]["only_second"] = 39
        self.assertIsNone(recruit.screen(dev))
        fresh = dict(pairs={"3": dict(p=.001, win_difference_pp=-.5),
                            "5": dict(p=.025, win_difference_pp=.4)})
        self.assertEqual(recruit.select(dev, fresh), "4")
        fresh["pairs"]["5"]["p"] = .024
        self.assertEqual(recruit.select(dev, fresh), "5")
        fresh["pairs"]["3"]["win_difference_pp"] = 1
        self.assertEqual(recruit.select(dev, fresh), "5")
        dev["runs"]["3"]["win"] = 880
        self.assertEqual(recruit.select(dev, fresh), "4")

    def test_log_guards(self):
        r = dict(seed=2100314, turn=136, first_muster=44, first_peace_muster=125,
                 muster_count=23, peace_count=1, peace_towns=7, taken=1, combined_supply=0,
                 combined_turn=0, cities50=4, first_four=42)
        r.update({f"{k}{i}": 1 for i in range(8) for k in ("eligible", "joint")})
        recruit.check([r], 4)
        for bad in (dict(peace_towns=3), dict(taken=0), dict(first_four=51),
                    dict(first_peace_muster=42), dict(combined_turn=61,combined_supply=47)):
            with self.assertRaises(ValueError):
                recruit.check([r | bad], 4)

    def test_schedule(self):
        seen = set(range(2700000,2712000))
        for seed, n in (*recruit.BATCHES.values(), *recruit.QUICK.values()):
            ids = range(seed, seed+n)
            self.assertTrue(seen.isdisjoint(ids))
            seen.update(ids)

    def test_trials(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            path = Path(tmp)
            a = recruit.evaluate(path, 1, False)
            b = recruit.evaluate(path/"again", 2, False)
            self.assertEqual((a["maps"], a["games"]), (75,225))
            self.assertIsNone(a["selected"])
            expected = vars(recruit.arena.load_plans()["53"])
            for name,group in a["batches"].items():
                for k,r in group["runs"].items():
                    self.assertEqual(r["plan"], expected | dict(recruit_at=int(k)))
                    self.assertEqual(r["csv_sha256"], b["batches"][name]["runs"][k]["csv_sha256"])
                for k,p in group["pairs"].items():
                    self.assertEqual(p["only_first"]-p["only_second"],
                                     group["runs"][k]["win"]-group["runs"]["4"]["win"])
            recruit.write_report(path)
            self.assertNotIn("__DATA__", (path/"report.html").read_text(encoding="utf-8"))
            (path/"dev_3.csv").write_text("changed", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Changed CSV"):
                recruit.write_report(path)
