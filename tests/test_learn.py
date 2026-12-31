import contextlib
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import learn


class LearnTests(unittest.TestCase):
    def test_bandit(self):
        x = tuple(range(len(learn.FEATURES)))
        y = x[:-1]+(30,)
        samples = [(x, 0, 2), (x, 1, 0), (y, 0, 0), (y, 1, 2)]
        split = learn.fit(samples)
        self.assertEqual(split, (14, 14, 1))
        self.assertEqual(learn.predict([split]*3, x), 0)
        self.assertEqual(learn.predict([split]*3, y), 1)
        self.assertEqual(learn.fit([(x, 0, 2), (x, 1, 0)]), (0, -1, 0))
        with self.assertRaises(ValueError):
            learn.fit([])
        for reason, finished, score in [("draw", 0, 0), ("draw", 1, 1), ("timeout", 0, 1)]:
            self.assertEqual(learn.score2(dict(reason=reason, player_finished=finished, winner=-1)), score)

    def test_schema_and_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            args = out, "test", 970000, 12
            policy = [(14, -5, 1), (1, 10, 0), (7, 1, 1)]
            a, _ = learn.rollout(*args, 1, "mixed", 100, policy)
            b, _ = learn.rollout(*args, 4, "mixed", 100, policy)
            self.assertEqual(a, b)
            for bad in ("1", "x"*12, [(15, 0, 1)]*3, [(0, 0, 2)]*3, [(0, 1, 1)]):
                with self.assertRaises(ValueError):
                    learn.rollout(*args, 1, "base", 100, bad)

    def test_partitions(self):
        used = set(range(1000000, 1036000))
        for seed, maps, _, _ in learn.EVAL.values():
            block = set(range(seed, seed+maps))
            self.assertFalse(used & block)
            used.update(block)
        self.assertFalse({"seed", "winner", "reason", "turn", "id"} & set(learn.FEATURES))

    def test_pipeline(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            first = learn.train(out, 2, False)
            learn.train(out/"balanced", 2, False, "balanced")
            frozen = (out/"model.json").read_bytes()
            with contextlib.redirect_stdout(io.StringIO()):
                summary = learn.summarize(out, 2, False)
            self.assertEqual(frozen, (out/"model.json").read_bytes())
            self.assertEqual(summary["games"], 1432)
            self.assertEqual(len(first["voters"]), 3)
            self.assertEqual(hashlib.sha256((out/"main_learned.csv").read_bytes()).hexdigest(),
                             summary["evaluation"]["main"]["53"]["runs"]["learned"]["csv_sha256"])
            learn.write_report(out)
            self.assertNotIn("__DATA__", (out/"report.html").read_text(encoding="utf-8"))
            first["features"] = ["seed"]
            (out/"model.json").write_text(json.dumps(first))
            with self.assertRaises(ValueError):
                learn.load_model(out/"model.json")
