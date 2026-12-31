import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import campaign
import search


class SearchTests(unittest.TestCase):
    def test_grid_and_selection(self):
        grid = search.candidates()
        self.assertEqual(len(set(grid)), 2400)
        self.assertEqual(grid, search.candidates())
        rows = [(9, "WW"), (4, "WW"), (5, "WL"), (7, "DW")]
        self.assertEqual(search.select(rows, 3), ([4, 7, 5], 3))
        self.assertEqual(search.select(rows[::-1], 4), ([4, 7, 5, 9], 3))

    def test_batch(self):
        plans = [search.Plan(), search.Plan(reserve=38), search.Plan(science_pct=0)]
        batches, _ = search.run_batch(plans, 6000, 20, 1)
        self.assertEqual(batches, search.run_batch(plans, 6000, 20, 4)[0])
        for idx, batch in enumerate(batches):
            old, _, _ = campaign.run(6000, 20, 200, 2, int(idx == 2), 1, 30,
                                     field=(5 if idx == 1 else 0, 2))
            for a, b in zip(old, batch, strict=True):
                self.assertEqual(a, {k: b[k] for k in a})

    def test_guardrails(self):
        for plans in ([], [search.Plan(science_pct=105)], [search.Plan(declare_at=7)]):
            with self.assertRaises(ValueError):
                search.run_batch(plans, 12, 1, 1)
        with self.assertRaises(ValueError):
            search.evaluate(None, dict(stages=[dict(seed=800000, maps=20)]), 1, True)

    def test_small_search(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            result = search.screening(out, 2, False)
            self.assertEqual(len(result["finalists"]), 3)
            self.assertEqual(result, json.loads((out / "frozen.json").read_text()))
            digest = (out / "frozen.json").read_bytes()
            report = search.finish(out, 2, False)
            self.assertEqual(digest, (out / "frozen.json").read_bytes())
            self.assertEqual(report["screening_games"], 432)
            self.assertEqual(report["validation_games"], 450)
            self.assertEqual(report["sensitivity_games"], 180)
            search.replay(out / "frozen.json", out, 1, 693000, 30, 1)
            self.assertEqual((out / "pick1.csv").read_bytes(), (out / "replay.csv").read_bytes())
            self.assertEqual(report["validation"]["arms"]["pick1"]["settings"],
                             result["finalists"][0]["plan"])
