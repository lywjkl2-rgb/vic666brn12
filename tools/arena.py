"""Evaluate fixed Step 7 plans under matched opposition and seat-balanced cross-play."""
import argparse
from collections import Counter
from dataclasses import asdict, astuple, replace
import hashlib
import json
import math
import os
from pathlib import Path
import statistics
import subprocess

import campaign
from lab import PROFILE, ROOT, check_profile, dump
from search import Plan

SEED = 900000
POLICY = ROOT / "research/step-07-policy.json"
FIELD = ("53", "91", "190", "s53", "s91", "s190", "culture", "science")
TEST = ("53", "s53", "culture", "science")
# label -> (opposing seats, supply bonus, map rotation)
CASES = {
    "equal": ((), 0, 0),
    "base": ((), 30, 0),
    "rich": ((), 60, 0),
    "rotate": ((), 30, 4),
    "labs": (("science",)*7, 30, 0),
    "arts": (("culture",)*7, 30, 0),
    "finalists": (FIELD[:3]*2 + ("53",), 30, 0),
    "mixed": (("science", "culture", "53", "s91", "190", "hybrid", "watch"), 30, 0),
}


def load_plans():
    frozen = json.loads(POLICY.read_text(encoding="utf-8"))
    plans = {str(x["id"]): Plan(**x["plan"]) for x in frozen["finalists"]}
    if tuple(plans) != FIELD[:3] or any(p.science_pct for p in plans.values()):
        raise ValueError("Expected Step 7 finalists in frozen order")
    plans.update({"s"+key: replace(plan, science_pct=100) for key, plan in plans.items()})
    plans.update(culture=Plan(reserve=38, science_pct=0), science=Plan(reserve=38),
                 hybrid=Plan(3, 2, 19, 2, 2, 50, 1), watch=Plan(5, 3, 57, 1, 138, 25, 2))
    return plans


def lineup(k):
    # Player i takes seat i+k and original spawn i+3k, each modulo eight.
    return FIELD[-k:] + FIELD[:-k], 2*k % 8


def play(plans, seats, maps, threads, bonus, rotation, pct=100, view=None):
    binary = ROOT / "build" / ("frontier.exe" if os.name == "nt" else "frontier")
    args = [SEED, maps, threads, bonus, rotation, pct]
    if view is not None:
        args.append(view)
    data = "".join(" ".join(map(str, astuple(plans[key])))+"\n" for key in seats)
    result = subprocess.run([binary, "arena", *map(str, args)], input=data,
                            text=True, capture_output=True)
    if result.returncode:
        raise ValueError(result.stderr.strip())
    if view is not None:
        return json.loads(result.stdout)
    return campaign.parse_run(result, SEED, maps, 200)


def tournament(matches):
    # Count once per map for uncertainty, preserving dependence between rotations.
    counts = [Counter() for _ in matches[0]]
    for k, rows in enumerate(matches):
        seats, _ = lineup(k)
        for count, row in zip(counts, rows, strict=True):
            count[seats[row["winner"]] if row["winner"] >= 0 else row["reason"]] += 1
    total = sum(counts, Counter())
    diff = [100*(c["53"]-c["culture"])/8 for c in counts]
    half = 1.96*statistics.stdev(diff)/math.sqrt(len(diff)) if len(diff)>1 else None
    return dict(games=8*len(counts), wins={key: total[key] for key in FIELD},
                draws=total["draw"], timeouts=total["timeout"],
                vs_culture_pp=statistics.mean(diff), approx_95_half_width_pp=half)


def run(folder, maps, threads):
    profile = json.loads(PROFILE.read_text(encoding="utf-8"))
    check_profile(profile)
    plans = load_plans()
    folder.mkdir(exist_ok=True, parents=True)
    runs, pairs = {}, {}

    def batch(key, seats, bonus, rotation, pct=100):
        rows, seconds, raw = play(plans, seats, maps, threads, bonus, rotation, pct)
        (folder / (key+".csv")).write_bytes(raw.encode())
        runs[key] = dict(seats=seats, bonus=bonus, rotation=rotation, culture_pct=pct,
                         **campaign.aggregate(rows, seconds, raw))
        return rows

    for case, (rivals, bonus, rotation) in CASES.items():
        wins = {}
        for player in TEST:
            rows = batch(case+"_"+player, (player,)+rivals, bonus, rotation)
            wins[player] = [(r["seed"], r["winner"] == 0) for r in rows]
        pairs[case] = {key: campaign.paired(wins["53"], wins[key]) for key in TEST[1:]}
    for pct in (90, 110):
        case = "threshold"+str(pct)
        arms = [batch(case+"_"+key, (key,), 30, 0, pct) for key in TEST[:2]]
        pairs[case] = {"s53": campaign.paired(*[[(r["seed"], r["winner"] == 0)
                                                for r in rows] for rows in arms])}
    matches = []
    for k in range(8):
        seats, rotation = lineup(k)
        matches.append(batch("table"+str(k), seats, 0, rotation))
    report = dict(model="Frontier Lab 0.8", profile_id=profile["id"], seed=SEED, maps=maps,
                  threads=threads, games=maps*len(runs), limit=200, societies=True, truces=True,
                  policy_sha256=hashlib.sha256(POLICY.read_bytes()).hexdigest(),
                  plans={k: asdict(p) for k, p in plans.items()}, cases=list(CASES),
                  runs=runs, pairs=pairs, tournament=tournament(matches),
                  engine_seconds=sum(x["engine_seconds"] for x in runs.values()))
    (folder / "summary.json").write_text(dump(report)+"\n", encoding="utf-8")
    views = [play(plans, ("53",), 1, 1, 30, r, view=50) for r in (0, 4)]
    (folder / "views.json").write_text(dump(views)+"\n", encoding="utf-8")
    return report


def write_report(folder):
    template = (ROOT / "tools/arena_report.html").read_text(encoding="utf-8")
    data = {k: json.loads((folder / (k+".json")).read_text(encoding="utf-8"))
            for k in ("summary", "views")}
    payload = json.dumps(data, ensure_ascii=False).replace("<", r"\u003c")
    (folder / "report.html").write_text(template.replace("__DATA__", payload), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--maps", type=int, default=20)
    parser.add_argument("--threads", type=int, default=1)
    parser.add_argument("--out", type=Path, default=ROOT / "out/arena")
    args = parser.parse_args()
    if not 1 <= args.threads <= 64 or not 1 <= args.maps <= 4096:
        parser.error("Choose 1..64 threads and 1..4096 maps")
    run(args.out, args.maps, args.threads)
    write_report(args.out)
    print(args.out / "report.html")


if __name__ == "__main__":
    main()
