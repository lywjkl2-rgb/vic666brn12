import contextlib
import io
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import voyage as v


class VoyageTests(unittest.TestCase):
    def test_schedule(self):
        self.assertEqual(v.FULL["anchor"],v.reach.FULL["anchor"])
        seen=set()
        for seed,n in (*v.reach.FULL.values(),*v.reach.QUICK.values(),v.FULL["fresh"],*v.QUICK.values()):
            ids=range(seed,seed+n)
            self.assertTrue(seen.isdisjoint(ids))
            seen.update(ids)

    def test_events(self):
        row=dict(seed=1,turn=120,coast_ready=30,ocean_ready=75,embark=40,ocean=76,
                 overseas=99,fourth=98,ever100=4,met100=3,sea_steps=60,
                 knowledge=2000,met0=30)
        v.check(row,"S")
        for patch in (dict(ocean=75),dict(embark=30),dict(fourth=0),dict(ever100=3),
                      dict(knowledge=899),dict(embark=0),dict(sea_steps=82)):
            with self.assertRaises(ValueError):
                v.check(dict(row,**patch),"S")
        with self.assertRaises(ValueError):
            v.check(row,"T")

    def test_pairs(self):
        a=dict(seed=1,coast_ready=30,winner=1,target0=10,target100=5,foreign0=4,
               foreign100=1,domestic0=7,domestic100=4,ever100=2,fourth=0,met0=6)
        b=dict(a,fourth=101,met0=30)
        g=v.paired([a,dict(a,seed=2)],[b,dict(a,seed=2,target0=0)])
        self.assertEqual(g["fourth"]["delta_pp"],50)
        self.assertEqual(g["at100"]["n"],2)
        self.assertEqual(g["end"]["n"],1)
        self.assertEqual(g["end"]["expanded"]["contacts"],4)
        with self.assertRaises(ValueError):
            v.paired([a],[dict(b,coast_ready=31)])

    def test_pipeline(self):
        with tempfile.TemporaryDirectory() as tmp,contextlib.redirect_stdout(io.StringIO()):
            folder=Path(tmp)
            runs=v.prepare(folder,1,False)
            report=v.summarize(folder,runs,1,False)
            self.assertEqual(report["games"],100)
            self.assertNotIn("__DATA__",(folder/"report.html").read_text(encoding="utf-8"))
            for name,b in report["batches"].items():
                t,s=b["groups"]["T"],b["groups"]["S"]
                self.assertEqual(t["events"]["embark"]["n"],0)
                self.assertGreater(s["events"]["embark"]["n"],0)
                self.assertEqual(sum(s["counts"][4:]),s["events"]["fourth"]["n"])
                frames=v.json.loads((folder/f"{name}_trace.json").read_text())["frames"]
                self.assertGreater(len(frames),1)
                seen=set()
                for pos,_,_,tiles in frames:
                    for p,land in tiles:
                        self.assertNotIn(p,seen)
                        self.assertIn(land,range(4))
                        seen.add(p)
                    if pos>=0:
                        self.assertIn(pos,seen)
            (folder/"fresh_S.csv").write_bytes(b"modified")
            with self.assertRaises(ValueError):
                v.summarize(folder,runs,1,False)
