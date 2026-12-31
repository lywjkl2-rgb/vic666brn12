"""Reproducible CPU policy search with disjoint screening and evaluation maps."""
import argparse
import csv
from dataclasses import asdict, astuple, dataclass, replace
import hashlib
import io
import itertools
import json
import os
from pathlib import Path
import random
import statistics
import subprocess

import campaign
from lab import COLUMNS, PROFILE, ROOT, check_profile, dump

STAGES = ((700000, 24, 120), (710000, 128, 12), (720000, 768, 3))
QUICK = ((690000, 4, 12), (691000, 8, 6), (692000, 16, 3))
HEADER = COLUMNS + campaign.EXTRA + campaign.FIELD + ("candidate", "first_declaration")


@dataclass(frozen=True)
class Plan:
    declare_at: int = 1
    recruit_at: int = 1
    reserve: int = 0
    army_limit: int = 3
    defense_range: int = 138
    science_pct: int = 100
    opening: int = 0


def candidates():
    plans = [Plan(t, t if delay else 1, reserve, limit, radius, weight, opening)
             for t, delay, reserve, limit, radius, weight, opening in itertools.product(
                 range(2, 7), (False, True), (0, 19, 38, 57), (1, 2, 3), (2, 138),
                 (0, 25, 50, 75, 100), (0, 1))]
    random.Random(7).shuffle(plans)
    return plans


def run_batch(plans, seed, maps, threads):
    binary = ROOT / "build" / ("frontier.exe" if os.name == "nt" else "frontier")
    data = "".join(" ".join(map(str, astuple(p))) + "\n" for p in plans)
    result = subprocess.run([binary, "search", str(seed), str(maps), str(threads)],
                            input=data, text=True, capture_output=True)
    if result.returncode:
        raise ValueError(result.stderr.strip())
    reader = csv.DictReader(io.StringIO(result.stdout))
    if tuple(reader.fieldnames) != HEADER:
        raise ValueError("Unexpected policy search schema")
    batches = [[] for _ in plans]
    for i, raw in enumerate(reader):
        idx, offset = divmod(i, maps)
        row = {k: (v if k == "reason" else int(v)) for k, v in raw.items()}
        if idx >= len(plans) or row["candidate"] != idx or row["seed"] != seed + offset:
            raise ValueError("Unexpected candidate or map order")
        if not 1 <= row["turn"] <= 200 or row["reason"] not in (
                "science", "culture", "region", "timeout", "draw"):
            raise ValueError("Invalid ending")
        if row["reason"] in ("draw", "timeout"):
            if row["winner"] != -1 or (row["reason"] == "timeout" and row["turn"] != 200):
                raise ValueError("Unexpected winner or timeout")
        elif not 0 <= row["winner"] < 8 or (row["winner"] == 0) != bool(row["player_finished"]):
            raise ValueError("Inconsistent winner")
        batches[idx].append(row)
    if any(len(batch) != maps for batch in batches):
        raise ValueError("Truncated data")
    return batches, float(result.stderr)


def pattern(rows):
    codes = {"win": "W", "draw": "D", "loss": "L", "timeout": "T"}
    return "".join(codes[campaign.outcome(r)] for r in rows)


def select(records, keep):
    # The numeric ID is a reproducible shuffled tie break, never a model input.
    ranked = sorted(records, key=lambda x: (-x[1].count("W"), -x[1].count("D"), x[0]))
    seen, unique, repeats = set(), [], []
    for i, outcomes in ranked:
        (repeats if outcomes in seen else unique).append(i)
        seen.add(outcomes)
    return (unique + repeats)[:keep], len(unique)


def write_json(path, data):
    path.write_text(dump(data) + "\n", encoding="utf-8")


