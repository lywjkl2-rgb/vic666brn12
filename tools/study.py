"""Matched tests of campaign rules, military policy and capital control."""
import argparse
from dataclasses import asdict, dataclass, replace
import json
from pathlib import Path

import campaign
from lab import PROFILE, ROOT, check_profile, dump


@dataclass(frozen=True)
class Arm:
    focus: int = 0
    bonus: int = 30
    cost: int = 72
    unlock: int = 100
    rotation: int = 0
    respond: bool = True
    explore: bool = False
    capitals: bool = False
    region_only: bool = False

    def args(self):
        return (self.cost, self.unlock, self.rotation, int(self.respond),
                int(self.explore), int(self.capitals), int(self.region_only))


BASE = Arm()
MILITARY = Arm(explore=True, capitals=True)
ARMS = {
    "base": BASE, "equal": Arm(bonus=0), "boost": Arm(bonus=60),
    "culture": Arm(focus=1), "culture_equal": Arm(focus=1, bonus=0),
    "rotate": Arm(rotation=4), "rotate_culture": Arm(rotation=4, focus=1),
    "expensive": Arm(cost=108), "later": Arm(unlock=125), "ignore": Arm(respond=False),
    "scout": Arm(explore=True), "target": Arm(capitals=True), "both": MILITARY,
    "both_later": replace(MILITARY, unlock=125),
    "region": Arm(region_only=True), "region_both": replace(MILITARY, region_only=True),
}
PAIRS = [("equal", "base"), ("boost", "base"), ("culture", "base"),
         ("culture_equal", "equal"), ("rotate_culture", "rotate"),
         ("rotate", "base"), ("expensive", "base"), ("later", "base"),
         ("ignore", "base"), ("scout", "base"), ("target", "base"),
         ("both", "base"), ("both_later", "both")]


def audit(rows):
    for r in rows:
        if not (1 <= r["peak_held"] <= r["capitals_seen"] <= 4
                and 0 <= r["seats_held_four"] <= r["seats_ready"] <= r["seats_held_three"]
                <= r["seats_held_two"] <= 8 and r["seats_ready"] <= r["seats_seen_all"] <= 8):
            raise ValueError("Impossible capital counts")
        if r["reason"] == "region" and r["seats_held_four"] != 1:
            raise ValueError("Missing regional winner")
    return dict(seats=len(rows)*8,
                **{key: sum(r[key] for r in rows) for key in campaign.AUDIT[2:]},
                region_maps=sum(r["seats_held_four"] > 0 for r in rows),
                first_region_seed=next((r["seed"] for r in rows if r["seats_held_four"]), None))


def write_report(folder, report):
    template = (ROOT / "tools/study_report.html").read_text(encoding="utf-8")
    payload = json.dumps(report, ensure_ascii=False).replace("<", r"\u003c")
    (folder / "report.html").write_text(template.replace("__DATA__", payload), encoding="utf-8")


def study(folder, seed, games, threads, verbose=False):
    profile = json.loads(PROFILE.read_text(encoding="utf-8"))
    check_profile(profile)
    folder.mkdir(exist_ok=True, parents=True)
    report = dict(model="Frontier Lab 0.5", profile_id=profile["id"], seed=seed,
                  games=games, threads=threads, societies=True, truces=True, arms={})
    wins = {}
    for name, arm in ARMS.items():
        limit = 250 if arm.region_only else 200
        rows, seconds, raw = campaign.run(seed, games, limit, threads, arm.focus,
                                          1, arm.bonus, study=arm.args())
        summary = campaign.aggregate(rows, seconds, raw)
        summary.update(settings=asdict(arm), limit=limit, audit=audit(rows))
        report["arms"][name] = summary
        wins[name] = [(r["seed"], campaign.outcome(r) == "win") for r in rows]
        (folder / (name + ".csv")).write_bytes(raw.encode())
        if verbose:
            print(name, summary["win_pct"], summary["mean"]["turn"], summary["audit"], flush=True)
    report["pairs"] = {a + "_minus_" + b: campaign.paired(wins[a], wins[b]) for a, b in PAIRS}
    (folder / "summary.json").write_text(dump(report) + "\n", encoding="utf-8")
    write_report(folder, report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--games", type=int, default=30)
    parser.add_argument("--threads", type=int, default=1)
    parser.add_argument("--seed", type=int, default=300000)
    parser.add_argument("--out", type=Path, default=ROOT / "out/study")
    args = parser.parse_args()
    if not 1 <= args.games <= 10000:
        parser.error("Choose 1..10000 maps per batch")
    study(args.out, args.seed, args.games, args.threads, verbose=True)
