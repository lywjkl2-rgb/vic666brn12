import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import trade as t


class TradeTests(unittest.TestCase):
    def test_schedule(self):
        self.assertEqual(t.FULL["anchor"],t.voyage.FULL["anchor"])
        seen=set()
        for seed,count in (*t.voyage.FULL.values(),*t.voyage.QUICK.values(),t.FULL["fresh"],*t.QUICK.values()):
            ids=range(seed,seed+count)
            self.assertTrue(seen.isdisjoint(ids))
            seen.update(ids)

    def test_partner_ledger(self):
        r=dict.fromkeys(t.EXTRA,0)
        r.update(turn=120,trade_first=60,trade_turns=20,trade_starts=1,trade_length=14,
                 trade_duration1=20,trade_base1=403,trade_extra1=100,met0=2,coast_ready=42)
        r.update({f"pressure0_{j}":800 for j in t.PARTNERS})
        t.check(r,"P")
        for patch in (dict(trade_extra1=101),dict(trade_turns=19),dict(trade_length=16),
                      dict(trade_first=41),dict(met0=0),dict(trade_starts=0),dict(pressure0_1=502)):
            with self.assertRaises(ValueError):
                t.check(dict(r,**patch),"P")
        with self.assertRaises(ValueError):
            t.check(r,"C")

    def test_pair(self):
        a=dict(seed=1,pressure0_1=799,trade_extra1=0,trade_turns=3,pressure1_0=4,foreign0=0)
        b=dict(a,pressure0_1=800,trade_extra1=1,foreign0=1)
        t.check_pair(a,b)
        for patch in (dict(pressure1_0=5),dict(pressure0_1=801),dict(trade_turns=4),dict(seed=2)):
            with self.assertRaises(ValueError):
                t.check_pair(a,dict(b,**patch))
        with self.assertRaises(ValueError):
            t.check_pair(dict(a,trade_turns=0),dict(b,trade_turns=0))

    def test_progress(self):
        score=json.loads((t.ROOT/"research/step-28-progress.json").read_text(encoding="utf-8"))
        for key,n,total in (("project",5,34),("simulator",10,44)):
            self.assertEqual(len(score[key]),n)
            self.assertTrue(all(0<=v<=100/n and why for _,v,why in score[key]))
            self.assertEqual(sum(v for _,v,_ in score[key]),total)

    def test_pipeline(self):
        with tempfile.TemporaryDirectory() as tmp,contextlib.redirect_stdout(io.StringIO()):
            folder=Path(tmp)
            runs=t.prepare(folder,1,False)
            report=t.summarize(folder,runs,1,False)
            self.assertEqual(report["games"],125)
            self.assertNotIn("__DATA__",(folder/"report.html").read_text(encoding="utf-8"))
            for name,b in report["batches"].items():
                m=b["paired"]
                self.assertEqual(m["primary"]["n"],25)
                self.assertEqual(sum(m["reasons"].values()),25)
                self.assertEqual(m["reasons"]["gain"],m["gained"])
                self.assertEqual(m["lost"],0)
                self.assertEqual(m["primary"]["mean"],m["total"]/25)
            (folder/"fresh_P.csv").write_bytes(b"modified")
            with self.assertRaises(ValueError):
                t.summarize(folder,runs,1,False)
