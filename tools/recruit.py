"""Matched peacetime recruitment thresholds with joint civilian starts fixed."""
import argparse
import csv
from dataclasses import astuple, replace
import hashlib
import json
import os
from pathlib import Path
import statistics
import subprocess

import arena
import campaign
import joint
import timing
from lab import PROFILE, ROOT, check_profile

BATCHES = {"anchor": (2100000, 2000), "dev": (2800000, 4000), "fresh": (2900000, 12000)}
QUICK = {name: (2750000+100*i, 25) for i, name in enumerate(BATCHES)}
ARMS = ("4", "3", "5")
AUDIT = ("first_muster", "muster_count", "first_peace_muster", "peace_towns",
         "peace_count", "first_four", "combined_turn", "combined_supply")
MEANS = ("cities50", "population50", "improvements50", "fallen50", "ceded50",
         "muster_count", "peace_count", "fallen", "taken", "ceded", "battles", "joint0")


def check(rows, threshold):
    joint.check(rows, "all")
    for r in rows:
        first, peace = r["first_muster"], r["first_peace_muster"]
        t, remaining = r["combined_turn"], r["combined_supply"]
        if not (0 <= r["peace_count"] <= r["muster_count"] <= r["turn"]
                and 0 <= first <= r["turn"] and bool(first) == bool(r["muster_count"])
                and bool(peace) == bool(r["peace_count"])
                and (first <= peace <= r["turn"] and threshold <= r["peace_towns"] <= 6+r["taken"]
                     if peace else r["peace_towns"] == 0)
                and 0 <= r["first_four"] <= r["turn"]
                and (r["cities50"] < 4 or 0 < r["first_four"] <= 50)
                and (first and max(first,16) <= t <= min(r["turn"],120)
                     and remaining >= 48 and r["joint0"] > 0 if t else remaining == 0)):
            raise ValueError(f"Invalid training log on map {r['seed']}")


def run(folder, name, arm, threads, full):
    seed, n = (BATCHES if full else QUICK)[name]
    plan = replace(arena.load_plans()["53"], recruit_at=int(arm))
    binary = ROOT/"build"/("frontier.exe" if os.name == "nt" else "frontier")
    args = (seed, n, threads, 0, 0, 100, 60, 0, 3)
    result = subprocess.run([binary, "recruit", *map(str, args)], capture_output=True, text=True,
                            input=" ".join(map(str, astuple(plan)))+"\n")
    if result.returncode:
        raise ValueError(result.stderr.strip())
    rows, seconds, raw = campaign.parse_run(result, seed, n, 200, extra=joint.EXTRA+AUDIT)
    check(rows, int(arm))
    stats = campaign.aggregate(rows, seconds, raw)
    if full and name == "anchor" and arm == "4":
        prev = json.loads((ROOT/"research/step-16.json").read_text(encoding="utf-8"))
        prev15 = json.loads((ROOT/"research/step-15.json").read_text(encoding="utf-8"))
        common = "".join(line.rsplit(",", len(AUDIT))[0]+"\n" for line in raw.splitlines())
        digest = hashlib.sha256(common.encode()).hexdigest()
        if not (vars(plan) == prev["model"]["opening"] and
                digest == prev["batches"]["anchor"]["runs"]["D"]["common_sha256"]
                == prev15["batches"]["anchor"]["runs"]["D"]["csv_sha256"]):
            raise ValueError("Baseline differs from Steps 15 and 16")
        stats["common_sha256"] = digest
    turns = [r["first_peace_muster"] for r in rows if r["first_peace_muster"]]
    stats.update(seed=seed, plan=vars(plan), peace_games=len(turns),
                 peace_median=statistics.median(turns) if turns else None,
                 combined_games=sum(r["combined_turn"] > 0 for r in rows),
                 by50={k: sum(0 < r[k] <= 50 for r in rows)
                       for k in ("first_muster","first_peace_muster","first_four","first_war")},
                 averages={k: statistics.mean(r[k] for r in rows) for k in MEANS})
    (folder/f"{name}_{arm}.csv").write_bytes(raw.encode())
    print(name, arm, n, stats["win"], stats["by50"], stats["combined_games"], flush=True)
    return rows, stats


def compare(variant, baseline):
    pair = timing.contrast(variant, baseline)
    changes = pair["only_first"]+pair["only_second"]
    pair["changed"] = changes
    pair["changed_pct"] = 100*changes/len(baseline)
    return pair


