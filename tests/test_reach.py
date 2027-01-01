import contextlib
import io
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import reach as r


class ReachTests(unittest.TestCase):
    def test_schedule(self):
        self.assertEqual(r.FULL["anchor"],r.tourism.FULL["anchor"])
        used=set()
        for seed,n in (*r.tourism.FULL.values(),*r.tourism.QUICK.values(),
                       r.FULL["fresh"],*r.QUICK.values()):
            ids=range(seed,seed+n)
            self.assertTrue(used.isdisjoint(ids))
            used.update(ids)

    def test_paired_percentages(self):
        def score(v,g):
            return r.measure(dict(foreign0=v,target0=g,domestic0=9))
        c=r.contrast([(score(0,10),score(5,10)),(score(5,50),score(15,50)),(score(0,0),score(9,9))])
        self.assertEqual(c["n"],2)
        self.assertEqual(c["difference"]["percent"],35)
        self.assertEqual(c["higher"],2)
        self.assertAlmostEqual(c["ci95"][0],5.6)
        self.assertEqual(score(9,8)[3:],(0,112.5))
        self.assertIsNone(r.contrast([])["difference"]["visitors"])

    def test_onset(self):
        base=dict.fromkeys(r.tourism.EXTRA,0)
        base.update(seed=1,turn=75,survived=1,culture=0,festivals=0,alive0=1,alive1=1,
                    reason="science",winner=1,player_finished=0,eliminated=0,target0=1,target1=1)
        other=dict(base,pressure1_0=799,pressure0_1=42)
        self.assertEqual(r.tourism.verify(other,"R75",reach_from=75),[])
        for start in (0,100):
            with self.assertRaises(ValueError):
                r.tourism.verify(other,"T",reach_from=start)
        r.check_pair(base,other,75)
        with self.assertRaises(ValueError):
            r.check_pair(base,other,100)
        for patch in (dict(pressure1_2=1),dict(met0=2),dict(earned1=1),dict(seed=2)):
            with self.assertRaises(ValueError):
                r.check_pair(base,dict(other,**patch),75)

    def test_pipeline(self):
        with tempfile.TemporaryDirectory() as tmp,contextlib.redirect_stdout(io.StringIO()):
            folder=Path(tmp)
            runs=r.prepare(folder,1,False)
            report=r.summarize(folder,runs,1,False)
            self.assertEqual(report["games"],200)
            self.assertNotIn("__DATA__",(folder/"report.html").read_text(encoding="utf-8"))
            for b in report["batches"].values():
                self.assertEqual(set(b["comparisons"]),{"R1","R75","R100"})
                self.assertEqual(b["groups"]["T"]["contacts100"],b["groups"]["R75"]["contacts100"])
                self.assertGreater(b["comparisons"]["R75"]["end"]["difference"]["visitors"],0)
            (folder/"anchor_R1.csv").write_bytes(b"modified")
            with self.assertRaises(ValueError):
                r.summarize(folder,runs,1,False)
