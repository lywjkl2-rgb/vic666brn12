import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import scales
import tourism_rules as tr


class RulesTests(unittest.TestCase):
    def test_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp)/"게임 자료.sqlite"
            db = sqlite3.connect(file)
            db.executescript("""
                CREATE TABLE GlobalParameters(Name, Value);
                INSERT INTO GlobalParameters VALUES ('TOURISM_CULTURE_PER_CITIZEN','100'),
                 ('TOURISM_TOURISM_TO_MOVE_CITIZEN','200'),('TOURISM_PRIVATE','secret');
                CREATE TABLE GameSpeeds(GameSpeedType, CostMultiplier);
                INSERT INTO GameSpeeds VALUES ('GAMESPEED_STANDARD',100),('GAMESPEED_ONLINE',50);
                CREATE TABLE GreatWorks(GreatWorkObjectType,Tourism,Name);
                INSERT INTO GreatWorks VALUES ('GREATWORKOBJECT_WRITING',2,'secret');
                CREATE TABLE GameSpeed_Scalings(GameSpeedType,ScalingType,DefaultCostMultiplier);
                INSERT INTO GameSpeed_Scalings VALUES ('GAMESPEED_ONLINE','SCALING_HALF',66);
                CREATE TABLE Improvement_Tourism(ImprovementType,TourismSource,ScalingFactor);
                INSERT INTO Improvement_Tourism VALUES ('IMPROVEMENT_BEACH_RESORT','TOURISMSOURCE_APPEAL',100);
            """)
            db.close()
            before = file.read_bytes()
            data = tr.extract(file)
            self.assertEqual(file.read_bytes(),before)
            self.assertNotIn("secret",json.dumps(data))
            self.assertEqual(data["work_counts_by_tourism"]["WRITING"],{"2":1})
            self.assertEqual(data["other_online_scales"],{"HALF":66})
            self.assertEqual(data["appeal_scaling"],{"BEACH_RESORT":100})
            self.assertEqual(data["parameters"]["TOURISM_TO_MOVE_CITIZEN"],200)
            with self.assertRaises(sqlite3.Error):
                tr.extract(Path(tmp)/"missing")
            self.assertFalse((Path(tmp)/"missing").exists())

    def test_incomplete(self):
        with self.assertRaises(ValueError):
            tr.validate(dict(parameters={}))
        with self.assertRaises(ValueError):
            tr.selected([("X",1),("X",2)],"",("X",))

    def test_reference(self):
        ref=scales.read("37-rules")
        self.assertEqual(ref["base"] | ref["expansion2"],ref["parameters"])
        home,away=(ref["parameters"][k] for k in tr.PARAMS[:2])
        self.assertEqual(scales.CASES["D"],(home,8*away))
        self.assertEqual(scales.CASES["A"],(home//2,4*away))
        self.assertEqual(ref["cost"]["ONLINE"],scales.read("30-rules")["online"])

    def test_pipeline(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)
            scales.collect(path,1,False)
            data=scales.summarize(path,False)
            for key,ends in data["endings"].items():
                self.assertEqual(sum(ends.values()),64)
                self.assertEqual(sum(data["wins"][key].values()),64-ends["draw"]-ends["timeout"])
            for g in data["groups"].values():
                a=g["averages"]
                self.assertLessEqual(a["C"]["visitors"],a["A"]["visitors"])
                self.assertLessEqual(a["B"]["target"],a["A"]["target"])
                self.assertEqual(a["A"]["visitors"],a["B"]["visitors"])
