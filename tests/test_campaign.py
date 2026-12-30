import io
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import campaign
import lab
from compare import compare


class CampaignTests(unittest.TestCase):
    def test_threads_and_results(self):
        rows, seconds, raw = campaign.run(42, 60, 200, 1, 0, 1, 30)
        self.assertEqual(raw, campaign.run(42, 60, 200, 4, 0, 1, 30)[2])
        s = campaign.aggregate(rows, seconds, raw)
        self.assertEqual(sum(s[k] for k in ("win", "draw", "loss", "timeout")), 60)
        self.assertTrue(s["mean"]["treaties"] > 0)
        self.assertTrue(s["mean"]["threats_seen"] > 0)
        self.assertEqual(campaign.outcome(dict(reason="draw", player_finished=0, winner=-1)), "loss")
        self.assertEqual(campaign.outcome(dict(reason="draw", player_finished=1, winner=-1)), "draw")
        self.assertTrue(all(not r["treaties"] for r in campaign.run(42, 15, 200, 2, 1, 0, 30)[0]))

    def test_fixed_turn(self):
        rows, seconds, _ = campaign.run(42, 10, 50, 2, 0, 1, 30)
        self.assertTrue(all(campaign.outcome(r) == "timeout" and r["turn"] == 50 for r in rows))
        profile = json.loads(lab.PROFILE.read_text())
        summary = dict(profile=profile, on=lab.summarize(rows, seconds))
        header = (lab.ROOT / "profiles/observations.csv").read_text().splitlines()[0]
        example = ",".join([profile["id"], "test", "fixture", "50", "2", "5", "1", "21", "1"])
        self.assertEqual(compare(summary, io.StringIO(header + "\n" + example))["model_episodes"], 10)

    def test_pairing(self):
        a = [(42, True), (43, False)]
        b = [(42, False), (43, False)]
        self.assertEqual(campaign.paired(a, b)["win_difference_pp"], 50)
        with self.assertRaises(ValueError):
            campaign.paired(a, b[::-1])
