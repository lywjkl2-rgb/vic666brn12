import contextlib
import io
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import writers as w
import writer_rules as rules


class WriterTests(unittest.TestCase):
    def test_schedule(self):
        seen=set()
        for start,n in (*w.sources.FULL.values(),*w.sources.QUICK.values(),w.FULL["fresh"],*w.QUICK.values()):
            self.assertTrue(seen.isdisjoint(range(start,start+n)))
            seen.update(range(start,start+n))

    def test_conservation(self):
        r=dict.fromkeys(w.EXTRA,0)
        r.update(turn=40,writer_first=30,writer_awards=2,writer_hired=1,book_slots=2,books=2,all_books=3,all_waiting=1)
        w.check(r,"W")
        for patch in (dict(writer_first=0),dict(all_waiting=0),dict(books=3),dict(writer_awards=26)):
            with self.assertRaises(ValueError):
                w.check(dict(r,**patch),"W")

    def test_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"DebugGameplay.sqlite"
            db=sqlite3.connect(path)
            for table,(_,cols) in rules.TABLES.items():
                db.execute(f"create table {table} ({','.join(cols.split())})")
            db.executescript("""
              insert into GreatPersonIndividuals values ('sample','GREAT_PERSON_CLASS_WRITER','test');
              insert into Eras values ('test',92);
              insert into GameSpeeds values ('GAMESPEED_ONLINE',50);
              insert into GreatWorks values ('sample','GREATWORKOBJECT_WRITING',2);
              insert into Building_GreatWorks values ('BUILDING_AMPHITHEATER','GREATWORKSLOT_WRITING',2);
            """)
            db.close()
            before=path.read_bytes()
            facts=rules.extract(path)
            self.assertEqual(before,path.read_bytes())
            self.assertEqual(facts['base_cost'],{'test':92})
            self.assertEqual(facts['slots'],2)
            self.assertEqual(facts['tourism_by_era'],{'test':[[2]]})
            self.assertNotIn('sample',str(facts))

    def test_pipeline(self):
        with tempfile.TemporaryDirectory() as tmp,contextlib.redirect_stdout(io.StringIO()):
            folder=Path(tmp)
            report=w.summarize(folder,w.prepare(folder,1,False),1,False)
            self.assertEqual(report['games'],100)
            for b in report['batches'].values():
                self.assertEqual(b['groups']['P']['hire']['n'],0)
                self.assertGreater(b['groups']['W']['hire']['n'],0)
                self.assertEqual(b['paired']['primary']['n'],25)
            self.assertNotIn('__DATA__',(folder/'report.html').read_text(encoding='utf-8'))
