"""Passive diagnostics at the end of the original eight-policy league."""
import argparse
from collections import Counter
import csv
import hashlib
import json
import os
from pathlib import Path
from statistics import mean
import subprocess

import campaign
import evolve
import parity
from lab import ROOT, PROFILE, check_profile

OLD = (5400000, 512)
NEW = (5500000, 256)
QUICK = (5450000, 4)
BASE = campaign.COLUMNS+campaign.EXTRA+parity.EXTRA
FIELDS = ("alive","domestic","foreign","target","onset","arrival","writing","artifacts","coast","met")
EXTRA = tuple(col for i in range(8) for col in
              [*(f"{key}{i}" for key in FIELDS),
               *(f"{key}{i}_{j}" for j in range(8) for key in ("sent","bonus"))])


def collect(folder, threads, full):
    check_profile(json.loads(PROFILE.read_text(encoding="utf-8")))
    folder.mkdir(parents=True, exist_ok=True)
    ref = json.loads((ROOT/"research/step-35.json").read_text(encoding="utf-8"))
    binary = ROOT/"build"/("frontier.exe" if os.name == "nt" else "frontier")
    hashes, elapsed = {}, {}
    if full:
        hashes["anchor_D"] = parity.regression(folder, threads)["csv_sha256"]
    for group, (first, n) in ([("old", OLD), ("new", NEW)] if full else [("new", QUICK)]):
        elapsed[group] = 0
        for key, (order, rot) in evolve.schedule().items():
            lineup = "".join(" ".join(map(str, ref["archive"][p]))+"\n" for p in order)
            run = subprocess.run([binary, "gap", *map(str, (first, n, threads, 0, rot, 100))],
                                 input=lineup, text=True, capture_output=True, check=True)
            rows, seconds, raw = campaign.parse_run(run, first, n, 200, extra=parity.EXTRA+EXTRA)
            if group == "old":
                common = "".join(line.rsplit(",", len(EXTRA))[0]+"\n" for line in raw.splitlines())
                if hashlib.sha256(common.encode()).hexdigest() != ref["csv_sha256"]["test_D_"+key]:
                    raise ValueError("Changed Step 35 result")
            hashes[group+key] = parity.save_csv(folder, group+key+".csv", raw)
            elapsed[group] += seconds
        print(group, elapsed[group], flush=True)
    evolve.save(folder/"runs.json", dict(csv_sha256=hashes, engine_seconds=elapsed, threads=threads))


def diagnose(row, order, player):
    i = order.index(player)
    if not row[f"alive{i}"]:
        return None
    a = {k: row[f"{k}{i}"] for k in FIELDS}
    produced = a["writing"]+a["artifacts"]+a["coast"]
    visitors = full = target = adjusted = missed = bonus = residual = contacts = 0
    links = {}
    for j, opponent in enumerate(order):
        if j == i or not row[f"alive{j}"]:
            continue
        sent, extra = row[f"sent{i}_{j}"], row[f"bonus{i}_{j}"]
        met = bool(a["met"] & (1 << j))
        if not 0 <= extra <= sent <= produced+extra or (sent and not met):
            raise ValueError("Unbalanced tourism")
        actual, possible = sent//800, (produced+extra)//800
        domestic = row[f"domestic{j}"]
        visitors += actual
        full += possible
        target = max(target, domestic+1)
        adjusted = max(adjusted, max(0, domestic-(possible-actual))+1)
        missed += produced+extra-sent
        bonus += extra
        residual += sent%800
        contacts += met
        links[opponent] = sent
    if (visitors, target) != (a["foreign"], a["target"]):
        raise ValueError("Visitor or threshold mismatch")
    return dict(visitors=visitors, target=target, gap=target-visitors, full=full,
                adjusted=adjusted, short=int(full < adjusted), sent=sum(links.values()),
                produced=produced, missed=missed, bonus=bonus, residual=residual,
                contacts=contacts, links=links, **{k:a[k] for k in ("writing","artifacts","coast","onset","arrival")})


def average(values):
    return round(mean(values), 4) if values else None


def summarize(folder, full):
    info = json.loads((folder/"runs.json").read_text())
    first, n = NEW if full else QUICK
    outcomes, wins, turns = Counter(), Counter(), []
    samples = {p: [] for p in "BG"}
    starts = {}
    for key, (order, rot) in evolve.schedule().items():
        path = folder/("new"+key+".csv")
        if hashlib.sha256(path.read_bytes()).hexdigest() != info["csv_sha256"]["new"+key]:
            raise ValueError("CSV mismatch")
        with path.open() as f:
            for seed, raw in zip(range(first, first+n), csv.DictReader(f), strict=True):
                r = {k:int(v) for k,v in raw.items() if k != "reason"}
                spawn = tuple(r[f"spawn{(j-rot)%8}"] for j in range(8))
                if r["seed"] != seed or starts.setdefault(seed, spawn) != spawn:
                    raise ValueError("Unpaired map")
                outcomes[raw["reason"]] += 1
                if r["winner"] >= 0:
                    wins[order[r["winner"]]] += 1
                if raw["reason"] != "science":
                    continue
                turns.append(r["turn"])
                for p in samples:
                    item = diagnose(r, order, p)
                    if item is not None:
                        samples[p].append(item)
    groups = {}
    for p, items in samples.items():
        if not items:
            raise ValueError("No surviving science-ending samples")
        means = {k: average([a[k] for a in items if a[k] or k not in ("onset","arrival")])
                 for k in items[0] if k != "links"}
        links = {}
        for q in "ABCDEFGH":
            if q == p:
                continue
            amounts = [a["links"][q] for a in items if q in a["links"]]
            links[q] = dict(n=len(amounts), sent=average(amounts),
                            visitors=average([v//800 for v in amounts]))
        groups[p] = dict(n=len(items), eliminated=len(turns)-len(items), means=means, links=links,
                         short=sum(a["short"] for a in items), no_visitor=sum(not a["arrival"] for a in items),
                         min_gap=min(a["gap"] for a in items),
                         min_adjusted_gap=min(a["adjusted"]-a["full"] for a in items))
    report = dict(**info, first=first, maps=n, games=n*16, outcomes=dict(outcomes),
                  wins=dict(wins), science_turn=average(turns), groups=groups)
    evolve.save(folder/"summary.json", report)
    return report


def finish(folder, full, replay=False):
    report = summarize(folder, full)
    if replay:
        ref = json.loads((ROOT/"research/step-36.json").read_text(encoding="utf-8"))
        for k in ("threads","engine_seconds"):
            ref[k] = report[k]
        if ref != report:
            raise ValueError("Replay mismatch")
        print("All CSVs and diagnostic results match")
    else:
        template = (ROOT/"tools/gap_report.html").read_text(encoding="utf-8")
        (folder/"report.html").write_text(template.replace("__DATA__",json.dumps(report)), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--full", action="store_true")
    group.add_argument("--replay", action="store_true")
    parser.add_argument("--threads",type=int, default=1, choices=range(1,65))
    args = parser.parse_args()
    full = args.full or args.replay
    folder = ROOT/"out"/("gap-replay" if args.replay else "gap-main" if full else "gap")
    collect(folder, args.threads, full)
    finish(folder, full, args.replay)


if __name__ == "__main__":
    main()
