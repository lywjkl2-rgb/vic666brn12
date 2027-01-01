import contextlib
import io
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import culture as c


class CultureTests(unittest.TestCase):
    def test_schedule(self):
        self.assertEqual(c.FULL["anchor"],c.once.FULL["anchor"])
        self.assertEqual(c.FULL["fresh"],(4000000,30000))
        seen=set()
        for seed,n in (*c.once.FULL.values(),*c.once.QUICK.values(),
                       c.FULL["fresh"],*c.QUICK.values()):
            ids=range(seed,seed+n)
            self.assertTrue(seen.isdisjoint(ids))
            seen.update(ids)

    def test_endings(self):
        for k,w,why,own in (("win",0,"culture",1),("opponent",2,"science",0),
                            ("shared",-1,"draw",1),("others_tied",-1,"draw",0),
                            ("timeout",-1,"timeout",0)):
            self.assertEqual(c.outcome(dict(winner=w,reason=why,player_finished=own)),k)

    def test_milestone_denominators(self):
        rows=[]
        for events,completed in (([],0),([92],0),([90,90],0),([90,91,99],3),
                                 ([80,82,92,100,110],7),([82,82,92,99,114,114],9)):
            row=dict.fromkeys(c.EXTRA,0)
            row.update(zip(c.MILESTONES,events))
            row.update(festivals=completed,turn=114,eliminated=0)
            rows.append(row)
        result=c.profile(rows)
        self.assertEqual(list(result["stages"].values()),[1]*6)
        self.assertEqual(result["completed"][0],3)
        self.assertEqual(result["completed"][8],1)
        self.assertEqual(result["times"]["festival_start"]["n"],4)
        self.assertEqual(result["spans"]["festival_start"]["median"],.5)
        self.assertEqual(result["spans"]["festival_eighth"]["median"],0)
        self.assertIsNone(c.profile([])["times"]["culture_goal"]["median"])

    def test_early_end_and_elimination(self):
        row=dict.fromkeys(c.EXTRA,0)
        row.update(turn=100,eliminated=0,track_cities100=6,track_population100=27,
                   track_culture100=2400,track_base100=400,track_people100=600)
        g=c.growth([row,dict(row,turn=99),dict(row,eliminated=100)],100)
        self.assertEqual((g["n"],g["ended"],g["eliminated"]),(1,1,1))
        self.assertEqual(g["theatre"],1400)
        self.assertIsNone(c.growth([row],120)["culture"])

    def test_pipeline(self):
        with tempfile.TemporaryDirectory() as tmp,contextlib.redirect_stdout(io.StringIO()):
            p=Path(tmp)
            runs=c.prepare(p,1,False)
            d=c.summarize(p,runs,1,False)
            self.assertEqual((d["maps"],d["games"]),(50,100))
            for batch in d["batches"].values():
                g=batch["groups"]
                self.assertEqual(sum(g[k]["n"] for k in c.OUTCOMES),25)
                self.assertEqual(sum(g["opponent"]["completed"]),g["opponent"]["n"])
                self.assertEqual(g["win"]["n"],batch["runs"]["off"]["win"])
            c.write_report(p,d)
            self.assertNotIn("__DATA__",(p/"report.html").read_text(encoding="utf-8"))
            rows=c.read(p,"fresh",runs["fresh"],False)
            with self.assertRaises(ValueError):
                c.check(dict(rows[0],festival_start=201))
            with self.assertRaises(ValueError):
                c.check(dict(rows[0],track_culture25=-1))
            (p/"fresh_off.csv").write_bytes(b"bad")
            with self.assertRaises(ValueError):
                c.read(p,"fresh",runs["fresh"],False)
