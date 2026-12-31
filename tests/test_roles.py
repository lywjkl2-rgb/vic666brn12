import contextlib
import copy
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import roles
import supply


class RoleTests(unittest.TestCase):
    def test_no_opportunity_requires_identical_record(self):
        row = dict(seed=71, eligible0=0, joint0=0, winner=1, cities50=5)
        pairs = {"BA": {"no_opportunity": 0}}
        roles.check_opportunities({"A": row, "B": row.copy()}, pairs)
        self.assertEqual(pairs["BA"]["no_opportunity"], 1)
        for edit in (dict(cities50=6), dict(joint0=1)):
            with self.assertRaises(ValueError):
                roles.check_opportunities({"A": row, "B": row | edit}, pairs)

    def test_last_rival_must_act(self):
        row = {f"{k}{i}": 0 for k in ("joint", "eligible") for i in range(8)}
        row.update(eligible7=1, seed=10)
        pairs = {"DB": {"no_opportunity": 0}}
        with self.assertRaises(ValueError):
            roles.check_opportunities({"B": row, "D": row | dict(joint0=1)}, pairs)
        roles.check_opportunities({"B": row, "D": row | dict(joint7=1)}, pairs)
        self.assertEqual(pairs["DB"]["no_opportunity"], 0)

    def test_four_scopes(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            folder = Path(tmp)
            roles.collect(folder, 2, False)
            report = roles.summarize(folder, 2, False)
            self.assertEqual((report["games"], report["maps"]), (200, 50))
            for group in report["batches"].values():
                for k, r in group["runs"].items():
                    self.assertEqual(r["bonus"], 0)
                    self.assertEqual(r["joint"][0], r["eligible"][0] if k in "BD" else 0)
                    self.assertEqual(r["joint"][1:], r["eligible"][1:] if k in "CD" else [0]*7)
                for path in (("BA", "DB"), ("CA", "DC")):
                    self.assertAlmostEqual(group["overall"]["win_difference_pp"],
                        sum(group["pairs"][k]["win_difference_pp"] for k in path))
            roles.write_report(folder)
            self.assertNotIn("__DATA__", (folder/"report.html").read_text(encoding="utf-8"))
            bad = copy.deepcopy(report["batches"]["fresh"])
            bad["runs"]["B"]["scope"] = "others"
            with self.assertRaisesRegex(ValueError, "treatment"):
                supply.read_wins(folder, "fresh", bad, roles.ARMS)
            with self.assertRaisesRegex(ValueError, "map range"):
                roles.summarize(folder, 2, True)

    def test_fixed_references_and_new_seeds(self):
        prev = json.loads((roles.ROOT/"research/step-14.json").read_text(encoding="utf-8"))
        for key, old in roles.REFERENCE.items():
            r = prev["batches"]["anchor"]["runs"][old]
            self.assertEqual(roles.ARMS[key], (r["bonus"], r["scope"]))
        ranges = [range(s, s+n) for s,n in [*roles.BATCHES.values(), *roles.QUICK.values(),
                                             supply.BATCHES["fresh"]]]
        self.assertEqual(sum(map(len, ranges)), len(set().union(*ranges)))
