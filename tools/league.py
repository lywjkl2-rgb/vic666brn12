"""Step 33. Fixed eight-policy league with a matched homogeneous control."""
import argparse
from collections import Counter
from dataclasses import astuple
import json
import math
import os
from pathlib import Path
import statistics
import subprocess

import arena
import campaign
import parity
from lab import ROOT, PROFILE, check_profile

IDS = "ABCDEFGH"
ORDERS = (IDS, "ACEGBDFH")
FULL, QUICK = (4900000, 512), (4850000, 4)


def field():
    p = arena.load_plans()
    return dict(A=p["science"], B=p["culture"], C=arena.Plan(),
                D=arena.Plan(5, 4, 57, 2, 2, 100, 1), E=p["watch"],
                F=p["hybrid"], G=p["53"], H=arena.Plan(3, 2, 19, 2, 2, 50, 0))


def schedule():
    games = {f"C{k}": ("F"*8, k) for k in range(8)}
    for block, order in enumerate(ORDERS):
        for k in range(8):
            games[f"L{block}{k}"] = (order[-k:]+order[:-k], (2*k+block)%8)
    return games


def run_lineup(plans, seats, rot, seed, n, threads):
    binary = ROOT/"build"/("frontier.exe" if os.name == "nt" else "frontier")
    lineup = "".join(" ".join(map(str, plans[x]))+"\n" for x in seats)
    args = (seed, n, threads, 0, rot, 100)
    run = subprocess.run([binary, "parity-3", *map(str, args)], input=lineup,
                         text=True, capture_output=True, check=True)
    return campaign.parse_run(run, seed, n, 200, extra=parity.EXTRA)


def collect(folder, threads, full):
    check_profile(json.loads(PROFILE.read_text(encoding="utf-8")))
    folder.mkdir(parents=True, exist_ok=True)
    plans = {key: list(astuple(plan)) for key, plan in field().items()}
    hashes = {}

    def play(name, seats, rot, seed, n):
        rows, elapsed, raw = run_lineup(plans, seats, rot, seed, n, threads)
        hashes[name] = parity.save_csv(folder, name+".csv", raw)
        return rows, elapsed

    if full:
        ref = json.loads((ROOT/"research/step-32.json").read_text(encoding="utf-8"))
        hashes["anchor_D"] = parity.regression(folder, threads)["csv_sha256"]
        for rot in range(8):
            name = f"D{rot}"
            play(name, "F"*8, rot, *parity.FULL)
            if hashes[name] != ref["csv_sha256"][name]:
                raise ValueError("Step 32 regression")
        print("Regression passed", flush=True)
    seed, n = FULL if full else QUICK
    data, seconds = {}, 0
    for name, (seats, rot) in schedule().items():
        data[name], elapsed = play(name, seats, rot, seed, n)
        seconds += elapsed
    return dict(first=seed, maps=n, plans=plans, threads=threads, engine_seconds=seconds,
                games=n*24, csv_sha256=hashes, schedule=schedule()), data


def interval(values):
    mean = statistics.mean(values)
    error = 1.96*statistics.stdev(values)/math.sqrt(len(values))
    return [round(100*x, 4) for x in (mean-error, mean+error)]


def summarize(info, data):
    n = info["maps"]
    schedule_map = info["schedule"]
    if set(data) != set(schedule()) or any(len(rows) != n for rows in data.values()):
        raise ValueError("Missing runs")
    endings = {"control": Counter(), "league": Counter()}
    records = []
    changed = 0
    for j in range(n):
        base = [data["C0"][j][f"spawn{i}"] for i in range(8)]
        if len(set(base)) != 8:
            raise ValueError("Duplicate starts")
        control, league = [], []
        for name, (seats, rot) in schedule_map.items():
            row = data[name][j]
            if row["seed"] != info["first"]+j or any(
                    row[f"spawn{i}"] != base[(i+rot)%8] for i in range(8)):
                raise ValueError("Map mismatch")
            w = row["winner"]
            if name.startswith("C"):
                control.append(w)
                endings["control"][row["reason"]] += 1
            else:
                changed += w != data[f"C{rot}"][j]["winner"]
                league.append(seats[w] if w >= 0 else "-")
                endings["league"][row["reason"]] += 1
        records.append([control, "".join(league)])
    stats = {}
    for key in IDS:
        seats, starts = [], []
        for name, (order, rot) in schedule_map.items():
            if name.startswith("L"):
                seat = order.index(key)
                seats.append(seat)
                starts.append((seat+rot)%8)
        if any(sorted(x[k:k+8]) != list(range(8)) for x in (seats, starts) for k in (0, 8)):
            raise ValueError("Unbalanced assignment")
        rates = [s.count(key)/16 for _, s in records]
        blocks = [sum(s[k:k+8].count(key) for _, s in records) for k in (0, 8)]
        stats[key] = dict(wins=sum(blocks), blocks=blocks, pct=round(100*statistics.mean(rates), 4),
                          ci95=interval(rates), seats=seats, starts=starts)
    if sum(s["wins"] for s in stats.values()) != sum(endings["league"][x] for x in ("science","region","culture")):
        raise ValueError("Winner mismatch")
    return dict(**info, results=stats, endings=endings, changed=changed), records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--full", action="store_true")
    mode.add_argument("--replay", action="store_true")
    parser.add_argument("--threads", type=int, default=1, choices=range(1, 65))
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    folder = args.out or ROOT/"out"/("league-replay" if args.replay else "league-main" if args.full else "league")
    report, records = summarize(*collect(folder, args.threads, args.full or args.replay))
    raw = json.dumps(report, indent=2)+"\n"
    (folder/"summary.json").write_text(raw, encoding="utf-8")
    if args.replay:
        ref = json.loads((ROOT/"research/step-33.json").read_text(encoding="utf-8"))
        for key in ("threads", "engine_seconds"):
            ref[key] = report[key]
        if ref != json.loads(raw):
            raise ValueError("Replay mismatch")
        print("All CSVs match")
    else:
        template = (ROOT/"tools/league_report.html").read_text(encoding="utf-8")
        payload = json.dumps(dict(**report, records=records), separators=(",", ":"))
        (folder/"report.html").write_text(template.replace("__DATA__", payload), encoding="utf-8")


if __name__ == "__main__":
    main()
