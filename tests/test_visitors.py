from contextlib import redirect_stderr
import io
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import visitor_audit as va
import tourism_rules as tr


class VisitorTests(unittest.TestCase):
    def test_cache(self):
        cache = va.read(va.CACHE)
        public = va.read(va.RESEARCH/"step-37-rules.json")
        old = va.read(va.RESEARCH/"step-31-comparison.json")
        result = va.compare(cache, public, old)
        self.assertEqual(result["counts"], {"match":14})
        self.assertEqual(sum(result["works"]["WRITING"].values()), 59)
        self.assertEqual(sum(result["writer_linked"].values()), 58)
        del cache["appeal_scaling"]
        cache["cost"]["ONLINE"] = 60
        self.assertEqual(va.compare(cache, public, old)["counts"],
                         {"missing":2, "match":11, "different":1})
        cache["cost"]["ONLINE"] = True
        with self.assertRaises(ValueError):
            va.compare(cache, public, old)

    def test_recover(self):
        self.assertEqual(va.recover([([49, 49], 0)]), [50, None])
        self.assertEqual(va.recover([([100], 1)]), [51, 100])
        self.assertEqual(va.recover([([799,799], 0), ([800], 1)]), [800,800])
        for bad in ([], [([1,1],1)], [([50],0), ([49],1)]):
            with self.assertRaises(ValueError):
                va.recover(bad)

    def test_inversion(self):
        for d in range(1, 31):
            for a in range(21):
                amounts = [a, 20-a, 3*a]
                count = sum(x//d for x in amounts)
                expected = [n for n in range(1, 62) if sum(x//n for x in amounts) == count]
                self.assertEqual(va.recover([(amounts, count)]),
                                 [min(expected), max(expected) if count else None])

    def test_outgoing(self):
        rows = [([799,799],0,99,1,[0]), ([800,0],1,100,1,[800]), ([0],0,0,0,[1600])]
        self.assertEqual(va.inspect_case(rows),dict(foreign=800,domestic=50,foreign_rows=3,domestic_rows=2))

    def test_cache_selection(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"LOCALAPPDATA":tmp,"OneDrive":tmp}), \
                patch.object(Path, "home", return_value=Path(tmp)), redirect_stderr(io.StringIO()):
            with self.assertRaisesRegex(ValueError,"찾지 못"):
                tr.locate()
            base = Path(tmp)/"Sid Meier's Civilization VI/Cache/DebugGameplay.sqlite"
            old = Path(tmp)/"Documents/My Games"/base.relative_to(tmp)
            new = Path(tmp)/"Firaxis Games"/base.relative_to(tmp)
            old.parent.mkdir(parents=True)
            old.touch()
            os.utime(old, (100,100))
            self.assertEqual(tr.locate(), old.resolve())
            new.parent.mkdir(parents=True)
            new.touch()
            with self.assertRaises(ValueError):
                tr.locate()
            with patch("builtins.input", return_value="1"):
                self.assertEqual(tr.locate(True), new.resolve())
            with patch("builtins.input", return_value=""):
                with self.assertRaises(ValueError):
                    tr.locate(True)
