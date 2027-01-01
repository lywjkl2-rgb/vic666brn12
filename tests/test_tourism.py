import contextlib
import io
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import tourism as t


class TourismTests(unittest.TestCase):
    def test_disjoint(self):
        self.assertEqual(t.FULL["anchor"],t.culture.FULL["anchor"])
        used=set()
        for seed,n in (*t.culture.FULL.values(),*t.culture.QUICK.values(),
                       t.FULL["fresh"],*t.QUICK.values()):
            ids=range(seed,seed+n)
            self.assertTrue(used.isdisjoint(ids))
            used.update(ids)

    def test_pipeline(self):
        with tempfile.TemporaryDirectory() as tmp,contextlib.redirect_stdout(io.StringIO()):
            folder=Path(tmp)
            runs=t.prepare(folder,1,False)
            report=t.summarize(folder,runs,1,False)
            self.assertEqual(report["games"],125)
            self.assertNotIn("__DATA__",(folder/"report.html").read_text(encoding="utf-8"))
            for batch in report["batches"].values():
                self.assertEqual(batch["groups"]["Z"]["positive"],0)
                for g in batch["groups"].values():
                    self.assertEqual(sum(g["contacts100"]),g["n100"])
                    self.assertEqual(sum(g["endings"].values()),g["n"])
            rows=list(t.read(folder,"fresh","T",runs["fresh"]["T"]))
            r=rows[0]
            for patch in (dict(foreign0=2000),dict(pressure0_0=1),dict(legacy_projects7=1),
                          dict(domestic1=-1),dict(target0=-1)):
                with self.assertRaises(ValueError):
                    t.verify(dict(r,**patch),"T")
            with self.assertRaises(ValueError):
                t.verify(next(a for a in rows if a["foreign0"]),"Z")
            with self.assertRaises(ValueError):
                t.paired([r],[dict(r,writing100=9999)])
            (folder/"fresh_T.csv").write_bytes(b"bad")
            with self.assertRaises(ValueError):
                list(t.read(folder,"fresh","T",runs["fresh"]["T"]))

    def test_thresholds(self):
        r=dict.fromkeys(t.EXTRA,0)
        r.update(seed=0,turn=10,survived=1,culture=0,festivals=0,alive0=1,alive1=1,
                 met0=2,met1=1,earned1=100,pressure0_1=800,foreign0=1,domestic1=1,
                 target0=2,target1=1,reason="science",winner=1,player_finished=0,eliminated=0)
        self.assertEqual(t.verify(r,"T"),[])
        r.update(earned1=50,domestic1=0,target0=1,reason="culture",winner=0,player_finished=1)
        self.assertEqual(t.verify(r,"T"),[0])
        with self.assertRaises(ValueError):
            t.verify(dict(r,pressure0_1=799),"T")
