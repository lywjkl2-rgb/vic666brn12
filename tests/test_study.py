from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import campaign
import study


class StudyTests(unittest.TestCase):
    def test_audit_is_passive(self):
        args = 123, 25, 200, 2, 0, 1, 30
        old = campaign.run(*args)[0]
        rows = campaign.run(*args, study=study.BASE.args())[0]
        for a, b in zip(old, rows, strict=True):
            self.assertEqual(a, {key: b[key] for key in a})
        rows[0]["seats_ready"] = 9
        with self.assertRaises(ValueError):
            study.audit(rows)

    def test_thread_consistency(self):
        settings = study.ARMS["region_both"].args()
        def batch(threads):
            return campaign.run(200000, 20, 250, threads, 0, 1, 30, study=settings)
        rows, _, raw = batch(1)
        self.assertEqual(raw, batch(4)[2])
        self.assertTrue(all(r["reason"] in ("region", "timeout", "draw") for r in rows))
        self.assertEqual(study.audit(rows)["seats"], 160)

    def test_complete_matrix(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            report = study.study(out, 123, 2, 1)
            self.assertEqual(len(list(out.glob("*.csv"))), 16)
            self.assertNotIn("__DATA__", (out / "report.html").read_text(encoding="utf-8"))
            self.assertEqual(len(report["pairs"]), len(study.PAIRS))
            for a in report["arms"].values():
                self.assertEqual(sum(a[k] for k in ("win", "draw", "loss", "timeout")), 2)
