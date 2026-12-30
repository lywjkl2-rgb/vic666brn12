"""Run deterministic opening experiments and prepare a portable player-view report."""
import argparse
import csv
import io
import json
import math
import os
import statistics as stats
import subprocess
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROFILE = ROOT / "profiles/online.json"
POLICIES = ("adaptive", "expansion", "watch")
ORDERS = ("미가입", "교역", "탐구", "의례", "수호")
COLUMNS = ("seed", "turn", "cities", "second_city", "population", "supply",
           "knowledge", "guards", "seen", "contacts", "warnings", "raids",
           "losses", "breaches", "cleared", "improvements",
           "interceptions", "failed_sites", "first_warning", "first_raid", "joined_turn",
           "first_war", "battles", "fallen", "taken", "ceded", "eliminated",
           "survived", "home_held", "region_held", "society")


def check_profile(profile):
    # Fail closed when a target cannot be represented by this fixed-size build.
    target = profile["target"]
    required = {
        "ruleset": "Gathering Storm", "game_speed": "Online",
        "map_size": "Standard", "map": "Continents", "width": 84, "height": 54,
        "major_players": 8, "city_states": 12, "barbarians": True,
        "community_mods": [], "vision": "player_observable_history_only",
        "game_modes": ["Secret Societies"], "difficulty": "Deity",
        "content": "All official DLC including Leader Pass", "start_era": "Ancient",
        "player_leader": "Seondeok", "opponents": "Random", "victories": "Default",
    }
    if target != required:
        raise ValueError("This build supports only the GS Online Standard reference profile")
    exp = profile["experiment"]
    if type(exp.get("warfare")) is not bool:
        raise ValueError("Invalid warfare flag")
    if exp["player_policy"] not in POLICIES:
        raise ValueError("Unknown policy")
    for key, lo, hi in (("rival_supply_bonus_pct", 0, 100), ("rounds", 1, 250), ("first_seed", 0, 2_000_000_000)):
        if type(exp[key]) is not int or not lo <= exp[key] <= hi:
            raise ValueError(f"Invalid {key}")


def engine(exp, games, threads, enabled=True, trace=False):
    args = [exp["first_seed"], games, exp["rounds"], threads, int(enabled),
            POLICIES.index(exp["player_policy"]), int(trace), exp["rival_supply_bonus_pct"], int(exp["warfare"])]
    binary = ROOT / "build" / ("frontier.exe" if os.name=="nt" else "frontier")
    run = subprocess.run([binary, *map(str, args)],
                         capture_output=True, text=True)
    if run.returncode:
        raise RuntimeError(run.stderr.strip())
    if trace:
        frames = []
        for text in run.stdout.splitlines():
            f = json.loads(text)
            f.update(zip(COLUMNS, f.pop("metrics"), strict=True))
            if f["turn"] != len(frames) or f["seen"] != len(f["tiles"]):
                raise RuntimeError("Invalid replay frame")
            frames.append(f)
        if len(frames) != exp["rounds"] + 1:
            raise RuntimeError("Incomplete replay")
        return frames
    reader = csv.DictReader(io.StringIO(run.stdout))
    if tuple(reader.fieldnames) != COLUMNS:
        raise RuntimeError("Unexpected engine output")
    rows = [{k: int(v) for k, v in row.items()} for row in reader]
    if len(rows) != games or any(
        r["turn"] != exp["rounds"] or r["seed"] != exp["first_seed"] + i
        for i, r in enumerate(rows)
    ):
        raise RuntimeError("Incomplete batch")
    return rows, float(run.stderr), run.stdout


