import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import mobilize as m


class MobilizeTests(unittest.TestCase):
    def test_gate(self):
        gain = dict(only_first=20, only_second=1, p=.0249)
        self.assertTrue(m.adopt({"4": gain, "5": gain}))
        for bad in (dict(p=.025), dict(only_first=1), dict(only_first=0)):
            self.assertFalse(m.adopt({"4": gain, "5": gain | bad}))

    def test_pairing(self):
        row = dict.fromkeys(m.OBS, 0) | dict(seed=5, threshold=0, winner=1)
        self.assertEqual(m.paired([row], [row]), [])
        a = row | dict(threshold=4, obs_turn=43)
        b = a | dict(threshold=5, winner=0)
        self.assertEqual(m.paired([a], [b]), [(m.view(a), 1)])
        for changed in (dict(seed=6), dict(obs_supply=50), dict(threshold=4)):
            with self.assertRaises(ValueError):
                m.paired([a], [b | changed])
        with self.assertRaises(ValueError):
            m.paired([row], [row | dict(winner=0)])
        with self.assertRaises(ValueError):
            m.audit([a], [b], [a | dict(winner=0)])

    def test_model(self):
        x = tuple(range(len(m.OBS)))
        y = x[:-1] + (50,)
        split = m.first.fit([(x,-1), (y,1)], m.FEATURES, m.FIXED["4"][0])
        self.assertEqual(split, [len(x)-1, x[-1], 1])
        self.assertFalse(m.learn.predict([split]*3, x))
        self.assertTrue(m.learn.predict([split]*3, y))
        self.assertEqual(m.first.fit([], m.FEATURES, m.FIXED["4"][0]), [0,-1,0])

    def test_schedule(self):
        seen = set()
        for seed,n in (*m.recruit.BATCHES.values(), *m.recruit.QUICK.values(),
                       *list(m.BATCHES.values())[1:], *m.QUICK.values()):
            ids = range(seed, seed+n)
            self.assertTrue(seen.isdisjoint(ids))
            seen.update(ids)
        self.assertEqual(m.recruit.BATCHES["anchor"], m.BATCHES["anchor"])

    def test_pipeline(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            path = Path(tmp)
            batches = m.prepare(path, 1, False)
            model = m.train(path, batches, False)
            # The independent evaluation batch must not yet exist.
            self.assertFalse((path/"fresh_4.csv").exists())
            self.assertEqual(model, json.loads((path/"model.json").read_text()))
            report = m.evaluate(path, 2, False, batches, model)
            self.assertIsNone(report["adopted"])
            self.assertEqual((report["maps"],report["games"]), (150,350))
            for b in report["batches"].values():
                for r in b["runs"].values():
                    self.assertEqual(b["decisions"], r["now"]+r["wait"])
                    self.assertEqual(r["no_choice"], 25-b["decisions"])
            m.write_report(path)
            self.assertNotIn("__DATA__", (path/"report.html").read_text(encoding="utf-8"))
            (path/"dev_4.csv").write_text("changed")
            with self.assertRaises(ValueError):
                m.write_report(path)
