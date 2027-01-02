from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
import resorts


class ResortTests(unittest.TestCase):
    def test_map_weighting(self):
        stats = resorts.paired([[0,2],[1,1]])
        self.assertEqual(stats, dict(delta=1,low=1,high=1,higher=3,lower=0))

    def test_invalid_totals(self):
        row = {k:0 for k in resorts.EXTRA+resorts.gap.EXTRA}
        row["coast0"] = 5
        row["active0"] = 1
        for k in "LTFR":
            with self.assertRaises(ValueError):
                resorts.metrics(row,k)
        row["starts0"] = row["built0"] = 1
        self.assertEqual(resorts.metrics(row,"R")["coast"],5)

    def test_matched_campaign(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            resorts.collect(folder,1,False)
            result = resorts.summarize(folder,False)
            self.assertEqual(len(result["csv_sha256"]),80)
            for k,c in result["cases"].items():
                self.assertEqual(sum(c["endings"].values()),64)
                self.assertEqual(sum(c["wins"].values()),64-c["endings"]["draw"]-c["endings"]["timeout"])
                for name in ("coast","foreign","starts","built"):
                    self.assertEqual(sum(p[name] for p in c["by_policy"].values()),c["sums"][name])
            self.assertGreater(result["cases"]["R"]["sums"]["built"],0)
            self.assertEqual(result["estimates"]["LT"]["higher"],0)
            self.assertEqual(result["estimates"]["TY"]["lower"],0)
            (folder/"RL00.csv").write_bytes(b"missing")
            with self.assertRaisesRegex(ValueError,"CSV mismatch"):
                resorts.summarize(folder,False)
