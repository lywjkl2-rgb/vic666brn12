import contextlib
import io
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
import gates as g


class GatesTests(unittest.TestCase):
    def test_adoption_only_primary(self):
        for change,p,expected in ((1,"0.049","B"),(1,"0.05","A"),(-1,"0.001","A"),(0,"1","A")):
            self.assertEqual(g.decision(dict(BA=dict(win=dict(mean=change,p=p)))),expected)

    def test_baseline(self):
        base = g.arena.load_plans()["53"]
        self.assertEqual(g.load_baseline(),g.replace(base, declare_at=5))
        self.assertEqual(base.declare_at,4)
        with self.assertRaises(ValueError):
            g.chosen_policy(dict(full=False))

    def test_schedule(self):
        self.assertEqual(set(g.ARMS.values()),{(4,4),(4,5),(5,4),(5,5)})
        seen = set()
        for seed,n in (*g.outbreak.BATCHES.values(),*g.outbreak.QUICK.values(),
                       g.BATCHES["fresh"],*g.QUICK.values()):
            ids = range(seed,seed+n)
            self.assertTrue(seen.isdisjoint(ids))
            seen.update(ids)
        self.assertEqual(g.BATCHES["anchor"],g.outbreak.BATCHES["anchor"])

    def test_interaction(self):
        def row(loss):
            return dict(fallen50=loss,winner=0 if loss==0 else 1,opening=40 if loss else 0)
        data = {k:[row(v),row(v+1)] for k,v in zip("ABCD",(3,1,1,2))}
        stats = g.contrasts(data)
        self.assertEqual(stats["BA"]["loss"]["mean"],-2)
        self.assertEqual(stats["DC"]["loss"]["mean"],1)
        self.assertEqual(stats["interaction"]["loss"]["mean"],3)
        self.assertEqual(stats["interaction"]["loss"]["half95"],0)

    def test_pipeline(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            p = Path(tmp)
            d = g.evaluate(p,1,False)
            self.assertIsNone(d["selected"])
            self.assertEqual((d["maps"],d["games"]),(50,200))
            for name,b in d["batches"].items():
                runs = b["runs"]
                for k,(train,declare) in g.ARMS.items():
                    self.assertEqual((runs[k]["recruit_at"],runs[k]["declare_at"]),(train,declare))
                for pair in g.PAIRS:
                    a,c = pair
                    for metric,col in (("win","win"),("war","early"),("loss","losses")):
                        expected = runs[a][col]-runs[c][col]
                        self.assertAlmostEqual(b["contrasts"][pair][metric]["mean"]*25,expected)
                data = g.load_rows(p,name,runs,False)
                data["B"][0]["ready_range"]+=1
                with self.assertRaises(ValueError):
                    g.audit(data)
            g.write_report(p)
            self.assertNotIn("__DATA__",(p/"report.html").read_text(encoding="utf-8"))
            (p/"fresh_C.csv").write_text("modified")
            with self.assertRaises(ValueError):
                g.write_report(p)
