import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import roster as r


class RosterTests(unittest.TestCase):
    def test_compare(self):
        data=json.loads((r.ROOT/"research/step-30-rules.json").read_text())
        with self.assertRaises(ValueError):
            r.compare(data)
        data.update(source="gameplay_cache",works_per_writer={"2":29},tourism_column={"2":50,"4":8})
        for era in ("CLASSICAL","MEDIEVAL","MODERN","INFORMATION"):
            data["candidates"]["ERA_"+era]+=1
        self.assertEqual(r.compare(data),json.loads((r.ROOT/"research/step-31-comparison.json").read_text()))
        data["tourism_column"]["4"]=10
        with self.assertRaises(ValueError):
            r.compare(data)

    def test_schedule(self):
        seen=set()
        for start,n in (*r.writers.FULL.values(),*r.writers.QUICK.values(),r.FULL["fresh"],*r.QUICK.values()):
            self.assertTrue(seen.isdisjoint(range(start,start+n)))
            seen.update(range(start,start+n))

    def test_pipeline(self):
        with tempfile.TemporaryDirectory() as tmp,contextlib.redirect_stdout(io.StringIO()):
            folder=Path(tmp)
            report=r.summarize(folder,r.prepare(folder,1,False),1,False)
            self.assertEqual(report['games'],100)
            for b in report['batches'].values():
                self.assertEqual(b['paired']['primary']['n'],25)
                self.assertGreater(b['groups']['D']['second']['n'],0)
            self.assertNotIn('__DATA__',(folder/'report.html').read_text(encoding='utf-8'))
