import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import expansion
import opportunity as op
import timing


class OpportunityTests(unittest.TestCase):
    def test_adoption(self):
        pairs = {k: dict(p=.01, win_difference_pp=1) for k in
                 ("long_old", "learned_long", "learned_old")}
        self.assertEqual(op.decide(pairs), "learned")
        pairs["learned_long"]["p"] = .02
        self.assertEqual(op.decide(pairs), "long")
        pairs["long_old"]["win_difference_pp"] = -1
        self.assertEqual(op.decide(pairs), "old")

    def test_first_difference(self):
        a = dict(seed=15, winner=0, send0=1, send1=1)
        b = dict(a, winner=3, send1=0)
        groups = op.first_difference([a], [b])
        self.assertEqual(groups[1], dict(games=1, learned_only=1, fixed_only=0))
        with self.assertRaises(ValueError):
            op.first_difference([a], [dict(b, send1=1)])

    def test_passive_recording(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            for end in (60, 80, 120):
                legacy, _ = expansion.run(out, "ref", 40, 1852000, 1, "fixed", (16, end))
                observed, _ = op.run(out, "check", 1852000, 40, 2, end)
                for a,b in zip(legacy, observed, strict=True):
                    self.assertEqual(b["changed"], 0)
                    for k in a.keys() & b.keys():
                        self.assertEqual(a[k], b[k])
            with self.assertRaises(ValueError):
                op.run(out, "bad", 1852000, 10, 1, 60, [timing.CONTROL])
            with self.assertRaises(ValueError):
                op.run(out, "bad", 1852000, 10, 1, 121)
            row = next(r for r in observed if r["events"])
            row["e0_supply"] = 37
            with self.assertRaises(ValueError):
                op.check([row], 120, ())

    def test_training_and_replay(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            folder = Path(tmp)
            scan = op.screen(folder, 2, False)
            self.assertEqual(len(scan["runs"]), 7)
            training = op.train(folder, 2, False, scan["selected"])
            d = op.finish(folder, 2, False, scan, training)
            self.assertEqual(d["games"], 814)
            used = set()
            for r in [scan["runs"]["scan_60"], *training.values(),
                      *(e["runs"]["old"] for e in d["evaluation"].values())]:
                maps = set(range(r["seed"], r["seed"]+r["games"]))
                self.assertFalse(used & maps)
                used.update(maps)
            model = op.load_model(folder/"model.json")
            op.write_report(folder)
            self.assertNotIn("__DATA__", (folder/"report.html").read_text(encoding="utf-8"))
            replay = folder/"replay"
            replay.mkdir()
            op.evaluate(replay, 1, model, replay=True)
            for key in ("old", "long", "builder", "learned"):
                path = f"base_{key}.csv"
                self.assertEqual((replay/path).read_bytes(), (folder/path).read_bytes())
            model["features"][0] = "winner"
            (folder/"bad.json").write_text(json.dumps(model))
            with self.assertRaises(ValueError):
                op.load_model(folder/"bad.json")
