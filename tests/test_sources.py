import contextlib
import io
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import sources as s


class SourcesTests(unittest.TestCase):
    def test_schedule(self):
        self.assertEqual(s.FULL["anchor"],s.trade.FULL["anchor"])
        seen=set()
        for start,n in (*s.trade.FULL.values(),*s.trade.QUICK.values(),s.FULL["fresh"],*s.QUICK.values()):
            seeds=range(start,start+n)
            self.assertTrue(seen.isdisjoint(seeds))
            seen.update(seeds)

    def example(self):
        r=dict.fromkeys(s.EXTRA,0)
        r.update(seed=1,turn=110,eliminated=0,first_writing=10,produced_writing=900,first_visitor=105,
                 foreign0=1,foreign100=0,target0=20,met0=2,fourth=0,ever100=1,writing100=10,
                 artifacts100=0,coast100=0,contact_turn1=30,sent_writing1=750,before_writing1=150)
        for j in s.trade.PARTNERS:
            r[f"trade_extra{j}"]=50 if j==1 else 0
            r[f"pressure0_{j}"]=800 if j==1 else 0
            r[f"alive{j}"]=int(j<=2)
            if j>1:
                r[f"before_writing{j}"]=900 if j==2 else 100
        return r

    def test_accounting(self):
        r=self.example()
        s.check(r)
        f=s.flow([r],"writing")
        self.assertEqual((f["sent"],f["late"],f["never"],f["possible"]),(750,150,1400,2300))
        for change in (dict(sent_writing1=749),dict(before_writing2=899),dict(pressure0_1=900),
                       dict(first_visitor=0),dict(first_writing=31),dict(contact_turn1=0),
                       dict(coast100=3),dict(ever100=0),dict(fourth=99)):
            with self.assertRaises(ValueError):
                s.check(dict(r,**change))

    def test_fixed_target(self):
        r=self.example()
        self.assertEqual(s.diagnostic(r),[1,1,2,20])
        self.assertEqual(s.diagnostic(dict(r,pressure0_1=799,foreign0=0)),[0,1,2,20])
        self.assertIsNone(s.diagnostic(dict(r,target0=0)))
        with self.assertRaises(ValueError):
            s.diagnostic(dict(r,foreign0=2))

    def test_milestones(self):
        rows=[dict(self.example(),winner=1,reason="science"),
              dict(self.example(),winner=2,reason="science",first_visitor=0,turn=115),
              dict(self.example(),winner=-1,reason="draw")]
        d=s.describe(rows)
        self.assertEqual(d["events"]["first_visitor"]["remaining"]["median"],5)
        self.assertEqual(d["events"]["first_visitor"]["missing"],1)
        self.assertEqual(d["science"]["n"],2)
        self.assertIsNone(d["events"]["first_coast"]["first"]["median"])
        self.assertEqual(d["sources"]["coast"]["percent"],[None]*3)

    def test_pipeline(self):
        with tempfile.TemporaryDirectory() as tmp,contextlib.redirect_stdout(io.StringIO()):
            folder=Path(tmp)
            runs=s.prepare(folder,1,False)
            report=s.summarize(folder,runs,1,False)
            self.assertEqual(report["games"],125)
            self.assertNotIn("__DATA__",(folder/"report.html").read_text(encoding="utf-8"))
            for b in report["batches"].values():
                self.assertEqual(b["runs"]["log"]["common_sha256"],b["runs"]["P"]["csv_sha256"])
                self.assertAlmostEqual(sum(b["total"]["percent"]),100,places=4)
                self.assertEqual(b["audit"]["n"],b["group"]["survivors"])
            (folder/"fresh_P.csv").write_bytes(b"modified")
            with self.assertRaises(ValueError):
                s.summarize(folder,runs,1,False)
