import copy
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
import league


class LeagueTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp:
            cls.info, cls.data = league.collect(Path(tmp), 1, False)

    def test_balance(self):
        report, records = league.summarize(self.info, self.data)
        self.assertEqual(len(set(tuple(p) for p in report["plans"].values())), 8)
        self.assertEqual(report["games"], 96)
        for k, stat in report["results"].items():
            for key in ("seats", "starts"):
                self.assertEqual(sorted(stat[key]), sorted(list(range(8))*2))
            self.assertEqual(stat["wins"], sum(s.count(k) for _, s in records))
        for j, (_, winners) in enumerate(records):
            for i, key in enumerate(winners):
                block, shift = divmod(i, 8)
                w = self.data[f"L{block}{shift}"][j]["winner"]
                self.assertEqual(key, "-" if w == -1 else league.ORDERS[block][(w-shift)%8])

    def test_guardrails(self):
        for field in ("seed", "spawn4"):
            data = copy.deepcopy(self.data)
            data["L17"][1][field] += 1
            with self.assertRaises(ValueError):
                league.summarize(self.info, data)
        info = copy.deepcopy(self.info)
        info["schedule"]["L00"] = ("BACDEFGH", 0)
        with self.assertRaises(ValueError):
            league.summarize(info, self.data)

    def test_map_uncertainty(self):
        self.assertEqual(league.interval([.25]*4), [25, 25])
        self.assertEqual(league.interval([0, 1]), [-48, 148])
