"""Four exploratory generations, a common selection round and one held-out comparison."""
import argparse
from collections import Counter
from dataclasses import asdict, astuple, replace
from itertools import combinations, product
import json
from pathlib import Path
import random

import evolve
import league
import parity
import search
from lab import ROOT, PROFILE, check_profile

BATCHES = {
    "full": [(5200000+1000*i, 64) for i in range(4)]+[(5300000, 128), (5400000, 512)],
    "laptop": [(5160000+100*i, n) for i, n in enumerate((8, 8, 8, 8, 16, 64))],
    "quick": [(5150000+100*i, 2) for i in range(6)],
}
DOMAIN = dict(declare_at=range(1, 7), recruit_at=range(1, 7),
              reserve=range(0, 153, 19), army_limit=(1, 2, 3),
              defense_range=(1, 2, 3, 4, 6, 9, 12, 18, 138), opening=(0, 1, 2))


def load_previous():
    ref = json.loads((ROOT/"research/step-34.json").read_text(encoding="utf-8"))
    prev = json.loads((ROOT/"research/step-34-generation.json").read_text(encoding="utf-8"))
    field = league.field()
    if (prev["active"] != "D" or prev["policy"] != asdict(field["D"])
            or prev["archive"] != {k: list(astuple(p)) for k, p in field.items()}):
        raise ValueError("Unexpected parent or opposing field")
    used = set(search.candidates()) | set(field.values())
    used.update(search.Plan(**p) for p in ref["family"].values())
    return prev["archive"], field["D"], used, ref["csv_sha256"]


def propose(parent, used, frequency, rng):
    """Choose a complete, previously unseen triple, independent of game seeds."""
    pairs = list(combinations(DOMAIN, 2))
    rng.shuffle(pairs)
    pairs.sort(key=lambda ab: sum(frequency[k] for k in ab))
    for a, b in pairs:
        options = list(product(DOMAIN[a], DOMAIN[b]))
        rng.shuffle(options)
        for va, vb in options:
            if getattr(parent, a) == va or getattr(parent, b) == vb:
                continue
            kids = dict(X=replace(parent, **{a: va}), Y=replace(parent, **{b: vb}),
                        XY=replace(parent, **{a: va, b: vb}))
            if used.isdisjoint(kids.values()):
                return kids, (a, b)
    raise ValueError("No complete new factorial comparison")


def effects(wins, games):
    p, x, y, xy = (wins[k] for k in ("P", "X", "Y", "XY"))
    contrasts = dict(X=x-p, Y=y-p, XY=xy-p, X_given_Y=xy-y, Y_given_X=xy-x,
                     interaction=xy-x-y+p)
    return {k: 100*v/games for k, v in contrasts.items()}


def best(stats, keys):
    # max keeps the first entry on ties.
    return max(keys, key=lambda k: stats[k]["wins"])


def child_cpu():
    try:
        import resource
    except ImportError:  # Windows
        return None
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return usage.ru_utime+usage.ru_stime


def run(folder, threads, preset):
    check_profile(json.loads(PROFILE.read_text(encoding="utf-8")))
    folder.mkdir(parents=True, exist_ok=True)
    archive, baseline, used, previous = load_previous()
    batches = BATCHES[preset]
    full = preset == "full"
    hashes, times, starts = {}, {}, {}
    if full:
        hashes["anchor_D"] = parity.regression(folder, threads)["csv_sha256"]
        evolve.play(folder, threads, archive, evolve.FULL[0], "screenD_", hashes, starts)
        if any(previous[k] != digest for k, digest in hashes.items()):
            raise ValueError("Step 34 regression")
        print("Step 34 regression passed", flush=True)

    def evaluate(stage, batch, plans):
        stats, masks = {}, {}
        for key, plan in plans.items():
            name = stage+"_"+key
            lineup = dict(archive, D=list(astuple(plan)))
            before = child_cpu()
            stats[key], masks[key], seconds = evolve.play(
                folder, threads, lineup, batch, name+"_", hashes, starts)
            cpu = None if before is None else child_cpu()-before
            times[name] = dict(engine_seconds=seconds, cpu_seconds=cpu)
        print(stage, {k: s["wins"] for k, s in stats.items()}, flush=True)
        return stats, masks

    rng = random.Random(35)
    frequency = Counter()
    parent, source = baseline, "D"
    history, finalists = [], {"D": baseline}
    for index, batch in enumerate(batches[:4], 1):
        label = f"G{index}"
        children, axes = propose(parent, used, frequency, rng)
        frequency.update(axes)
        used.update(children.values())
        plans = dict(P=parent, **children)
        stats, _ = evaluate(label, batch, plans)
        chosen = best(stats, children)
        wins = {k: v["wins"] for k, v in stats.items()}
        history.append(dict(label=label, source=source, axes=list(axes), chosen=chosen,
                            plans={k: asdict(v) for k, v in plans.items()}, stats=stats,
                            effects_pp=effects(wins, 16*batch[1])))
        source, parent = label, children[chosen]
        finalists[label] = parent
        evolve.save(folder/"history.json", history)

    screen, _ = evaluate("select", batches[4], finalists)
    choice = best(screen, [k for k in finalists if k != "D"])
    frozen = dict(history=history, screening=screen, selected=choice,
                  finalists={k: asdict(p) for k, p in finalists.items()})
    evolve.save(folder/"selection.json", frozen)
    validation, masks = evaluate("test", batches[5], {"D": baseline, choice: finalists[choice]})
    diff = evolve.paired(masks["D"], masks[choice])
    active = choice if full and evolve.promote(screen, validation, choice, diff) else "D"
    generation = dict(archive=archive, active=active, policy=asdict(finalists[active]), **frozen)
    games = 16*sum(n*count for (_, n), count in zip(batches, (4, 4, 4, 4, 5, 2), strict=True))
    report = dict(preset=preset, threads=threads, batches=batches, games=games,
                  csv_sha256=hashes, timings=times, validation=validation, paired=diff,
                  **generation)
    for name, payload in (("summary", report), ("generation", generation), ("records", masks)):
        evolve.save(folder/(name+".json"), payload)
    print(choice, diff, active, games, flush=True)
    return report, masks


def render(folder, report, masks):
    template = (ROOT/"tools/generations_report.html").read_text(encoding="utf-8")
    payload = json.dumps(dict(**report, records=masks), separators=(",", ":"))
    (folder/"report.html").write_text(template.replace("__DATA__", payload), encoding="utf-8")


def verify(report):
    ref = json.loads((ROOT/"research/step-35.json").read_text(encoding="utf-8"))
    actual = json.loads(json.dumps(report))
    for d in (actual, ref):
        del d["threads"], d["timings"]
    if actual != ref:
        raise ValueError("Generation replay mismatch")
    print("All CSVs, lineage, selection and holdout results match")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    for flag in ("full", "replay", "laptop"):
        mode.add_argument("--"+flag, action="store_true")
    parser.add_argument("--threads", type=int, default=1, choices=range(1, 65))
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    preset = "full" if args.full or args.replay else "laptop" if args.laptop else "quick"
    suffix = "-replay" if args.replay else {"full": "-main", "quick": "", "laptop": "-laptop"}[preset]
    folder = args.out or ROOT/"out"/("generations"+suffix)
    report, masks = run(folder, args.threads, preset)
    if args.replay:
        verify(report)
    else:
        render(folder, report, masks)


if __name__ == "__main__":
    main()
