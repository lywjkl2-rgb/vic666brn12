from collections import Counter
import csv
from dataclasses import asdict
import json
from pathlib import Path
import random
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
import generations as g


class GenerationTests(unittest.TestCase):
    def test_all_paths(self):
        _, parent, used, _ = g.load_previous()

        def walk(plan, past, counts, rng, depth):
            if depth == 4:
                return
            kids, axes = g.propose(plan, past, counts, rng)
            self.assertTrue(past.isdisjoint(kids.values()))
            self.assertEqual(len(set(kids.values())), 3)
            for name, child in kids.items():
                changed = {k for k, v in asdict(plan).items() if getattr(child, k) != v}
                self.assertEqual(changed, {axes["XY".index(letter)] for letter in name})
                for axis in changed:
                    self.assertEqual(getattr(child, axis), getattr(kids["XY"], axis))
                branch = random.Random()
                branch.setstate(rng.getstate())
                walk(child, past.union(kids.values()), counts+Counter(axes), branch, depth+1)

        walk(parent, used, Counter(), random.Random(35), 0)

    def test_cost_and_separation(self):
        used = set()
        for preset, batches in g.BATCHES.items():
            for first, n in batches:
                self.assertGreater(first, 5100511)
                seeds = set(range(first, first+n))
                self.assertTrue(used.isdisjoint(seeds))
                used.update(seeds)
            games = sum(n*w*16 for (_, n), w in zip(batches, [4]*4+[5, 2], strict=True))
            self.assertEqual(games, dict(full=43008, laptop=5376, quick=736)[preset])

    def test_effects_and_ties(self):
        result = g.effects(dict(P=18, X=25, Y=15, XY=31), 100)
        self.assertEqual(result, dict(X=7, Y=-3, XY=13, X_given_Y=16, Y_given_X=6, interaction=9))
        self.assertEqual(g.best({"Y": {"wins": 19}, "X": {"wins": 19}}, ["X", "Y"]), "X")

    def test_pipeline(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            r, masks = g.run(root, 1, "quick")
            self.assertEqual(r["games"], 736)
            self.assertEqual(r["active"], "D")
            self.assertEqual(len(r["csv_sha256"]), 368)
            self.assertEqual(set(masks), {"D", r["selected"]})
            frozen = json.loads((root/"selection.json").read_text())
            self.assertNotIn("validation", frozen)
            self.assertEqual(frozen["selected"], r["selected"])
            for h in r["history"]:
                self.assertEqual(h["plans"]["P"], r["finalists"][h["source"]])
                self.assertEqual(h["plans"][h["chosen"]], r["finalists"][h["label"]])
            for player, outcomes in masks.items():
                for bit, (key, (order, _)) in enumerate(g.evolve.schedule().items()):
                    with (root/f"test_{player}_{key}.csv").open() as f:
                        for row, mask in zip(csv.DictReader(f), outcomes, strict=True):
                            self.assertEqual(bool(mask & 1 << bit), int(row["winner"]) == order.index("D"))