def batch(folder, name, threads, full):
    folder.mkdir(exist_ok=True, parents=True)
    runs, pairs = {}, {}
    baseline, runs["4"] = run(folder, name, "4", threads, full)
    for arm in ("3","5"):
        variant, runs[arm] = run(folder, name, arm, threads, full)
        pairs[arm] = compare(variant, baseline)
        print(arm, pairs[arm], flush=True)
        del variant
    return dict(runs=runs, pairs=pairs)


def screen(dev):
    candidates = [k for k, p in dev["pairs"].items()
                  if p["changed_pct"] >= 5 and min(p["only_first"],p["only_second"]) >= 40]
    return max(candidates, key=lambda k: dev["pairs"][k]["changed"], default=None)


def select(dev, fresh):
    improved = [k for k,p in fresh["pairs"].items()
                if p["win_difference_pp"] > 0 and p["p"] < .025]
    if not improved:
        return "4"
    best = max(dev["runs"][k]["win"] for k in improved)
    tied = [k for k in improved if dev["runs"][k]["win"] == best]
    return tied[0] if len(tied) == 1 else "4"


def summarize(folder, threads, full, batches):
    runs = [r for b in batches.values() for r in b["runs"].values()]
    report = dict(version="Frontier Lab 0.17", full=full, threads=threads,
                  games=sum(r["games"] for r in runs), maps=sum(b["runs"]["4"]["games"] for b in batches.values()),
                  engine_seconds=sum(r["engine_seconds"] for r in runs), primary="fresh",
                  bonus=0, societies=True, truces=True, rotation=0, limit=200, priority=[16,60],
                  civilian_window=[16,120], joint="all", culture_pct=100, pair_cutoff=.025,
                  learning_candidate=screen(batches["dev"]) if full else None,
                  selected=select(batches["dev"], batches["fresh"]) if full else None, batches=batches)
    timing.save(folder/"summary.json", report)
    return report


def evaluate(folder, threads, full, replay=False):
    check_profile(json.loads(PROFILE.read_text(encoding="utf-8")))
    if replay:
        frozen = json.loads((ROOT/"research/step-17.json").read_text(encoding="utf-8"))
    batches = {}
    for name in BATCHES:
        batches[name] = batch(folder, name, threads, full)
        if full and name == "dev":
            print("Learning candidate", screen(batches[name]), flush=True)
        if replay:
            for k,r in batches[name]["runs"].items():
                if r["csv_sha256"] != frozen["batches"][name]["runs"][k]["csv_sha256"]:
                    raise ValueError(f"Replay mismatch for {name} {k}")
    return summarize(folder, threads, full, batches)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--full", action="store_true")
    mode.add_argument("--replay", action="store_true", help="verify all nine published CSVs")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--threads", type=int, default=1)
    args = parser.parse_args()
    if not 1 <= args.threads <= 64:
        parser.error("Choose 1..64 threads")
    tag = "recruit-replay" if args.replay else "recruit-main" if args.full else "recruit"
    folder = args.out or ROOT/"out"/tag
    evaluate(folder, args.threads, args.full or args.replay, args.replay)
    if args.replay:
        print("All nine CSVs match")
    else:
        write_report(folder)
        print(folder/"report.html")


def write_report(folder):
    data = json.loads((folder/"summary.json").read_text(encoding="utf-8"))
    for name,b in data["batches"].items():
        for k,r in b["runs"].items():
            path = folder/f"{name}_{k}.csv"
            if hashlib.sha256(path.read_bytes()).hexdigest() != r["csv_sha256"]:
                raise ValueError("Changed CSV")
            seed, n = (BATCHES if data["full"] else QUICK)[name]
            if (r["seed"], r["games"], r["plan"]["recruit_at"]) != (seed, n, int(k)):
                raise ValueError("Invalid arm or seed range")
            records = []
            with path.open(encoding="utf-8", newline="") as stream:
                for i,row in enumerate(csv.DictReader(stream)):
                    if int(row["seed"]) != seed+i:
                        raise ValueError("Unexpected map order")
                    records.append([int(row["winner"] == "0"), int(row["first_peace_muster"]),
                                    int(row["peace_towns"]), int(row["cities50"]),
                                    int(row["fallen50"]), int(row["combined_turn"]),
                                    int(row["combined_supply"])])
            if len(records) != n or sum(x[0] for x in records) != r["win"]:
                raise ValueError("Invalid results")
            r["records"] = records
    template = (ROOT/"tools/recruit_report.html").read_text(encoding="utf-8")
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    (folder/"report.html").write_text(template.replace("__DATA__", payload), encoding="utf-8")


if __name__ == "__main__":
    main()
