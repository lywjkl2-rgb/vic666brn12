import contextlib
import copy
import io
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import supply


def outcomes(rows):
    return {key: [dict(seed=i, winner=0 if row[k] else 1) for i,row in enumerate(rows)]
            for k,key in enumerate("ABCD")}


class SupplyTests(unittest.TestCase):
    def test_four_way_pairing(self):
        # First map flips from a loss of one win to a gain of one. Second is unchanged.
        x = outcomes([(1,0,0,1), (0,1,0,1)])
        effect = supply.interaction(x)
        self.assertEqual(effect["effect_pp"], 100)
        self.assertEqual(effect["standard_error_pp"], 100)
        self.assertEqual(effect["differences"]["2"], 1)
        self.assertFalse(effect["excludes_zero"])
        x["A"].reverse()
        with self.assertRaises(ValueError):
            supply.interaction(x)
        x["A"].pop()
        with self.assertRaises(ValueError):
            supply.interaction(x)

    def test_no_interaction_and_sign(self):
        same = supply.interaction(outcomes([(1,0,1,0), (0,1,0,1)]))
        self.assertEqual(same["effect_pp"], 0)
        self.assertEqual(same["standard_error_pp"], 0)
        self.assertFalse(same["excludes_zero"])
        lower = supply.interaction(outcomes([(0,1,1,0), (1,1,1,0)]*10))
        self.assertEqual(lower["effect_pp"], -150)
        self.assertTrue(lower["excludes_zero"])

    def test_seat_normalization(self):
        s = supply.per_civ(dict(games=20, eligible=[50]+[80]*7, joint=[40]+[60]*7))
        self.assertEqual(s["joint"], {"own": 2, "rivals": 3})
        self.assertEqual(s["eligible"], {"own": 2.5, "rivals": 4})

    def test_cross_and_replay(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            out = Path(tmp)
            supply.collect(out, 2, False)
            ref = supply.summarize(out, 2, False)
            self.assertEqual((ref["maps"], ref["games"]), (50, 200))
            a,b = ref["batches"].values()
            self.assertLess(a["seed"]+a["games_per_arm"]-1, b["seed"])
            for group in (a,b):
                runs = group["runs"]
                self.assertEqual(set(group["pairs"]), set(supply.PAIRS))
                for k in "AC":
                    self.assertEqual(sum(runs[k]["joint"]), 0)
                for k in "BD":
                    self.assertEqual(runs[k]["joint"], runs[k]["eligible"])
                self.assertAlmostEqual(group["interaction"]["effect_pp"],
                                       group["pairs"]["DC"]["win_difference_pp"]-
                                       group["pairs"]["BA"]["win_difference_pp"])
            supply.collect(out/"other", 1, False)
            supply.verify(supply.summarize(out/"other", 1, False), ref)
            bad = copy.deepcopy(ref)
            bad["batches"]["anchor"]["runs"]["A"]["csv_sha256"] = "wrong"
            with self.assertRaises(ValueError):
                supply.verify(bad, ref)
            supply.write_report(out)
            self.assertNotIn("__DATA__", (out/"report.html").read_text(encoding="utf-8"))
            (out/"fresh_B.csv").write_text("bad")
            with self.assertRaises(ValueError):
                supply.write_report(out)
