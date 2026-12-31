import contextlib
import io
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import joint
import opportunity
import seed_check
import timing


class JointTests(unittest.TestCase):
    def test_matching_and_drift(self):
        row = dict(seed="7", winner="0", turn="130", reason="culture")
        self.assertEqual(len(seed_check.match([row], [dict(row, extra="1")], 7, 1)), 4)
        for key in ("seed", "turn", "winner"):
            with self.assertRaises(ValueError):
                seed_check.match([row], [dict(row, **{key: "9"})], 7, 1)

    def test_no_change_when_disabled(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            for key,(end,builder) in joint.STRATEGIES.items():
                policies = (timing.CONTROL,)*2 if builder else ()
                legacy, _ = opportunity.run(out, "ref", 2151000, 30, 1, end, policies)
                rows, _ = joint.run(out, "test", 2151000, 30, 2, key, "off")
                for a,b in zip(legacy, rows, strict=True):
                    self.assertEqual(a["rich"], b["eligible0"])
                    for k in a.keys() & b.keys():
                        self.assertEqual(a[k], b[k])

    def test_factorial_and_report(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            folder = Path(tmp)
            result = joint.evaluate(folder, 2, False)
            self.assertEqual(result["games"], 480)
            for batch in result["batches"].values():
                for key,runs in batch["runs"].items():
                    self.assertEqual(len(batch["pairs"][key]), 5)
                    self.assertEqual(set(r["seed"] for r in runs.values()), {batch["seed"]})
                    self.assertEqual(sum(runs["off"]["joint"]), 0)
                    self.assertEqual(sum(runs["self"]["joint"][1:]), 0)
                    self.assertEqual(runs["others"]["joint"][0], 0)
                    self.assertEqual(runs["all"]["joint"], runs["all"]["eligible"])
            joint.write_report(folder)
            self.assertNotIn("__DATA__", (folder/"report.html").read_text(encoding="utf-8"))
            joint.evaluate(folder/"replay", 1, False, True)
            for batch in joint.BATCHES:
                for scope in joint.SCOPES:
                    f = f"{batch}_old_{scope}.csv"
                    self.assertEqual((folder/f).read_bytes(), (folder/"replay"/f).read_bytes())
            (folder/"anchor_old_self.csv").write_text("bad")
            with self.assertRaises(ValueError):
                joint.write_report(folder)
