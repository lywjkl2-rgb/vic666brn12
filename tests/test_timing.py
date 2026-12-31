from pathlib import Path
import contextlib
import io
import json
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import learn
import timing


class TimingTests(unittest.TestCase):
    def test_selection_and_test(self):
        rows = [dict(room=room, only_first=first, turn=t, effect=effect) for room,first,t,effect
                in [(2, 200, 0, "army"), (3, 5, 20, "guard"), (3, 5, 10, "scout")]]
        self.assertEqual(timing.select(rows)["effect"], "scout")
        self.assertEqual(timing.exact_p(0, 0), 1)
        self.assertEqual(timing.exact_p(3, 7), .34375)
        self.assertEqual(timing.exact_p(7, 3), .34375)
        x = (0,)*len(timing.OBS)
        y = x[:-1]+(3,)
        self.assertEqual(learn.fit([(x, 0, 2), (x, 1, 0), (y, 0, 0), (y, 1, 2)]),
                         (len(x)-1, 0, 1))

    def test_legacy_and_audit(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            args = folder, "check", 995000, 10
            coins = "01"*5
            old, _ = learn.rollout(*args, 1, "base", 100, coins)
            new, _ = timing.run_arm(*args, 3, 70, "route", coins)
            for a,b in zip(old,new,strict=True):
                self.assertEqual(a, {k:b[k] for k in a})
            extra = ("cities50","population50","improvements50","supply50")
            for r in [timing.CONTROL,timing.CHANGE]:
                audit, _ = learn.rollout(*args, 1, "base", 100, r, timing=(20,2),
                                         obs=timing.OBS, audit=extra)
                basic, _ = timing.run_arm(*args, 3, 20, "settle", r)
                for a,b in zip(audit,basic,strict=True):
                    self.assertEqual(b, {k:a[k] for k in b})
            for config in [(-1,0), (200,0), (10,5)]:
                with self.assertRaises(ValueError):
                    learn.rollout(*args, 1, "base", 100, coins, timing=config, obs=timing.OBS)

    def test_pipeline(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            out = Path(tmp)
            scan = timing.screen(out, 2, False)
            self.assertEqual(len(scan["records"]), 30)
            self.assertEqual(scan["picks"]["route"]["effect"], "route")
            result = timing.finish(out, 2, False, scan)
            self.assertEqual(result["games"], 36*12+6*48+12*25+4*25)
            used = set()
            for group in (scan["runs"], result["training"], result["evaluation"]["base"]["route"]["runs"],
                          result["evaluation"]["finalists"]["route"]["runs"],
                          result["confirmation"]["base"]["runs"], result["confirmation"]["finalists"]["runs"]):
                split = {i for r in group.values() for i in range(r["seed"],r["seed"]+r["games"])}
                self.assertFalse(split & used)
                used.update(split)
            timing.replay(out, 1, out/"model.json")
            for name in ("opening","route"):
                self.assertEqual((out/f"base_{name}_learned.csv").read_bytes(),
                                 (out/f"replay_{name}.csv").read_bytes())
            self.assertEqual((out/"confirm_base_change.csv").read_bytes(),
                             (out/"replay_fixed.csv").read_bytes())
            timing.write_report(out)
            self.assertNotIn("__DATA__", (out/"report.html").read_text(encoding="utf-8"))
            model = result["model"]
            model["features"] = ["winner"]
            (out/"bad.json").write_text(json.dumps(model))
            with self.assertRaises(ValueError):
                timing.load_model(out/"bad.json")