def summarize(rows, seconds):
    events = {}
    for key in ("first_warning", "first_raid", "joined_turn", "first_war", "eliminated"):
        dates = [r[key] for r in rows if r[key]]
        events[key] = {"pct": round(100 * len(dates) / len(rows), 2),
                       "median_if_observed": stats.median(dates) if dates else None}
    settled = [r["second_city"] for r in rows if r["second_city"]]
    turns = rows[0]["turn"]
    n = len(rows)
    return {
        "games": n, "rounds": turns, "engine_seconds": seconds,
        "episodes_per_second": round(n / seconds, 1),
        "scheduled_player_turns_per_second": round(n * turns * 8 / seconds),
        "settled_pct": round(100 * len(settled) / n, 2),
        "second_city_median_if_settled": stats.median(settled) if settled else None,
        "events": events,
        "societies": dict(Counter(ORDERS[r["society"]] for r in rows)),
        "mean": {k: round(stats.mean(r[k] for r in rows), 4) for k in COLUMNS[2:-1]
                 if k != "second_city" and k not in events},
    }


def differences(on, off):
    result = {}
    for field in ("cities", "population", "contacts", "breaches", "knowledge", "raids", "interceptions", "survived", "ceded", "taken", "battles"):
        deltas = []
        for a, b in zip(on, off, strict=True):
            if a["seed"] != b["seed"] or a["turn"] != b["turn"]:
                raise ValueError("Unpaired observations")
            deltas.append(a[field] - b[field])
        margin = 1.96 * stats.stdev(deltas) / math.sqrt(len(deltas)) if len(deltas) > 1 else None
        result[field] = {"mean_on_minus_off": round(stats.mean(deltas), 4),
                         "approx_95_half_width": None if margin is None else round(margin, 4)}
    return result


def dump(data):
    return json.dumps(data, ensure_ascii=False, indent=2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--games", type=int, default=100)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--rounds", type=int)
    parser.add_argument("--rival-bonus", type=int, help="extra rival supply percent (0..100)")
    parser.add_argument("--policy", choices=POLICIES)
    parser.add_argument("--peace", action="store_true", help="disable wars between major factions")
    parser.add_argument("--paired", action="store_true", help="also run with orders disabled")
    parser.add_argument("--report", action="store_true")
    parser.add_argument("--out", type=Path, default=ROOT / "out")
    args = parser.parse_args()
    profile = json.loads(PROFILE.read_text(encoding="utf-8"))
    exp = profile["experiment"]
    if args.peace:
        exp["warfare"] = False
    for arg, key in ((args.rival_bonus, "rival_supply_bonus_pct"), (args.seed, "first_seed"), (args.rounds, "rounds"),
                     (args.policy, "player_policy")):
        if arg is not None:
            exp[key] = arg
    if not 1 <= args.games <= 1_000_000 or not 1 <= args.threads <= 64:
        parser.error("Expected 1..1000000 games and 1..64 threads")
    check_profile(profile)
    rows, seconds, raw = engine(exp, args.games, args.threads)
    summary = {"model": "Frontier 0.3 • independent opening simulation", "profile": profile,
               "threads": args.threads, "on": summarize(rows, seconds)}
    outputs = {"societies-on.csv": raw}
    if args.paired:
        controls, elapsed, control_raw = engine(exp, args.games, args.threads, False)
        summary.update(off=summarize(controls, elapsed), paired=differences(rows, controls))
        outputs["societies-off.csv"] = control_raw
    frames = engine(exp, 1, 1, trace=True)
    if any(frames[-1][k] != rows[0][k] for k in COLUMNS):
        raise RuntimeError("Replay diverged from first episode")
    outputs.update({"summary.json": dump(summary), "player-view.json": dump(frames)})
    if args.report:
        template = (ROOT / "tools/report.html").read_text(encoding="utf-8")
        data = json.dumps({"summary": summary, "frames": frames}, ensure_ascii=False)
        outputs["report.html"] = template.replace("/*DATA*/null", data.replace("<", "\\u003c"))
    args.out.mkdir(parents=True, exist_ok=True)
    for name, content in outputs.items():
        (args.out / name).write_text(content, encoding="utf-8")
    print(dump(summary))


if __name__ == "__main__":
    main()
