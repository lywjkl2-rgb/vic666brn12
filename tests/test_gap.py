from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import gap
import league


class GapTests(unittest.TestCase):
    def test_link_rounding_and_target(self):
        row = {x:0 for x in gap.EXTRA}
        row.update(alive0=1, alive1=1, alive2=1, writing0=1600, met0=2,
                   domestic1=5, domestic2=6, sent0_1=1599, bonus0_1=100,
                   foreign0=1, target0=7)
        a = gap.diagnose(row, league.IDS, "A")
        self.assertEqual((a["missed"], a["residual"], a["full"], a["adjusted"]), (1701,799,4,5))
        self.assertIsNone(gap.diagnose(row,league.IDS,"D"))
        row["sent0_2"]=1
        with self.assertRaises(ValueError):
            gap.diagnose(row,league.IDS,"A")

    def test_passive(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            gap.collect(folder,1,False)
            report = gap.summarize(folder,False)
            plans = {k:list(league.astuple(v)) for k,v in league.field().items()}
            for key,(order,rot) in gap.evolve.schedule().items():
                raw = league.run_lineup(plans,order,rot,*gap.QUICK,1)[2]
                data = (folder/("new"+key+".csv")).read_text()
                self.assertEqual(raw,"".join(x.rsplit(",",len(gap.EXTRA))[0]+"\n" for x in data.splitlines()))
            for k,g in report["groups"].items():
                self.assertEqual(g["n"]+g["eliminated"],report["outcomes"]["science"])
                self.assertEqual(set(g["links"]),set(league.IDS)-{k})
                a=g["means"]
                self.assertAlmostEqual(a["sent"],800*a["visitors"]+a["residual"],delta=.05)
