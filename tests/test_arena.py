import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import arena
import search


class ArenaTests(unittest.TestCase):
    def test_rotation_and_attribution(self):
        for policy in arena.FIELD:
            seats, positions, games = set(), set(), []
            for k in range(8):
                lineup, rotation = arena.lineup(k)
                seat = lineup.index(policy)
                seats.add(seat)
                positions.add((seat+rotation) % 8)
                games.append([dict(winner=seat, reason="culture"), dict(winner=-1, reason="draw"),
                              dict(winner=-1, reason="timeout")])
            self.assertEqual(len(seats), 8)
            self.assertEqual(len(positions), 8)
            result = arena.tournament(games)
            self.assertEqual(result["wins"][policy], 8)
            self.assertEqual(result["draws"], 8)
            self.assertEqual(result["timeouts"], 8)
            if policy == "53":
                self.assertAlmostEqual(result["approx_95_half_width_pp"], 1.96*100/3)

    def test_same_as_search(self):
        plans = arena.load_plans()
        self.assertEqual(plans["53"], search.Plan(4, 4, 19, 2, 2, 0, 1))
        old = search.run_batch([plans["53"]], arena.SEED, 10, 1)[0][0]
        new = arena.play(plans, ["53"], 10, 3, 30, 0)[0]
        for a, b in zip(old, new, strict=True):
            self.assertEqual({k: a[k] for k in b}, b)
        args = (plans, arena.FIELD, 10)
        self.assertEqual(arena.play(*args, 1, 0, 6)[0], arena.play(*args, 4, 0, 6)[0])

    def test_bad_inputs(self):
        plans = arena.load_plans()
        for seats, rotation, pct, view in [([], 0, 100, None), (["53"]*2, 0, 100, None),
                                            (["53"], 8, 100, None), (["53"], 0, 0, None),
                                            (["53"], 0, 100, 50)]:
            with self.assertRaises(ValueError):
                arena.play(plans, seats, 2, 1, 30, rotation, pct, view)

    def test_complete_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            report = arena.run(folder, 2, 2)
            self.assertEqual(report["games"], 88)
            for key, data in report["runs"].items():
                raw = (folder / (key+".csv")).read_bytes()
                self.assertEqual(data["csv_sha256"], hashlib.sha256(raw).hexdigest())
            for view in json.loads((folder / "views.json").read_text()):
                self.assertEqual(view["metrics"][1], 50)
                self.assertEqual(len(view["tiles"]), view["metrics"][8])
                self.assertLess(len(view["tiles"]), 84*54)
            arena.write_report(folder)
            self.assertNotIn("__DATA__", (folder / "report.html").read_text(encoding="utf-8"))
