import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
import declare as d


class DeclarationTests(unittest.TestCase):
    def test_seed_separation(self):
        seen = set()
        for seed,n in (*d.replicate.FULL.values(),*d.replicate.QUICK.values(),
                       *list(d.FULL.values())[1:],*d.QUICK.values()):
            self.assertTrue(seen.isdisjoint(range(seed,seed+n)))
            seen.update(range(seed,seed+n))
        self.assertEqual(d.FULL["anchor"],d.replicate.FULL["anchor"])
        self.assertEqual(sum(n for _,n in d.FULL.values()),46000)

    def test_train_direction_and_tie(self):
        group = [((i,)+(0,)*11,1 if i>4 else -1) for i in range(10)]
        m=d.fit([group]*3,group,5)
        self.assertEqual(m["selected"],"pooled")
        self.assertEqual(m["dev_wins"],dict(pooled=10,vote=10))
        self.assertEqual(m["policy"],[[0,4,1]]*3)
        self.assertEqual(d.fit([[]]*3,[],5)["policy"],d.FIXED["B"])

    def test_development_selects_vote(self):
        def group(j):
            return [(tuple(i if j==f else 0 for f in range(12)),1 if i>4 else -1)
                    for i in range(10)]
        dev=[((0,8,8)+(0,)*9,1)]
        m=d.fit([group(i) for i in range(3)],dev,0)
        self.assertEqual(m["selected"],"vote")
        self.assertEqual(m["dev_wins"],dict(pooled=0,vote=1))

    def test_frozen_decision_boundary(self):
        m=json.loads((d.ROOT/"research/step-22-model.json").read_text(encoding="utf-8"))
        self.assertEqual(m["features"],list(d.FEATURES))
        for supply,dist,attack in [(37,6,0),(38,6,1),(67,5,0),(68,5,1)]:
            x=(41,1,0,supply,dist,0,0,5,1,160,0,5)
            self.assertEqual(d.learn.predict(m["policy"],x),attack)

    def test_pipeline(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            folder=Path(tmp)
            batches=d.prepare(folder,1,False)
            m=d.train(folder,batches,False)
            report=d.evaluate(folder,1,False,batches,m)
            self.assertIsNone(report["adopted"])
            self.assertEqual((report["games"],report["maps"]),(350,150))
            self.assertEqual(sum(len(g["runs"]) for g in batches.values()),14)
            d.write_report(folder,report)
            self.assertNotIn("__DATA__",(folder/"report.html").read_text(encoding="utf-8"))
            g=batches["fresh"]
            a,b=d.read_pair(folder,"fresh",g,False)
            l=d.read(folder,"fresh",g,"L",False,m["policy"])
            before=l[0]["winner"]
            l[0]["winner"]=100
            with self.assertRaises(ValueError):
                d.audit(a,b,l,m["policy"])
            l[0]["winner"]=before
            a[0]["declare_population"]+=1
            with self.assertRaises(ValueError):
                d.paired(a,b)
            (folder/"fresh_L.csv").write_text("bad")
            with self.assertRaises(ValueError):
                d.write_report(folder,report)
