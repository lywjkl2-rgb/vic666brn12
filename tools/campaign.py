"""Run matched long campaigns with player-visible decisions and separate outcome data."""
import argparse
from collections import Counter
import csv
import hashlib
import io
import json
import math
import os
from pathlib import Path
import statistics as stats
import subprocess

from lab import COLUMNS, PROFILE, ROOT, check_profile, dump, summarize

EXTRA = ("reason", "winner", "era", "culture", "gold", "launches", "festivals",
         "treaties", "threats_seen", "player_finished")
ARMS = {"science_truce": (0, 1), "science_war": (0, 0),
        "culture_truce": (1, 1), "culture_war": (1, 0)}


def outcome(row):
    if row["reason"] == "timeout":
        return "timeout"
    if row["reason"] == "draw" and row["player_finished"]:
        return "draw"
    return "win" if row["winner"] == 0 else "loss"


AUDIT = ("capitals_seen", "peak_held", "seats_seen_all", "seats_held_two",
         "seats_held_three", "seats_held_four", "seats_ready")


FIELD = ("selected", "route", "adjacent", "siege", "first_capture", "first_loss", "retaken",
         "target_turns", "disconnected", "attack_turns", "defense_turns", "muster_turns",
         "group_turns", "retreat_turns", "hold_turns", "reserve_turns", "paid", "towns50",
         "pop50", "reversals", "recoveries", "attempts", "blocked", "displaced", "no_bypass",
         "diversions")


def run(seed, games, limit, threads, focus, truces, bonus, *, study=(), field=()):
    binary = ROOT / "build" / ("frontier.exe" if os.name == "nt" else "frontier")
    args = seed, games, limit, threads, focus, truces, bonus
    if study and field:
        raise ValueError("Choose one experiment")
    mode = "field" if field else "study" if study else "campaign"
    result = subprocess.run([binary, mode, *map(str, args + study + field)], capture_output=True, text=True)
    if result.returncode:
        raise ValueError(result.stderr.strip())
    return parse_run(result, seed, games, limit, study=study, field=field)


def parse_run(result, seed, games, limit, *, study=(), field=(), extra=()):
    reader = csv.DictReader(io.StringIO(result.stdout))
    if tuple(reader.fieldnames) != COLUMNS + EXTRA + (FIELD if field else AUDIT if study else extra):
        raise ValueError("Unexpected campaign schema")
    rows = []
    for i, raw in enumerate(reader):
        r = {k: (v if k == "reason" else int(v)) for k, v in raw.items()}
        if r["seed"] != seed + i or not 1 <= r["turn"] <= limit:
            raise ValueError("Invalid seed or horizon")
        if r["reason"] in ("science", "culture", "region"):
            if not 0 <= r["winner"] < 8 or (r["winner"] == 0) != bool(r["player_finished"]):
                raise ValueError("Inconsistent winner")
        elif r["reason"] not in ("draw", "timeout") or r["winner"] != -1:
            raise ValueError("Invalid conclusion")
        if r["reason"] == "timeout" and (r["turn"] != limit or r["player_finished"]):
            raise ValueError("Invalid timeout")
        rows.append(r)
    if len(rows) != games:
        raise ValueError("Truncated campaign data")
    return rows, float(result.stderr), result.stdout


def aggregate(rows, seconds, raw):
    n = len(rows)
    counts = Counter(map(outcome, rows))
    return dict(games=n, **{k: counts[k] for k in ("win", "draw", "loss", "timeout")},
                win_pct=round(100 * counts["win"] / n, 4),
                global_endings=dict(Counter(r["reason"] for r in rows)),
                mean={k: round(stats.mean(r[k] for r in rows), 4)
                      for k in ("turn", "survived", "cities", "battles", "treaties", "threats_seen")},
                engine_seconds=seconds, games_per_second=round(n / seconds, 1),
                csv_sha256=hashlib.sha256(raw.encode()).hexdigest())


def paired(a, b):
    delta = []
    for (seed, x), (other, y) in zip(a, b, strict=True):
        if seed != other:
            raise ValueError("Unpaired maps")
        delta.append(100 * (int(x) - int(y)))
    half = 1.96 * stats.stdev(delta) / math.sqrt(len(delta)) if len(delta) > 1 else None
    return dict(win_difference_pp=round(stats.mean(delta), 4),
                approx_95_half_width_pp=None if half is None else round(half, 4),
                only_first=delta.count(100), only_second=delta.count(-100))


def write_report(folder, report):
    template = (ROOT / "tools/campaign_report.html").read_text(encoding="utf-8")
    payload = json.dumps(report, ensure_ascii=False).replace("<", r"\u003c")
    (folder / "report.html").write_text(template.replace("__DATA__", payload), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--games", type=int, default=100)
    parser.add_argument("--threads", type=int, default=1)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--limit", type=int, default=200)
    parser.add_argument("--out", type=Path, default=ROOT / "out/campaign")
    args = parser.parse_args()
    if not 1 <= args.games <= 10000:
        parser.error("Choose 1..10000 maps per batch")
    profile = json.loads(PROFILE.read_text(encoding="utf-8"))
    exp = profile["experiment"]
    exp.update(first_seed=args.seed, player_policy="adaptive", warfare=True, rounds=args.limit)
    check_profile(profile)
    bonus = exp["rival_supply_bonus_pct"]
    args.out.mkdir(exist_ok=True, parents=True)
    report = dict(model="Frontier Lab 0.4", profile=profile, threads=args.threads,
                  societies=True, arms={}, comparisons={})
    wins = {}
    for name, (focus, truces) in ARMS.items():
        rows, seconds, raw = run(args.seed, args.games, args.limit, args.threads, focus, truces, bonus)
        (args.out / (name + ".csv")).write_bytes(raw.encode())
        report["arms"][name] = aggregate(rows, seconds, raw)
        wins[name] = [(r["seed"], outcome(r) == "win") for r in rows]
        print(name, report["arms"][name], flush=True)
    for a, b in (("science_truce", "science_war"), ("culture_truce", "culture_war"),
                 ("science_truce", "culture_truce"), ("science_war", "culture_war")):
        report["comparisons"][a + "_minus_" + b] = paired(wins[a], wins[b])
    (args.out / "summary.json").write_text(dump(report) + "\n", encoding="utf-8")
    write_report(args.out, report)
    # A distinct fixed-turn sample for compare.py. Never pool variable end states.
    if args.limit >= 50:
        rows, seconds, raw = run(args.seed, args.games, 50, args.threads, 0, 1, bonus)
        if any(r["turn"] != 50 for r in rows):
            raise ValueError("Early finish prevents a complete turn-50 comparison")
        exp["rounds"] = 50
        checkpoint = dict(model=report["model"], arm="science_truce", profile=profile,
                          on=summarize(rows, seconds))
        (args.out / "turn50.csv").write_bytes(raw.encode())
        (args.out / "turn50.json").write_text(dump(checkpoint) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
