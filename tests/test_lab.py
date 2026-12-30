import io
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import lab
from competition import contrasts
from compare import compare


class TestLab(unittest.TestCase):
    def setUp(self):
        self.profile = json.loads(lab.PROFILE.read_text())
        self.exp = self.profile["experiment"]

    def test_target(self):
        lab.check_profile(self.profile)
        self.profile["target"]["game_modes"] = []
        with self.assertRaises(ValueError):
            lab.check_profile(self.profile)

    def test_threads_and_pairing(self):
        serial, _, raw = lab.engine(self.exp, 100, 1)
        parallel, _, raw2 = lab.engine(self.exp, 100, 4)
        self.assertEqual(raw, raw2)
        self.assertEqual(len(serial), 100)
        off, _, _ = lab.engine(self.exp, 100, 2, enabled=False)
        self.assertEqual({r["society"] for r in off}, {0})
        self.assertNotEqual(lab.differences(serial, off)["cities"]["mean_on_minus_off"], 0)
        with self.assertRaises(ValueError):
            lab.differences(parallel, off[::-1])

    def test_player_trace(self):
        trace = lab.engine(self.exp, 1, 1, trace=True)
        self.assertEqual(trace, lab.engine(self.exp, 1, 1, trace=True))
        memory = {}
        for frame in trace:
            visible = {t[0] for t in frame["tiles"] if t[-1]}
            self.assertTrue(set(frame["threats"]) <= visible)
            self.assertEqual(len(frame["threats"]), frame["warnings"])
            self.assertEqual(len(frame["city_tiles"]), frame["cities"])
            self.assertLess(frame["seen"], 84*54)
            for p, land, feature, owner, visible in frame["tiles"]:
                current = (land, feature, owner)
                if not visible:
                    self.assertEqual(memory[p], current)
                memory[p] = current
        self.assertEqual(len(memory), trace[-1]["seen"])

    def test_asymmetry(self):
        boosted = lab.engine(self.exp, 100, 2)[0]
        self.exp["rival_supply_bonus_pct"] = 0
        equal = lab.engine(self.exp, 100, 2)[0]
        self.assertNotEqual(boosted, equal)
        self.exp["rival_supply_bonus_pct"] = -1
        with self.assertRaises(ValueError):
            lab.check_profile(self.profile)

    def test_horizon(self):
        self.exp.update(rounds=1, player_policy="watch")
        rows, seconds, _ = lab.engine(self.exp, 10, 1)
        self.assertIsNone(lab.summarize(rows, seconds)["second_city_median_if_settled"])
        with self.assertRaises(RuntimeError):
            lab.engine(self.exp, 0, 1)

    def test_war_control_and_pairing(self):
        groups = {}
        for flag in (False, True):
            for bonus in (0, 30):
                exp = dict(self.exp, warfare=flag, rival_supply_bonus_pct=bonus)
                rows = lab.engine(exp, 60, 2)[0]
                groups[("war" if flag else "peace") + str(bonus)] = rows
                self.assertEqual(any(r["first_war"] for r in rows), flag)
                if not flag:
                    self.assertFalse(any(r["taken"] or r["ceded"] or r["battles"] for r in rows))
                for r in rows:
                    self.assertEqual(r["survived"], int(r["cities"] > 0))
        self.assertEqual(contrasts(groups)["survived"]["peace"][0], 0)
        groups["war30"].reverse()
        with self.assertRaises(ValueError):
            contrasts(groups)

    def test_elimination_replay(self):
        self.exp.update(first_seed=171)
        trace = lab.engine(self.exp, 1, 1, trace=True)
        self.assertGreater(trace[-1]["eliminated"], 0)
        for frame in trace:
            visible = {t[0] for t in frame["tiles"] if t[-1]}
            for pos, side, hp in frame["soldiers"]:
                self.assertIn(pos, visible)
                self.assertTrue(1 <= hp <= 5)
            if frame["eliminated"]:
                self.assertFalse(visible or frame["soldiers"] or frame["population"])
                self.assertEqual(frame["scout"], -1)

    def test_observation_validation(self):
        rows, seconds, _ = lab.engine(self.exp, 5, 1)
        summary = {"profile": self.profile, "on": lab.summarize(rows, seconds)}
        header = (lab.ROOT / "profiles/observations.csv").read_text()
        sample = f'{self.profile["id"]},test-only,trial,50,2,5,3,26,1\n'
        result = compare(summary, io.StringIO(header+sample))
        self.assertEqual(result["means"]["cities"]["observed"], 2)
        extended = header.strip()+",first_war\n"+sample.strip()+",0\n"
        result = compare(summary, io.StringIO(extended))
        self.assertEqual(result["means"]["war_pct"]["observed"], 0)
        self.assertEqual(result["means"]["survival_pct"]["observed"], 100)
        self.assertEqual(compare(summary, io.StringIO(extended[:-2]+"\n"))["war_observations"], 0)
        with self.assertRaises(ValueError):
            compare(summary, io.StringIO(extended[:-2]+"51\n"))
        for text in ("", sample*2, sample.replace(",50,", ",30,"), sample.rstrip()+",hidden\n"):
            with self.assertRaises(ValueError):
                compare(summary, io.StringIO(header+text))


if __name__ == "__main__":
    unittest.main()
