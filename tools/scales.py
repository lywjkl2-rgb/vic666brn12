"""Factorial sensitivity to two unverified online visitor conversions."""
import argparse
import csv
import hashlib
from collections import Counter
import json
import os
from pathlib import Path
from statistics import mean
import subprocess

import campaign
import evolve
import gap
import parity
from lab import ROOT, PROFILE, check_profile

NEW = (5600000, 256)
QUICK = (5550000, 4)
CASES = {"A": (50, 800), "B": (100, 800), "C": (50, 1600), "D": (100, 1600)}


def read(number):
    return json.loads((ROOT/f"research/step-{number}.json").read_text(encoding="utf-8"))


def collect(folder, threads, full):
    check_profile(json.loads(PROFILE.read_text(encoding="utf-8")))
    folder.mkdir(parents=True, exist_ok=True)
    archive = read(35)["archive"]
    ref = read(36)["csv_sha256"]
    binary = ROOT/"build"/("frontier.exe" if os.name == "nt" else "frontier")
    hashes, seconds = {}, {}
    if full:
        hashes["anchor_D"] = parity.regression(folder, threads)["csv_sha256"]
    batches = {"old": gap.NEW} if full else {}
    batches.update({k: NEW if full else QUICK for k in CASES})
    for case, (first, n) in batches.items():
        mode = "scale-"+str(list(CASES).index(case) if case != "old" else 0)
        seconds[case] = 0
        for key, (order, rot) in evolve.schedule().items():
            lineup = "".join(" ".join(map(str, archive[k]))+"\n" for k in order)
            proc = subprocess.run([binary, mode, *map(str, (first,n,threads,0,rot,100))],
                                  input=lineup, text=True, capture_output=True, check=True)
            _, elapsed, raw = campaign.parse_run(proc, first, n, 200, extra=parity.EXTRA+gap.EXTRA)
            digest = parity.save_csv(folder, case+key+".csv", raw)
            if case == "old" and digest != ref["new"+key]:
                raise ValueError("Step 36 regression")
            hashes[case+key] = digest
            seconds[case] += elapsed
        print(case, seconds[case], flush=True)
    evolve.save(folder/"runs.json",dict(csv_sha256=hashes, engine_seconds=seconds, threads=threads))


def metrics(row, order, player, divisor):
    i = order.index(player)
    if not row[f"alive{i}"]:
        return None
    others = [j for j in range(8) if j != i and row[f"alive{j}"]]
    count = sum(row[f"sent{i}_{j}"]//divisor for j in others)
    target = max((row[f"domestic{j}"]+1 for j in others), default=0)
    if count != row[f"foreign{i}"] or target != row[f"target{i}"]:
        raise ValueError("Visitor count or target mismatch")
    return count, target, target-count


def summarize(folder, full):
    info = json.loads((folder/"runs.json").read_text(encoding="utf-8"))
    first, n = NEW if full else QUICK
    endings = {k:Counter() for k in CASES}
    wins = {k:Counter() for k in CASES}
    data = {p:[[] for _ in range(n)] for p in "BG"}
    changed = Counter()
    events = []
    for key, (order, _) in evolve.schedule().items():
        rows = {}
        for k in CASES:
            name = k+key
            raw = (folder/(name+".csv")).read_bytes()
            if hashlib.sha256(raw).hexdigest() != info["csv_sha256"][name]:
                raise ValueError("Damaged batch")
            rows[k] = list(csv.DictReader(raw.decode().splitlines()))
        for j, *entries in zip(range(n), *rows.values(), strict=True):
            group = dict(zip(CASES, entries, strict=True))
            if any(int(r["seed"]) != first+j or any(r[f"spawn{i}"] != group["A"][f"spawn{i}"]
                   for i in range(8)) for r in group.values()):
                raise ValueError("Unpaired map")
            for k, r in group.items():
                endings[k][r["reason"]] += 1
                if r["reason"] == "culture":
                    seat = r["winner"]
                    events.append(dict(case=k, seed=first+j, rotation=key, winner=order[int(seat)],
                                       turn=int(r["turn"]), visitors=int(r["foreign"+seat]),
                                       target=int(r["target"+seat]), base=group["A"]["reason"],
                                       base_turn=int(group["A"]["turn"])))
                if int(r["winner"]) >= 0:
                    wins[k][order[int(r["winner"])]] += 1
            for pair in ("AB","CD","AC","BD","AD"):
                a,b = (group[k] for k in pair)
                changed[pair] += any(a[field] != b[field] for field in ("turn","reason","winner"))
            if not all(r["reason"] == "science" for r in group.values()):
                continue
            numeric = {k:{f:int(r[f]) for f in gap.EXTRA} for k,r in group.items()}
            for p in data:
                values = {k:metrics(r,order,p,CASES[k][1]) for k,r in numeric.items()}
                if all(values.values()):
                    data[p][j].append(values)
    groups = {}
    for p, maps in data.items():
        valid = [m for m in maps if m]
        if not valid:
            raise ValueError("No common samples")
        averages = {}
        for k in CASES:
            averages[k] = {metric:round(mean(mean(v[k][i] for v in m) for m in valid),5)
                           for i,metric in enumerate(("visitors","target","gap"))}
        groups[p] = dict(maps=len(valid), games=sum(map(len,valid)), averages=averages,
                         differences={pair:round(averages[pair[1]]["gap"]-averages[pair[0]]["gap"],5)
                                      for pair in changed})
    report = dict(**info, first=first, maps=n, games=n*64, cases=CASES,
                  endings=endings, wins=wins, changed=changed, groups=groups, events=events)
    evolve.save(folder/"summary.json", report)
    return report


def finish(folder, full, replay=False):
    report = summarize(folder, full)
    if replay:
        ref = read(37)
        for k in ("threads","engine_seconds"):
            ref[k] = report[k]
        if ref != json.loads(json.dumps(report)):
            raise ValueError("Replay mismatch")
        print("All CSVs and estimates match")
    else:
        rules = json.loads((ROOT/"research/step-37-rules.json").read_text(encoding="utf-8"))
        template = (ROOT/"tools/scales_report.html").read_text(encoding="utf-8")
        (folder/"report.html").write_text(template.replace("__DATA__", json.dumps(dict(**report,rules=rules))), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--full", action="store_true")
    group.add_argument("--replay", action="store_true")
    parser.add_argument("--threads",type=int, default=1, choices=range(1,65))
    args = parser.parse_args()
    full = args.full or args.replay
    folder = ROOT/"out"/("scales-replay" if args.replay else "scales-main" if full else "scales")
    collect(folder, args.threads, full)
    finish(folder, full, args.replay)
