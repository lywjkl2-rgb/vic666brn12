"""Estimate the paired effect of rival supply and joint civilian actions."""
import argparse
from collections import Counter
import csv
import hashlib
import json
import math
from pathlib import Path
import statistics

import arena
import joint
import timing
from lab import PROFILE, ROOT, check_profile

BATCHES = {"anchor": (2100000, 2000), "fresh": (2300000, 12000)}
ARMS = {"A": (0, "off"), "B": (0, "all"), "C": (30, "off"), "D": (30, "all")}
PAIRS = ("BA", "DC", "CA", "DB")


def collect(folder, threads, full):
    check_profile(json.loads(PROFILE.read_text(encoding="utf-8")))
    folder.mkdir(exist_ok=True, parents=True)
    previous = json.loads((ROOT/"research/step-13.json").read_text(encoding="utf-8"))
    anchor = previous["batches"]["anchor"]
    if previous["opening"] != vars(arena.load_plans()["53"]) or (
            anchor["seed"], anchor["games_per_arm"]) != BATCHES["anchor"]:
        raise ValueError("Step 13 anchor or policy changed")
    for i, (name, (seed, n)) in enumerate(BATCHES.items()):
        if not full:
            seed, n = 2250000+100*i, 25
        refs = {}
        if full and name == "anchor":
            refs = {k: anchor["runs"]["old"][ARMS[k][1]] for k in "CD"}
        run_batch(folder, threads, name, seed, n, ARMS, "CDAB", refs)


def run_batch(folder, threads, name, seed, n, arms, order, refs):
    runs = {}
    for key in order:
        bonus, scope = arms[key]
        tag = f"{name}_{key}"
        rows, r = joint.run(folder, tag, seed, n, threads, "old", scope, bonus=bonus)
        if key in refs and refs[key]["csv_sha256"] != r["csv_sha256"]:
            raise ValueError(f"Reference CSV changed for {name} {key}")
        (folder/f"{tag}_old_{scope}.csv").replace(folder/f"{tag}.csv")
        r["bonus"] = bonus
        runs[key] = r
        print(name, key, n, r["win"], r["joint"][0], sum(r["joint"][1:]), flush=True)
        del rows
    timing.save(folder/f"{name}.json", dict(seed=seed, games_per_arm=n, runs=runs))


def read_wins(folder, name, batch, arms=ARMS):
    """Verify the exact same ordered maps in each arm before pairing."""
    results = {}
    n = batch["games_per_arm"]
    seed = batch["seed"]
    for key, (bonus, scope) in arms.items():
        r = batch["runs"][key]
        if (r["bonus"], r["scope"], r["seed"], r["games"], r["strategy"]) != (
                bonus, scope, seed, n, "old"):
            raise ValueError("Unexpected treatment or batch")
        path = folder/f"{name}_{key}.csv"
        if hashlib.sha256(path.read_bytes()).hexdigest() != r["csv_sha256"]:
            raise ValueError("Experiment file changed")
        with path.open(encoding="utf-8", newline="") as f:
            rows = [dict(seed=int(row["seed"]), winner=int(row["winner"])) for row in csv.DictReader(f)]
        if len(rows) != n or any(row["seed"] != seed+i for i,row in enumerate(rows)):
            raise ValueError("Unpaired maps")
        if sum(row["winner"] == 0 for row in rows) != r["win"]:
            raise ValueError("Inconsistent win total")
        results[key] = rows
    return results


