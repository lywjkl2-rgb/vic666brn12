from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import resort_clock as clock


class ClockTests(unittest.TestCase):
    def test_order(self):
        row = {k+"0":0 for k in clock.FIELDS+clock.SITES}
        row.update(turn=120, radio0=100, land0=92, shore0=101, flat0=101, appeal0=101,
                   ready0=101, start0=101, complete0=103, output0=103, producing0=18,
                   starts0=1, built0=1, coast0=72, active0=18, alive0=1)
        self.assertEqual(clock.stage(clock.record(row,0)), "produced")
        for k,x in dict(start0=100,complete0=102,radio0=101,flat0=0,producing0=19,
                        project0=100,launch0=115,lost0=101).items():
            with self.subTest(k=k), self.assertRaises(ValueError):
                clock.record(row|{k:x},0)

    def test_zero_and_censoring(self):
        absent = dict.fromkeys(clock.FIELDS+clock.SITES,0)
        absent.update(end=120, coast=0)
        self.assertEqual(clock.stage(absent),"no_radio")
        self.assertEqual(clock.stage(absent|dict(radio=120)),"last_turn")
        self.assertEqual(clock.stage(absent|dict(radio=99,land=1)),"no_overlap")
        self.assertEqual(clock.site_stage(absent|dict(radio=99,shore=100,flat=100,appeal=100)),"no_ready")
        actual = absent|dict(radio=99,land=89,ready=100,start=100,complete=102,output=102,producing=12)
        result = clock.describe([actual,absent])
        self.assertEqual(result["producing"]["avg"],6)
        self.assertEqual(result["positive"]["avg"],12)
        self.assertEqual(result["window"]["avg"],19)
        self.assertIsNone(result["milestones"]["project"]["avg"])

    def test_winner_clock(self):
        row = dict(project=90,launch=101,end=120,radio=87,complete=0)
        players = dict(B=row|dict(radio=95), G=row|dict(complete=90), D=row)
        result = clock.race([(players,row)])
        self.assertEqual(result["duration"]["avg"],31)
        self.assertEqual(result["comparisons"]["B"]["radio"]["after"],1)
        self.assertEqual(result["comparisons"]["G"]["complete"]["same"],1)
        self.assertEqual(result["comparisons"]["D"]["complete"]["missing"],1)

    def test_smoke(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            clock.collect(path,1,False)
            report = clock.summarize(path,False)
            self.assertEqual(report["games"],64)
            self.assertEqual(sum(report["endings"].values()),64)
            for p in report["policies"].values():
                for key in ("stages","sites"):
                    self.assertEqual(sum(p[key].values()),64)
                self.assertEqual(sum(p["bins"]),64)
                self.assertEqual(p["positive"]["n"],p["stages"]["produced"])
            (path/"newL00.csv").write_bytes(b"bad")
            with self.assertRaisesRegex(ValueError,"Changed batch"):
                clock.summarize(path,False)
