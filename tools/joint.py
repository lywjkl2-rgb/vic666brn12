"""Paired factorial experiment for simultaneous dispatch and construction."""
import argparse
from dataclasses import astuple
import json
import os
from pathlib import Path
import statistics
import subprocess

import arena
import campaign
import expansion
import timing
from lab import PROFILE, ROOT, check_profile

STRATEGIES = {"old": (60, 0), "long": (80, 0), "builder": (80, 1)}
SCOPES = ("off", "self", "others", "all")
BATCHES = {"anchor": (2100000, 2000), "fresh": (2200000, 6000)}
CONTRASTS = (("self", "off"), ("others", "off"), ("all", "self"),
             ("all", "others"), ("all", "off"))
EXTRA = expansion.AUDIT + tuple(k for i in range(8) for k in (f"eligible{i}", f"joint{i}"))


def check(rows, scope):
    mask = SCOPES.index(scope)
    for r in rows:
        if r["turn"] < 50:
            raise ValueError("Incomplete turn 50 measurements")
        for i in range(8):
            eligible = r[f"eligible{i}"]
            actual = r[f"joint{i}"]
            enabled = mask & (1 if i == 0 else 2)
            if not 0 <= eligible <= min(120, r["turn"])-15 or actual != (eligible if enabled else 0):
                raise ValueError("Joint execution or scope mismatch")


def run(folder, batch, seed, n, threads, strategy, scope, *, bonus=30):
    end, facilities = STRATEGIES[strategy]
    plan = arena.load_plans()["53"]
    binary = ROOT/"build"/("frontier.exe" if os.name == "nt" else "frontier")
    args = (seed, n, threads, bonus, 0, 100, end, facilities, SCOPES.index(scope))
    result = subprocess.run([binary, "joint", *map(str, args)],
                            input=" ".join(map(str, astuple(plan)))+"\n",
                            text=True, capture_output=True)
    if result.returncode:
        raise ValueError(result.stderr.strip())
    rows, seconds, raw = campaign.parse_run(result, seed, n, 200, extra=EXTRA)
    check(rows, scope)
    stats = campaign.aggregate(rows, seconds, raw)
    stats.update(seed=seed, strategy=strategy, scope=scope, end=end, facilities=facilities,
                 progress={k: statistics.mean(r[k] for r in rows) for k in expansion.AUDIT},
                 eligible=[sum(r[f"eligible{i}"] for r in rows) for i in range(8)],
                 joint=[sum(r[f"joint{i}"] for r in rows) for i in range(8)],
                 maps_joint=sum(r["joint0"] > 0 for r in rows))
    (folder/f"{batch}_{strategy}_{scope}.csv").write_bytes(raw.encode())
    return rows, stats


def compare(outcomes):
    return {a+"_"+b: timing.contrast(outcomes[a], outcomes[b]) for a,b in CONTRASTS}


def evaluate(folder, threads, full, replay=False):
    check_profile(json.loads(PROFILE.read_text(encoding="utf-8")))
    folder.mkdir(exist_ok=True, parents=True)
    batches = {}
    for i,(name,(seed,n)) in enumerate(BATCHES.items()):
        if not full:
            seed, n = 2150000+i*100, 20
        runs, pairs = {}, {}
        for strategy in STRATEGIES:
            runs[strategy], outcomes = {}, {}
            for scope in SCOPES:
                rows, stats = run(folder, name, seed, n, threads, strategy, scope)
                runs[strategy][scope] = stats
                outcomes[scope] = [dict(seed=r["seed"], winner=r["winner"]) for r in rows]
                print(name, strategy, scope, stats["win"], stats["joint"][0],
                      sum(stats["joint"][1:]), flush=True)
            pairs[strategy] = compare(outcomes)
            if replay:
                break
        batches[name] = dict(seed=seed, games_per_arm=n, runs=runs, pairs=pairs)
        timing.save(folder/(name+".json"), batches[name])
    stats = [v for b in batches.values() for s in b["runs"].values() for v in s.values()]
    report = dict(version="Frontier Lab 0.13", full=full, replay=replay, threads=threads,
                  limit=200, bonus=30, rotation=0, societies=True, truces=True, culture_pct=100,
                  opening=vars(arena.load_plans()["53"]), start=16, last=120,
                  primary="fresh", primary_strategy="old", cutoff=.05/len(CONTRASTS),
                  batches=batches, games=sum(r["games"] for r in stats),
                  engine_seconds=sum(r["engine_seconds"] for r in stats))
    timing.save(folder/"summary.json", report)
    return report


def win_flags(folder, batch, strategy, scope, seed, run_stats):
    """A single digit per seed for the offline report, never passed to a policy."""
    import csv
    import hashlib
    path = folder/f"{batch}_{strategy}_{scope}.csv"
    if hashlib.sha256(path.read_bytes()).hexdigest() != run_stats["csv_sha256"]:
        raise ValueError("Experiment file changed")
    with path.open(encoding="utf-8", newline="") as f:
        flags = []
        for i,r in enumerate(csv.DictReader(f)):
            if int(r["seed"]) != seed+i:
                raise ValueError("Unpaired seeds")
            flags.append("1" if r["winner"] == "0" else "0")
    if len(flags) != run_stats["games"] or flags.count("1") != run_stats["win"]:
        raise ValueError("Inconsistent win total")
    return "".join(flags)


def write_report(folder):
    template = (ROOT/"tools/joint_report.html").read_text(encoding="utf-8")
    report = json.loads((folder/"summary.json").read_text(encoding="utf-8"))
    report["history"] = json.loads((ROOT/"research/step-13-seeds.json").read_text(encoding="utf-8"))
    for name,batch in report["batches"].items():
        for strategy, runs in batch["runs"].items():
            for scope,r in runs.items():
                r["flags"] = win_flags(folder, name, strategy, scope, batch["seed"], r)
    payload = json.dumps(report, ensure_ascii=False).replace("<", r"\u003c")
    (folder/"report.html").write_text(template.replace("__DATA__", payload), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--threads", type=int, default=1)
    parser.add_argument("--out", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--full", action="store_true")
    mode.add_argument("--replay", action="store_true", help="repeat both batches for the reference strategy")
    args = parser.parse_args()
    if not 1 <= args.threads <= 64:
        parser.error("Choose 1..64 threads")
    tag = "joint-replay" if args.replay else "joint-main" if args.full else "joint"
    folder = args.out or ROOT/"out"/tag
    report = evaluate(folder, args.threads, args.full or args.replay, args.replay)
    if args.replay:
        frozen = json.loads((ROOT/"research/step-13.json").read_text(encoding="utf-8"))
        for name, batch in report["batches"].items():
            for scope, stats in batch["runs"]["old"].items():
                if stats["csv_sha256"] != frozen["batches"][name]["runs"]["old"][scope]["csv_sha256"]:
                    raise ValueError(f"Replay mismatch for {name} {scope}")
        print("All eight reference CSVs match")
    else:
        write_report(folder)
        print(folder/"report.html")


if __name__ == "__main__":
    main()
