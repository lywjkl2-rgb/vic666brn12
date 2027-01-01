import contextlib
import io
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import once as o


class OnceTests(unittest.TestCase):
    def test_schedule(self):
        self.assertEqual(o.FULL["anchor"],o.declare.FULL["anchor"])
        self.assertEqual(o.FULL["fresh"],(3900000,30000))
        seen=set()
        for seed,n in (*o.declare.FULL.values(),*o.declare.QUICK.values(),
                       o.FULL["fresh"],*o.QUICK.values()):
            ids=range(seed,seed+n)
            self.assertTrue(seen.isdisjoint(ids))
            seen.update(ids)

    @classmethod
    def setUpClass(cls):
        tmp=tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.folder=Path(tmp.name)
        with contextlib.redirect_stdout(io.StringIO()):
            cls.runs=o.prepare(cls.folder,1,False)

    def test_pipeline(self):
        report=o.summarize(self.folder,self.runs,1,False)
        self.assertEqual((report["maps"],report["games"]),(50,150))
        self.assertIsNone(report["selected"])
        for batch in report["batches"].values():
            pairs=batch["contrasts"]
            for metric in pairs["AB"]:
                self.assertAlmostEqual(pairs["AB"][metric]["mean"],
                    pairs["AC"][metric]["mean"]+pairs["CB"][metric]["mean"])
            self.assertEqual(pairs["AC"]["war"]["mean"],0)
        o.write_report(self.folder,report)
        self.assertNotIn("__DATA__",(self.folder/"report.html").read_text(encoding="utf-8"))
        report["batches"]["fresh"]["details"]["repeat"]+=1
        with self.assertRaises(ValueError):
            o.write_report(self.folder,report)

    def test_order_limits(self):
        _,_,c=o.load(self.folder,"fresh",self.runs["fresh"],False)
        row=next(r for r in c if r["opportunity"])
        self.assertEqual(row["sent_four"],1)
        for count in (0,2):
            with self.assertRaises(ValueError):
                o.check(dict(row,sent_four=count),"C")
        with self.assertRaises(ValueError):
            o.check(dict(row,next_four=row["opportunity"]),"C")

    def test_matched_paths(self):
        a,b,c=o.load(self.folder,"anchor",self.runs["anchor"],False)
        i=next(i for i,r in enumerate(c) if r["opportunity"] and not r["next_four"])
        for key in ("winner","first_target","next_four","declare_army"):
            with self.subTest(key=key),self.assertRaises(ValueError):
                altered=c.copy()
                altered[i]=dict(c[i],**{key:c[i][key]+1})
                o.audit(a,b,altered)
