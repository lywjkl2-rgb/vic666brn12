from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import campaign
import field


class FieldTests(unittest.TestCase):
    def test_logging_preserves_legacy(self):
        args = 42, 40, 200, 2, 0, 1, 30
        legacy = campaign.run(*args)[0]
        rows = campaign.run(*args, field=(0, 2))[0]
        fixed = campaign.run(42, 40, 50, 1, 0, 1, 30)[0]
        for row, old, t50 in zip(rows, legacy, fixed, strict=True):
            self.assertEqual({k: row[k] for k in old}, old)
            self.assertEqual((row["towns50"], row["pop50"]), (t50["cities"], t50["population"]))

    def test_parallel(self):
        def batch(t):
            return campaign.run(100, 30, 200, t, 0, 1, 30, field=(4, 2))
        rows, _, raw = batch(1)
        self.assertEqual(raw, batch(4)[2])
        for row in rows:
            field.check(row)
        with self.assertRaises(ValueError):
            field.check(dict(rows[0], selected=0, first_capture=1))

    def test_experiments(self):
        with tempfile.TemporaryDirectory() as tmp:
            full = field.run(Path(tmp), 101, 2, 1)
            self.assertNotIn("__DATA__", (Path(tmp) / "report.html").read_text(encoding="utf-8"))
            self.assertEqual(len(full["arms"]), 11)
            self.assertEqual(full["arms"]["free"]["mean"]["paid"], 0)
            confirm = field.run(Path(tmp) / "check", 1001, 2, 2, confirm=True)
            self.assertEqual(set(confirm["arms"]), {"base", "budget"})
            self.assertEqual(set(confirm["pairs"]), {"budget_minus_base"})
