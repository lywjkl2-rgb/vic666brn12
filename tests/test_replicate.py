import contextlib
import io
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
import replicate as r


class ReplicationTests(unittest.TestCase):
    def test_frozen_plans_and_seeds(self):
        plans = r.plans()
        self.assertEqual(plans["B"], r.gates.load_baseline())
        self.assertEqual(plans["A"], r.replace(plans["B"], declare_at=4))
        self.assertEqual(r.FULL["anchor"], r.gates.BATCHES["anchor"])
        used = set()
        for seed,n in (*r.gates.BATCHES.values(), *r.gates.QUICK.values(),
                       r.FULL["fresh"], *r.QUICK.values()):
            self.assertTrue(used.isdisjoint(range(seed,seed+n)))
            used.update(range(seed,seed+n))
        self.assertEqual(r.FULL["fresh"], (3500000,40000))

    def test_strict_two_sided_decision(self):
        for effect,p,expected in ((1,"0.049","confirmed"),(-1,"0.049","reversed"),
                                  (1,"0.05","inconclusive"),(-1,"0.5","inconclusive"),
                                  (0,"1","inconclusive")):
            self.assertEqual(r.decision(dict(mean=effect,p=p)),expected)

    def test_denominator_and_blocks(self):
        def row(seed, winner):
            return dict(seed=seed,winner=winner,opening=0,first_multi=0,fallen50=0,ceded50=0)
        a = [row(i,x) for i,x in enumerate([0,1,1,1,0,1,1,1])]
        b = [row(i,x) for i,x in enumerate([0,0,0,0,1,1,1,1])]
        t = r.analyze(a,b,True)
        w = t["contrasts"]["win"]
        self.assertEqual((w["positive"],w["negative"],w["mean"]),(3,1,.25))
        self.assertEqual(float(w["p"]),.625)
        self.assertEqual([u["b"]-u["a"] for u in t["blocks"]],[1,2,-1,0])
        self.assertEqual(float(r.compare(a,a)["contrasts"]["win"]["p"]),1)
        with self.assertRaises(ValueError):
            r.compare(a,b[::-1])
        with self.assertRaises(ValueError):
            r.compare(a,b[:-1])

    def test_quick_and_audit(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            folder = Path(tmp)
            runs = r.run(folder,1,False)
            report = r.summarize(folder,runs,1,False)
            self.assertEqual(report["games"],100)
            self.assertIsNone(report["decision"])
            self.assertIsNone(report["selected"])
            r.write_report(folder,report)
            self.assertNotIn("__DATA__", (folder/"report.html").read_text(encoding="utf-8"))
            batch = report["batches"]["fresh"]
            batch["contrasts"]["win"]["mean"] += 1
            with self.assertRaises(ValueError):
                r.write_report(folder,report)
            (folder/"fresh_A.csv").write_text("bad")
            with self.assertRaises(ValueError):
                r.load_rows(folder,"fresh",runs["fresh"],False)
