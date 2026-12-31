import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
import first


class FirstDecisionTests(unittest.TestCase):
    def test_fit_direction_support_and_fallback(self):
        self.assertEqual(first.fit([]), first.ALWAYS[0])
        self.assertEqual(first.fit([((1,)*20, 0)]), first.ALWAYS[0])
        def sample(i, reward):
            return ((i,)*20, reward)
        for sign in (-1, 1):
            rows = [sample(0, sign)]*4+[sample(1, -sign)]*6
            self.assertEqual(first.fit(rows), [0, 0, int(sign < 0)])
        self.assertEqual(first.fit([sample(0, 1)]+[sample(1, -1)]*10), first.ALWAYS[0])

    def test_pairs_and_branch_audit(self):
        base = {k: 0 for k in first.OBS}
        base.update(first_action=-1, seed=4, winner=0)
        self.assertEqual(first.paired_samples([base], [base]), [])
        for change in (dict(winner=1), dict(seed=5), dict(first_obs_turn=30)):
            with self.assertRaises(ValueError):
                first.paired_samples([base], [base | change])
        d = base | dict(first_action=1)
        f = base | dict(first_action=0, winner=1)
        self.assertEqual(first.paired_samples([d], [f])[0][1], 1)
        with self.assertRaisesRegex(ValueError, "selected branch"):
            first.audit(dict(D=[d], F=[f], C=[f], L=[f | dict(winner=0)]))

    def test_disjoint(self):
        seen = set()
        for seed, n in [*first.BATCHES.values(), *first.QUICK.values(), (2400000, 12000)]:
            batch = range(seed, seed+n)
            self.assertTrue(seen.isdisjoint(batch))
            seen.update(batch)

    def test_train_select_and_execute(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            path = Path(tmp)
            first.prepare(path, 1, False)
            first.train(path, False)
            model = first.load_model(path/"model.json", False)
            self.assertEqual(model["dev_wins"][model["selected"]], max(model["dev_wins"].values()))
            result = first.evaluate(path, 2, False)
            self.assertEqual((result["games"], result["maps"]), (400, 150))
            self.assertFalse(result["adopted"])
            first.write_report(path)
            self.assertNotIn("__DATA__", (path/"report.html").read_text(encoding="utf-8"))
            with self.assertRaises(ValueError):
                first.load_model(path/"model.json", True)
            model["features"][0] = "seed"
            (path/"model.json").write_text(json.dumps(model), encoding="utf-8")
            with self.assertRaises(ValueError):
                first.load_model(path/"model.json", False)
            (path/"train1_D.csv").write_text("changed", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "CSV changed"):
                first.train(path, False)
