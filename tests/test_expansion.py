import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import expansion as exp
import learn
import timing


class ExpansionTests(unittest.TestCase):
    def test_tiebreak(self):
        runs = [dict(win=n, window=w) for n, w in
                [(9, (21, 30)), (10, (6, 60)), (10, (16, 60)), (10, (6, 50))]]
        self.assertEqual(max(runs, key=exp.rank)["window"], (6, 50))

    def test_matching_controls(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for mode, votes in (("original", timing.CONTROL), ("fixed", timing.CHANGE)):
                reference, _ = learn.rollout(folder, "ref", 1555000, 40, 1, "base", 100,
                                             votes, timing=(20, 2), obs=timing.OBS, audit=exp.AUDIT[:4])
                current, _ = exp.run(folder, "current", 40, 1555000, 2, mode, exp.OLD)
                for a, b in zip(reference, current, strict=True):
                    common = {k: v for k, v in a.items() if k not in timing.OBS and k != "action"}
                    self.assertEqual(common, {k: b[k] for k in common})

    def test_pipeline(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            out = Path(tmp)
            scan = exp.screen(out, 2, False)
            self.assertEqual(len(scan["grid"]), 30)
            d = exp.finish(out, 2, False, scan)
            self.assertEqual(d["games"], 863)
            seen = set()
            for r in [scan["original"], *d["training"].values(),
                      *(e["runs"]["old"] for e in d["evaluation"].values())]:
                maps = set(range(r["seed"], r["seed"]+r["games"]))
                self.assertFalse(maps & seen)
                seen.update(maps)
            exp.replay(out, out/"model.json", 1)
            for key in ("learned", "best", "conditional"):
                self.assertEqual((out/f"base_{key}.csv").read_bytes(),
                                 (out/f"replay_{key}.csv").read_bytes())
            exp.write_report(out)
            self.assertNotIn("__DATA__", (out/"report.html").read_text(encoding="utf-8"))
            bad = d["model"]
            bad["features"][0] = "winner"
            (out/"bad.json").write_text(json.dumps(bad))
            with self.assertRaises(ValueError):
                exp.load_model(out/"bad.json")
