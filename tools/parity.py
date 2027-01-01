"""A 2x2 access experiment with eight cyclic spawn assignments per map."""
import argparse
from collections import Counter
from dataclasses import astuple
import hashlib
import json
import os
from pathlib import Path
import subprocess

import arena
import campaign
import roster
from lab import ROOT, PROFILE, check_profile

SEATS = range(8)
EXTRA = tuple(f"{k}{i}" for i in SEATS for k in ("spawn", "embark", "route", "known"))
GROUPS = "ABCD"
FULL = (4800000, 256)
QUICK = (4750000, 4)


def save_csv(folder, name, raw):
    data = raw.encode()
    (folder/name).write_bytes(data)
    return hashlib.sha256(data).hexdigest()


def regression(folder, threads):
    r = roster
    rows, _, raw = r.mobilize.simulate(
        2100000, 2000, "4", threads, r.mobilize.FIXED["4"], "writer-pool-5,4,5,5,6,2,2",
        r.culture.BASE+r.tourism.EXTRA+r.writers.COLUMNS+("writer_second",),
        plan=r.replicate.plans()["B"], declaration=r.declare.FIXED["B"])
    ref = json.loads((ROOT/"research/step-31.json").read_text(encoding="utf-8"))
    digest = save_csv(folder, "anchor_D.csv", raw)
    if digest != ref["batches"]["anchor"]["runs"]["D"]["csv_sha256"]:
        raise ValueError("Step 31 regression")
    return dict(games=len(rows), csv_sha256=digest, wins=sum(x["winner"] == 0 for x in rows))


def collect(folder, threads, full):
    check_profile(json.loads(PROFILE.read_text(encoding="utf-8")))
    folder.mkdir(exist_ok=True, parents=True)
    anchor = regression(folder, threads) if full else None
    seed, n = FULL if full else QUICK
    plan = list(astuple(arena.load_plans()["hybrid"]))
    lineup = (" ".join(map(str, plan))+"\n")*8
    binary = ROOT/"build"/("frontier.exe" if os.name == "nt" else "frontier")
    data, hashes, seconds = {}, {}, 0
    for mode, name in enumerate(GROUPS):
        rounds = []
        for rot in SEATS:
            args = (seed, n, threads, 0, rot, 100)
            run = subprocess.run([binary, f"parity-{mode}", *map(str, args)],
                                 input=lineup, capture_output=True, text=True, check=True)
            rows, elapsed, raw = campaign.parse_run(run, seed, n, 200, extra=EXTRA)
            seconds += elapsed
            hashes[f"{name}{rot}"] = save_csv(folder, f"{name}{rot}.csv", raw)
            rounds.append(rows)
        data[name] = rounds
        print(name, n*8, flush=True)
    return dict(anchor=anchor, first=seed, maps=n, games=n*32, hybrid=plan,
                csv_sha256=hashes, threads=threads, engine_seconds=seconds), data


def summarize(info, data):
    n = info["maps"]
    stats, records = {}, {}
    for mode, name in enumerate(GROUPS):
        counts = {k: [0]*8 for k in ("embark", "route", "known", "wins")}
        reasons = Counter()
        records[name] = []
        for j in range(n):
            starts = [data["A"][0][j][f"spawn{i}"] for i in SEATS]
            if len(set(starts)) != 8:
                raise ValueError("Duplicate spawn")
            outcomes = []
            for rot in SEATS:
                row = data[name][rot][j]
                if row["seed"] != info["first"]+j:
                    raise ValueError("Unpaired seed")
                reasons[row["reason"]] += 1
                winner = row["winner"]
                if winner >= 0:
                    counts["wins"][winner] += 1
                outcomes.append((winner+rot)%8 if winner >= 0 else -1)
                for i in SEATS:
                    if row[f"spawn{i}"] != starts[(i+rot)%8]:
                        raise ValueError("Spawn mismatch")
                    for k, bit in (("embark", 1), ("route", 2)):
                        t = row[f"{k}{i}"]
                        if not 0 <= t <= row["turn"] or (i and not mode & bit and t):
                            raise ValueError("Access violation")
                        counts[k][i] += int(t > 0)
                    counts["known"][i] += row[f"known{i}"]
            records[name].append(outcomes)
        for k, bit in (("embark", 1), ("route", 2)):
            if mode & bit and not all(counts[k]):
                raise ValueError("Unexercised seat")
        stats[name] = dict(**counts, reasons=dict(reasons),
                           consistent=sum(len(set(x)) == 1 for x in records[name]),
                           same_winner=sum(len(set(x)) == 1 and x[0] >= 0 for x in records[name]))
    pairs = {}
    for a, b in ("AB", "CD", "AC", "BD", "AD"):
        pairs[a+b] = sum(x != y for u, v in zip(records[a], records[b]) for x, y in zip(u, v))
    return dict(**info, groups=stats, changed=pairs), records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--full", action="store_true")
    mode.add_argument("--replay", action="store_true")
    parser.add_argument("--threads", type=int, default=1, choices=range(1, 65))
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    folder = args.out or ROOT/"out"/("parity-replay" if args.replay else "parity-main" if args.full else "parity")
    report, records = summarize(*collect(folder, args.threads, args.full or args.replay))
    (folder/"summary.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")
    if args.replay:
        ref = json.loads((ROOT/"research/step-32.json").read_text(encoding="utf-8"))
        for key in ("threads", "engine_seconds"):
            ref[key] = report[key]
        if ref != report:
            raise ValueError("Replay mismatch")
        print("All CSVs match")
    else:
        template = (ROOT/"tools/parity_report.html").read_text(encoding="utf-8")
        payload = json.dumps(dict(**report, records=records), separators=(",", ":"))
        (folder/"report.html").write_text(template.replace("__DATA__", payload), encoding="utf-8")


if __name__ == "__main__":
    main()
