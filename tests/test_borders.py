from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import borders


class BorderTests(unittest.TestCase):
    def test_radius_checks(self):
        row = {k+"0":0 for k in borders.clock.FIELDS+borders.clock.SITES+borders.FIELDS}
        row.update(turn=120, radio0=100, land0=92, shore0=101, flat0=101, appeal0=101,
                   ready0=101, start0=101, complete0=103, output0=103, producing0=18,
                   starts0=1, built0=1, coast0=72, active0=18, alive0=1, owned0=19,
                   writing0=0, artifacts0=0, foreign0=0, target0=60,
                   within2_0=101, within3_0=101, ring2_0=1)
        self.assertEqual(borders.player_record(row,0,"W")["ring2"],1)
        for changes in (dict(within3_0=102), dict(within1_0=100), dict(owned0=0),
                        dict(ring2_0=0), dict(ring2_0=0,ring3_0=1)):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                borders.player_record(row|changes,0,"W")

    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.path = Path(temp.name)
        borders.collect(cls.path,1,False)
        cls.report = borders.summarize(cls.path,False)

    def test_matched(self):
        d = self.report
        self.assertEqual(d["games"],64)
        self.assertEqual(len(d["csv_sha256"]),80)
        for label,arm in d["arms"].items():
            self.assertEqual(sum(arm["endings"].values()),d["games"])
            for p in arm["policies"].values():
                self.assertEqual(sum(p["sites"].values()),d["games"])
                if label=="O":
                    self.assertEqual(p["totals"]["within3"],p["events"]["ready"]["n"])
        for (a,b),pairs in d["paired"].items():
            for policy,pair in pairs["producing"].items():
                def avg(k):
                    return d["arms"][k]["policies"][policy]["producing"]["avg"]
                self.assertAlmostEqual(pair["delta"],avg(b)-avg(a),delta=0.00002)
                self.assertLessEqual(pair["higher"]+pair["lower"],64)

    def test_frames(self):
        view = self.report["view"]
        self.assertEqual(view["rotation"],"L07")
        self.assertEqual(view["seed"],borders.QUICK[0])
        self.assertEqual(view["frames"][0]["turn"],0)
        for frame in view["frames"]:
            self.assertLessEqual(len(frame["tiles"]),91)
            self.assertEqual(len({t[0] for t in frame["tiles"]}),len(frame["tiles"]))
            for _,_,_,visible,owner,ring,_,_ in frame["tiles"]:
                if owner==0:
                    self.assertTrue(visible)
                    self.assertIn(ring,range(6))
                else:
                    self.assertEqual(ring,-1)

    def test_corruption(self):
        file = self.path/"CL00.csv"
        old = file.read_bytes()
        self.addCleanup(file.write_bytes,old)
        file.write_bytes(old[:-10])
        with self.assertRaisesRegex(ValueError,"Changed batch"):
            borders.summarize(self.path,False)
