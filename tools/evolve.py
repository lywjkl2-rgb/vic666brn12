"""One controlled generation with screening, a frozen challenger and a paired holdout."""
import argparse
from collections import Counter
from dataclasses import asdict, astuple, replace
import json
import math
from pathlib import Path
import statistics

import league
import parity
from lab import ROOT, PROFILE, check_profile

FULL = ((5000000, 128), (5100000, 512))
QUICK = ((4950000, 2), (4950100, 2))
CHANGES = (("declare_at", 4), ("declare_at", 6), ("recruit_at", 3), ("recruit_at", 5),
           ("reserve", 19), ("reserve", 95), ("army_limit", 1), ("army_limit", 3),
           ("defense_range", 138), ("opening", 0))


def mutations(parent):
    return {f"M{i:02}": replace(parent, **{key: value})
            for i, (key, value) in enumerate(CHANGES, 1)}


def schedule():
    matches = {k: v for k, v in league.schedule().items() if k.startswith("L")}
    for block in range(2):
        seats, starts = [], []
        for i in range(8):
            order, rot = matches[f"L{block}{i}"]
            if sorted(order) != list(league.IDS):
                raise ValueError("Invalid opponents")
            seat = order.index("D")
            seats.append(seat)
            starts.append((seat+rot)%8)
        if sorted(seats) != list(range(8)) or sorted(starts) != list(range(8)):
            raise ValueError("Unbalanced rotations")
    return matches


def save(path, obj):
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False)+"\n", encoding="utf-8")


def play(folder, threads, plans, batch, prefix, hashes, starts):
    seed, n = batch
    masks = [0]*n
    endings = Counter()
    seconds = 0
    for t, (key, (order, rot)) in enumerate(schedule().items()):
        rows, elapsed, raw = league.run_lineup(plans, order, rot, seed, n, threads)
        name = prefix+key
        hashes[name] = parity.save_csv(folder, name+".csv", raw)
        seconds += elapsed
        seat = order.index("D")
        for j, row in enumerate(rows):
            original = tuple(row[f"spawn{(i-rot)%8}"] for i in range(8))
            if len(set(original)) != 8 or original != starts.setdefault(seed+j, original):
                raise ValueError("Unpaired starting locations")
            if row["winner"] == seat:
                masks[j] |= 1 << t
            endings[row["reason"]] += 1
    blocks = [sum(((m >> shift) & 255).bit_count() for m in masks) for shift in (0, 8)]
    return dict(wins=sum(blocks), blocks=blocks, endings=dict(endings)), masks, seconds


def select(screen):
    return min((key for key in screen if key != "D"), key=lambda k: (-screen[k]["wins"], k))


def paired(parent, child):
    if len(parent) != len(child) or len(parent) < 2:
        raise ValueError("Incomplete pairs")
    change = [(b.bit_count()-a.bit_count())/16 for a, b in zip(parent, child)]
    gain = sum((b & ~a).bit_count() for a, b in zip(parent, child))
    loss = sum((a & ~b).bit_count() for a, b in zip(parent, child))
    mean = statistics.mean(change)
    radius = 1.96*statistics.stdev(change)/math.sqrt(len(change))
    return dict(gain=gain, loss=loss, better=sum(x > 0 for x in change),
                equal=change.count(0), worse=sum(x < 0 for x in change),
                delta_pp=mean*100, ci95_pp=[100*(mean-radius), 100*(mean+radius)])


def promote(screen, validation, key, diff):
    return (screen[key]["wins"] > screen["D"]["wins"] and diff["ci95_pp"][0] > 0
            and all(b > a for a, b in zip(validation["D"]["blocks"], validation[key]["blocks"])))


def run(folder, threads, full):
    check_profile(json.loads(PROFILE.read_text(encoding="utf-8")))
    folder.mkdir(parents=True, exist_ok=True)
    ref = json.loads((ROOT/"research/step-33.json").read_text(encoding="utf-8"))
    original = league.field()
    plans = {k: list(astuple(v)) for k, v in original.items()}
    if plans != ref["plans"]:
        raise ValueError("Step 33 field changed")
    hashes = {}
    if full:
        hashes["anchor_D"] = parity.regression(folder, threads)["csv_sha256"]
        old, _, _ = play(folder, threads, plans, league.FULL, "", hashes, {})
        if any(ref["csv_sha256"][k] != h for k, h in hashes.items()) or old["wins"] != ref["results"]["D"]["wins"]:
            raise ValueError("Step 33 regression")
        print("Regression passed", flush=True)
    screen_batch, test_batch = FULL if full else QUICK
    children = mutations(original["D"])
    family = dict(D=original["D"], **children)
    starts, times = {}, {}

    def stage(label, batch, keys):
        results, masks = {}, {}
        for k in keys:
            lineup = dict(plans, D=list(astuple(family[k])))
            results[k], masks[k], times[label+k] = play(
                folder, threads, lineup, batch, label+k+"_", hashes, starts)
            print(label, k, results[k]["wins"], results[k]["blocks"], flush=True)
        return results, masks

    screen, _ = stage("screen", screen_batch, family)
    choice = select(screen)
    frozen = dict(parent=asdict(original["D"]), selected=choice, child=asdict(children[choice]),
                  screening=screen, seeds=list(screen_batch))
    save(folder/"selection.json", frozen)
    validation, masks = stage("test", test_batch, ("D", choice))
    diff = paired(masks["D"], masks[choice])
    active = choice if full and promote(screen, validation, choice, diff) else "D"
    generation = dict(active=active, policy=asdict(family[active]), archive=plans, selection=frozen)
    save(folder/"generation.json", generation)
    report = dict(full=full, threads=threads, engine_seconds=times, csv_sha256=hashes,
                  family={k: asdict(p) for k, p in family.items()}, screen=screen, selected=choice,
                  validation=validation, paired=diff, active=active, batches=[screen_batch, test_batch],
                  games=16*(screen_batch[1]*len(family)+2*test_batch[1]))
    save(folder/"summary.json", report)
    save(folder/"records.json", masks)
    print(choice, diff, active, sum(times.values()), flush=True)
    return report, masks, generation


def render(folder, report, records):
    template = (ROOT/"tools/evolve_report.html").read_text(encoding="utf-8")
    payload = json.dumps(dict(**report, records=records), separators=(",", ":"))
    (folder/"report.html").write_text(template.replace("__DATA__", payload), encoding="utf-8")


def verify(report, generation):
    ref = json.loads((ROOT/"research/step-34.json").read_text(encoding="utf-8"))
    saved = json.loads((ROOT/"research/step-34-generation.json").read_text(encoding="utf-8"))
    for key in ("threads", "engine_seconds"):
        ref[key] = report[key]
    if ref != json.loads(json.dumps(report)) or saved != generation:
        raise ValueError("Replay mismatch")
    print("All CSVs and generation decisions match")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--full", action="store_true")
    mode.add_argument("--replay", action="store_true")
    parser.add_argument("--threads", type=int, default=1, choices=range(1, 65))
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    folder = args.out or ROOT/"out"/("evolve-replay" if args.replay else "evolve-main" if args.full else "evolve")
    report, records, generation = run(folder, args.threads, args.full or args.replay)
    if args.replay:
        verify(report, generation)
    else:
        render(folder, report, records)


if __name__ == "__main__":
    main()
