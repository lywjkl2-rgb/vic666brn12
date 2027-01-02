import csv
from dataclasses import asdict
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
import evolve as e


class EvolutionTests(unittest.TestCase):
    def test_mutations(self):
        parent = e.league.field()["D"]
        children = e.mutations(parent)
        self.assertEqual(len(set(children.values())), 10)
        for plan in children.values():
            self.assertEqual(sum(v != asdict(parent)[k] for k, v in asdict(plan).items()), 1)
            self.assertEqual(plan.science_pct, 100)

    def test_schedule(self):
        seen = set()
        for first, n in (*e.QUICK, *e.FULL, e.league.FULL, e.parity.FULL, (2100000, 2000)):
            seeds = set(range(first, first+n))
            self.assertFalse(seeds & seen)
            seen |= seeds
        slots = [order.index("D") for order, _ in e.schedule().values()]
        self.assertEqual(sorted(slots), sorted(list(range(8))*2))

    def test_paired(self):
        d = e.paired([3, 0, 8], [5, 3, 0])
        self.assertEqual((d["gain"], d["loss"]), (3, 2))
        self.assertEqual((d["better"], d["equal"], d["worse"]), (1, 1, 1))
        self.assertAlmostEqual(d["delta_pp"], 100/48)
        self.assertLess(d["ci95_pp"][0], 0)
        with self.assertRaises(ValueError):
            e.paired([1, 2], [1])

    def test_decision(self):
        a = dict(D=dict(wins=4), M02=dict(wins=5), M01=dict(wins=5))
        b = dict(D=dict(blocks=[3, 3]), M01=dict(blocks=[4, 5]))
        self.assertEqual(e.select(a), "M01")
        def decision(lower):
            return e.promote(a, b, "M01", dict(ci95_pp=[lower, 3]))
        self.assertTrue(decision(1))
        self.assertFalse(decision(0))
        b["M01"]["blocks"] = [3, 6]
        self.assertFalse(decision(1))
        b["M01"]["blocks"] = [4, 5]
        a["D"]["wins"] = 5
        self.assertFalse(decision(1))

    def test_pipeline(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            r, records, g = e.run(folder, 1, False)
            self.assertEqual(r["games"], 416)
            self.assertEqual(g["active"], "D")
            self.assertEqual(g["selection"], json.loads((folder/"selection.json").read_text()))
            self.assertEqual(set(records), {"D", r["selected"]})
            self.assertEqual(len(r["csv_sha256"]), 208)
            for k, masks in records.items():
                for i, (key, (order, rot)) in enumerate(e.schedule().items()):
                    with (folder/f"test{k}_{key}.csv").open() as f:
                        for row, mask in zip(csv.DictReader(f), masks, strict=True):
                            self.assertEqual(bool(mask & (1 << i)), int(row["winner"]) == order.index("D"))
                self.assertEqual(sum(x.bit_count() for x in masks), r["validation"][k]["wins"])