def screening(folder, threads, full):
    stages = STAGES if full else QUICK
    grid = candidates()
    ids = list(range(len(grid) if full else 60))
    history = []
    for step, (seed, maps, keep) in enumerate(stages, 1):
        seconds = 0
        records = []
        # Bound peak memory even on a single-thread laptop.
        stride = max(1, 4096 // maps)
        for start in range(0, len(ids), stride):
            chunk = ids[start:start + stride]
            rows, elapsed = run_batch([grid[i] for i in chunk], seed, maps, threads)
            seconds += elapsed
            records.extend((i, pattern(r)) for i, r in zip(chunk, rows, strict=True))
        selected, distinct = select(records, keep)
        path = folder / f"screen-{step}.csv"
        with path.open("w", newline="", encoding="utf-8") as output:
            writer = csv.writer(output, lineterminator="\n")
            writer.writerow(["id", *asdict(Plan()), "outcomes", "promoted_rank"])
            ranks = {i: k for k, i in enumerate(selected, 1)}
            for i, outcomes in records:
                writer.writerow([i, *astuple(grid[i]), outcomes, ranks.get(i, 0)])
        history.append(dict(seed=seed, maps=maps, candidates=len(ids), kept=keep,
                            distinct=distinct, seconds=round(seconds, 5),
                            sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
        print("stage", step, history[-1], flush=True)
        ids = selected
    frozen = dict(stages=history, finalists=[dict(id=i, plan=asdict(grid[i])) for i in ids])
    write_json(folder / "frozen.json", frozen)
    return frozen


def summarize(rows):
    outcomes = pattern(rows)
    n = len(rows)
    return dict(win=outcomes.count("W"), loss=outcomes.count("L"), draw=outcomes.count("D"),
                timeout=outcomes.count("T"), win_pct=round(100*outcomes.count("W")/n, 4),
                war_pct=round(100*sum(r["first_war"] > 0 for r in rows)/n, 4),
                declaration_pct=(round(100*sum(r["first_declaration"] > 0 for r in rows)/n, 4)
                                 if "first_declaration" in rows[0] else None),
                mean={k: round(statistics.mean(r[k] for r in rows), 4) for k in
                      ("paid", "muster_turns", "towns50", "pop50", "battles", "turn", "survived")},
                victories={k: sum(r["winner"] == 0 and r["reason"] == k for r in rows)
                           for k in ("science", "culture", "region")})


def evaluate(folder, frozen, threads, full, sensitivity=False):
    seed, maps = (800000, 3000) if full else (693000, 30)
    if sensitivity:
        seed, maps = (810000, 2000) if full else (694000, 30)
    for stage in frozen["stages"]:
        if not (stage["seed"] + stage["maps"] <= seed or seed + maps <= stage["seed"]):
            raise ValueError("Screening and validation seeds overlap")
    selected = {f"pick{i}": Plan(**p["plan"]) for i, p in enumerate(frozen["finalists"], 1)}
    controls = {f"war{i}": Plan(declare_at=i) for i in range(1, 7)}
    controls.update(recruit6=Plan(recruit_at=6), both6=Plan(declare_at=6, recruit_at=6),
                    budget=Plan(reserve=38), culture_budget=Plan(reserve=38, science_pct=0))
    strategies = {**selected, **controls}
    if sensitivity:
        best = selected["pick1"]
        strategies = dict(pick1=best, simple=Plan(reserve=38, science_pct=0, opening=1),
                          adaptive=replace(best, opening=0), science=replace(best, science_pct=100),
                          wide=replace(best, defense_range=138),
                          early=replace(best, declare_at=1, recruit_at=1))
        folder = folder / "sensitivity"
        folder.mkdir(exist_ok=True)
    arms, wins = {}, {}

    def record(name, rows, elapsed, params):
        path = folder / (name + ".csv")
        with path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=rows[0].keys(), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        arms[name] = dict(**summarize(rows), settings=params, engine_seconds=elapsed,
                          sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        wins[name] = [(r["seed"], r["winner"] == 0) for r in rows]
        print(name, arms[name]["win_pct"], flush=True)

    for name, plan in strategies.items():
        batches, elapsed = run_batch([plan], seed, maps, threads)
        record(name, batches[0], elapsed, asdict(plan))
    if sensitivity:
        pairs = {f"pick1_minus_{k}": campaign.paired(wins["pick1"], w)
                 for k, w in wins.items() if k != "pick1"}
        return dict(seed=seed, maps=maps, arms=arms, pairs=pairs)
    # Use Step 6's actual order suppression, which also stops peaceful movement.
    for focus, name in enumerate(("develop", "culture_develop")):
        rows, elapsed, _ = campaign.run(seed, maps, 200, threads, focus, 1, 30, field=(6, 2))
        record(name, rows, elapsed, dict(doctrine=6, focus=focus))

    pairs = [("pick1", k) for k in ("budget", "develop", "culture_budget", "culture_develop")]
    pairs += [(k, "war1") for k in ("war2", "war3", "war4", "war5", "war6", "recruit6", "both6", "develop")]
    pairs += [("both6", "war6"), ("both6", "recruit6"), ("develop", "both6")]
    comparisons = {a + "_minus_" + b: campaign.paired(wins[a], wins[b]) for a, b in pairs}
    return dict(seed=seed, maps=maps, arms=arms, pairs=comparisons)


def finish(folder, threads, full):
    profile = json.loads(PROFILE.read_text(encoding="utf-8"))
    check_profile(profile)
    frozen = json.loads((folder / "frozen.json").read_text(encoding="utf-8"))
    validation = evaluate(folder, frozen, threads, full)
    sensitivity = evaluate(folder, frozen, threads, full, sensitivity=True)
    total = sum(s["maps"]*s["candidates"] for s in frozen["stages"])
    report = dict(model="Frontier Lab 0.7", profile_id=profile["id"], threads=threads,
                  rival_bonus=30, societies=True, truces=True, limit=200, screening_games=total,
                  validation_games=validation["maps"]*len(validation["arms"]),
                  sensitivity_games=sensitivity["maps"]*len(sensitivity["arms"]),
                  **frozen, validation=validation, sensitivity=sensitivity)
    write_json(folder / "summary.json", report)
    return report


def write_report(folder, report):
    template = (ROOT / "tools/search_report.html").read_text(encoding="utf-8")
    payload = json.dumps(report, ensure_ascii=False).replace("<", r"\u003c")
    (folder / "report.html").write_text(template.replace("__DATA__", payload), encoding="utf-8")


def replay(path, folder, threads, seed, maps, rank):
    frozen = json.loads(path.read_text(encoding="utf-8"))
    choice = frozen["finalists"][rank-1]
    plan = Plan(**choice["plan"])
    batches, elapsed = run_batch([plan], seed, maps, threads)
    rows = batches[0]
    with (folder / "replay.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=HEADER, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    result = dict(rank=rank, candidate=choice, seed=seed, maps=maps, engine_seconds=elapsed,
                  **summarize(rows))
    write_json(folder / "replay.json", result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--full", action="store_true", help="Use the complete 2400-plan grid")
    mode.add_argument("--replay", type=Path, help="Run one finalist from a saved frozen.json")
    parser.add_argument("--rank", type=int, default=1, choices=(1, 2, 3))
    parser.add_argument("--seed", type=int, default=800000, help="First map for replay")
    parser.add_argument("--maps", type=int, default=30, help="Number of maps for replay")
    parser.add_argument("--threads", type=int, default=1)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if not 1 <= args.threads <= 64 or not 1 <= args.maps <= 4096:
        parser.error("Choose 1..64 threads and 1..4096 replay maps")
    check_profile(json.loads(PROFILE.read_text(encoding="utf-8")))
    folder = args.out or ROOT / ("out/search-main" if args.full else "out/search")
    folder.mkdir(exist_ok=True, parents=True)
    if args.replay:
        print(dump(replay(args.replay, folder, args.threads, args.seed, args.maps, args.rank)))
        return
    screening(folder, args.threads, args.full)
    report = finish(folder, args.threads, args.full)
    write_report(folder, report)
    print(folder / "report.html")


if __name__ == "__main__":
    main()