def interaction(outcomes):
    # Keep all four outcomes on a map together. The contrasts are correlated.
    counts = Counter()
    for rows in zip(*(outcomes[k] for k in "ABCD"), strict=True):
        if len({r["seed"] for r in rows}) != 1:
            raise ValueError("Unpaired maps")
        a, b, c, d = (int(r["winner"] == 0) for r in rows)
        counts[(d-c)-(b-a)] += 1
    n = counts.total()
    if n < 2:
        raise ValueError("Need paired maps")
    mean = statistics.mean(counts.elements())
    se = 100*statistics.stdev(counts.elements())/math.sqrt(n)
    effect = 100*mean
    lo, hi = effect-1.96*se, effect+1.96*se
    return dict(differences={str(k): counts[k] for k in range(-2,3)}, maps=n,
                effect_pp=effect, standard_error_pp=se, ci95_pp=[lo, hi],
                excludes_zero=lo > 0 or hi < 0)


def per_civ(r):
    n = r["games"]
    def means(k):
        actual = r[k]
        return dict(own=actual[0]/n, rivals=sum(actual[1:])/(7*n))
    return {k: means(k) for k in ("eligible", "joint")}


def summarize(folder, threads, full, *, arms=ARMS, version="Frontier Lab 0.14", audit=None):
    batches = {}
    for name in BATCHES:
        b = json.loads((folder/f"{name}.json").read_text(encoding="utf-8"))
        outcomes = read_wins(folder, name, b, arms)
        b["interaction"] = interaction(outcomes)
        b["pairs"] = {k: timing.contrast(outcomes[k[0]], outcomes[k[1]]) for k in PAIRS}
        for r in b["runs"].values():
            r["per_civ"] = per_civ(r)
        if audit:
            audit(folder, name, b, outcomes, full)
        batches[name] = b
    runs = [r for b in batches.values() for r in b["runs"].values()]
    report = dict(version=version, full=full, threads=threads, primary="fresh",
                  opening=vars(arena.load_plans()["53"]), priority=[16,60], civilian_window=[16,120],
                  limit=200, societies=True, truces=True, rotation=0, culture_pct=100,
                  games=sum(r["games"] for r in runs), maps=sum(b["games_per_arm"] for b in batches.values()),
                  engine_seconds=sum(r["engine_seconds"] for r in runs),
                  pair_cutoff=.05/len(PAIRS), batches=batches)
    timing.save(folder/"summary.json", report)
    return report


def verify(report, frozen):
    for name in BATCHES:
        for key in ARMS:
            actual = report["batches"][name]["runs"][key]["csv_sha256"]
            if actual != frozen["batches"][name]["runs"][key]["csv_sha256"]:
                raise ValueError(f"Replay mismatch for {name} {key}")


def write_report(folder, arms=ARMS, template_name="supply_report.html"):
    template = (ROOT/"tools"/template_name).read_text(encoding="utf-8")
    report = json.loads((folder/"summary.json").read_text(encoding="utf-8"))
    for name, batch in report["batches"].items():
        outcomes = read_wins(folder, name, batch, arms)
        batch["flags"] = {key: "".join("1" if r["winner"] == 0 else "0" for r in rows)
                          for key, rows in outcomes.items()}
    payload = json.dumps(report, ensure_ascii=False).replace("<", r"\u003c")
    (folder/"report.html").write_text(template.replace("__DATA__", payload), encoding="utf-8")


def run_cli(description, name, step, collect, summarize, write_report):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--threads", type=int, default=1)
    parser.add_argument("--out", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--full", action="store_true")
    mode.add_argument("--replay", action="store_true", help="rerun and verify the eight published CSVs")
    args = parser.parse_args()
    if not 1 <= args.threads <= 64:
        parser.error("Choose 1..64 threads")
    tag = name + ("-replay" if args.replay else "-main" if args.full else "")
    folder = args.out or ROOT/"out"/tag
    full = args.full or args.replay
    collect(folder, args.threads, full)
    report = summarize(folder, args.threads, full)
    if args.replay:
        verify(report, json.loads((ROOT/f"research/step-{step}.json").read_text(encoding="utf-8")))
        print("All eight CSVs match")
    else:
        write_report(folder)
        print(folder/"report.html")


def main():
    run_cli(__doc__, "supply", 14, collect, summarize, write_report)


if __name__ == "__main__":
    main()
