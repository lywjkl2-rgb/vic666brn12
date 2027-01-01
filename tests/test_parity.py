import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
import parity


class SeatTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp:
            cls.info, cls.data = parity.collect(Path(tmp), 1, False)

    def test_rotation(self):
        report, records = parity.summarize(self.info, self.data)
        self.assertEqual(report["games"], 128)
        for key, group in report["groups"].items():
            self.assertEqual(sum(group["reasons"].values()), 32)
            self.assertEqual(sum(group["wins"]), sum(w >= 0 for r in records[key] for w in r))
            for j, outcomes in enumerate(records[key]):
                for rot, seat in enumerate(outcomes):
                    row = self.data[key][rot][j]
                    if seat >= 0:
                        self.assertEqual(row[f"spawn{row['winner']}"], self.data[key][0][j][f"spawn{seat}"])

    def test_reject(self):
        row = self.data["A"][1][0]
        for key in ("embark1", "route7", "spawn2", "seed"):
            row[key] += 1
            try:
                with self.assertRaises(ValueError):
                    parity.summarize(self.info, self.data)
            finally:
                row[key] -= 1
