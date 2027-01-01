import contextlib
import io
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import outbreak as o


class OutbreakTests(unittest.TestCase):
    def test_categories(self):
        r = dict.fromkeys(o.EXTRA, 0) | dict(turn=120, first_war=0, seed=5)
        o.check(r)
        self.assertEqual(o.kind(r), "none")
        for k,own,inc,mut in (("own",1,0,0),("other",0,1,0),("both",1,1,1),("multi",1,1,0),
                              ("multi",0,2,0),("multi",1,2,1)):
            n = own+inc-mut
            x = r | dict(opening=50, first_war=50, opponents=n, own=own, incoming=inc,
                         reciprocal=mut, first_multi=50 if n>1 else 0,
                         sent50=own, received50=inc, starts50=n, mutual50=mut,
                         first_out=50 if own else 0, first_in=50 if inc else 0)
            o.check(x)
            self.assertEqual(o.kind(x), k)
            with self.assertRaises(ValueError):
                o.check(x | dict(starts50=n+1))
        late = r | dict(first_out=45, sent50=1, failed_out50=1, opening=51, first_war=51,
                        first_in=51, incoming=1, opponents=1)
        o.check(late)
        self.assertEqual(o.kind(late), "none")
        self.assertEqual(o.kind(late,200), "other")
        with self.assertRaises(ValueError):
            o.check(late | dict(first_war=45))

    def test_extreme_tail(self):
        self.assertEqual(o.exact_probability(2,2),1)
        self.assertEqual(o.exact_probability(0,4),o.Decimal("0.125"))
        self.assertGreater(o.exact_probability(1366,0),0)

    def test_schedule(self):
        seen = set()
        for seed,n in (*o.mobilize.BATCHES.values(), *o.mobilize.QUICK.values(),
                       o.BATCHES["fresh"], *o.QUICK.values()):
            ids = range(seed,seed+n)
            self.assertTrue(seen.isdisjoint(ids))
            seen.update(ids)
        self.assertEqual(o.mobilize.BATCHES["anchor"],o.BATCHES["anchor"])

    def test_pipeline(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            p = Path(tmp)
            d = o.evaluate(p,1,False)
            z = o.evaluate(p/"again",2,False)
            self.assertIsNone(d["decrease"])
            self.assertEqual((d["maps"],d["games"]),(50,100))
            for name,g in d["batches"].items():
                a,b = g["runs"]["4"],g["runs"]["5"]
                pair = g["pair"]
                self.assertEqual(pair,z["batches"][name]["pair"])
                self.assertEqual(sum(v["maps"] for v in pair["cells"].values()),25)
                self.assertEqual(b["early"]-a["early"],pair["war"]["positive"]-pair["war"]["negative"])
                self.assertAlmostEqual(b["losses"]-a["losses"],25*pair["losses"]["mean"])
                for k,r in g["runs"].items():
                    self.assertEqual(r["csv_sha256"],z["batches"][name]["runs"][k]["csv_sha256"])
                    self.assertEqual(sum(r["kinds"].values()),25)
            o.write_report(p)
            self.assertNotIn("__DATA__", (p/"report.html").read_text(encoding="utf-8"))
            (p/"fresh_5.csv").write_text("changed")
            with self.assertRaises(ValueError):
                o.write_report(p)
