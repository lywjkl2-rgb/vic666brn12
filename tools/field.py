"""Step 6. Change only the first faction's orders and per-squad upkeep."""
import argparse
import json
import statistics as stats
from pathlib import Path

import campaign
from lab import ROOT, PROFILE, check_profile, dump

ARMS = {"base": (0, 2), "capitals": (1, 2), "group": (2, 2), "hold": (3, 2),
        "reserve": (4, 2), "budget": (5, 2), "develop": (6, 2),
        "free": (0, 0), "heavy": (0, 4), "budget_free": (5, 0), "budget_heavy": (5, 4)}
PAIRS = [("capitals", "base"), ("group", "capitals"), ("hold", "group"), ("reserve", "hold"),
         ("reserve", "base"), ("budget", "base"), ("develop", "base"),
         ("free", "base"), ("heavy", "base"), ("budget_free", "free"),
         ("budget_heavy", "heavy"), ("budget_heavy", "budget"), ("budget_free", "budget")]


def check(row):
    if row["turn"] < 50 or not 0 <= row["towns50"] <= row["pop50"]:
        raise ValueError("Missing fixed-turn observation")
    dates = [row[k] for k in ("selected", "adjacent", "siege", "first_capture", "first_loss", "retaken")]
    if not all(0 <= t <= row["turn"] for t in dates):
        raise ValueError("Unexpected event turn")
    if any(y and not 0 < x <= y for x, y in zip(dates, dates[1:])):
        raise ValueError("Inconsistent first target history")
    if (row["route"] and not 0 < row["selected"] <= row["route"] <= row["turn"]
            or row["blocked"] > row["attempts"] or row["reversals"] > row["taken"]
            or row["recoveries"] > row["ceded"] or row["displaced"] > row["muster_turns"]
            or row["no_bypass"] + row["disconnected"] > row["target_turns"]):
        raise ValueError("Inconsistent field counters")


def analyze(rows, seconds, raw, doctrine, upkeep):
    for row in rows:
        check(row)
    result = campaign.aggregate(rows, seconds, raw)
    result.update(doctrine=doctrine, upkeep=upkeep)
    result["events"] = {k: sum(r[k] > 0 for r in rows) for k in campaign.FIELD[:7]}
    result["events"]["displaced"] = sum(r["displaced"] > 0 for r in rows)
    result["totals"] = {k: sum(r[k] for r in rows) for k in campaign.FIELD[7:]}
    result["mean"].update({k: round(stats.mean(r[k] for r in rows), 4)
                           for k in (*campaign.FIELD[7:], "taken", "ceded", "fallen")})
    result["arrival"] = {}
    for key, reached in (("reached", True), ("missed", False)):
        subset = [r for r in rows if r["selected"] and bool(r["adjacent"]) == reached]
        result["arrival"][key] = {
            "games": len(subset),
            **{k: stats.median(r[k] for r in subset) if subset else None
               for k in ("selected", "target_turns")},
        }
    return result


def write_report(folder, report):
    template = (ROOT / "tools/field_report.html").read_text(encoding="utf-8")
    payload = json.dumps(report, ensure_ascii=False).replace("<", r"\u003c")
    (folder / "report.html").write_text(template.replace("__DATA__", payload), encoding="utf-8")
    (folder / "summary.json").write_text(dump(report) + "\n", encoding="utf-8")


def run(folder, seed, games, threads, *, confirm=False, verbose=False):
    profile = json.loads(PROFILE.read_text(encoding="utf-8"))
    check_profile(profile)
    folder.mkdir(exist_ok=True, parents=True)
    report = dict(model="Frontier Lab 0.6", profile_id=profile["id"], seed=seed, games=games,
                  threads=threads, focus="science", limit=200, rival_bonus=30, societies=True,
                  truces=True, confirm=confirm, arms={})
    wins = {}
    for key, (doctrine, upkeep) in ARMS.items():
        if confirm and key not in ("base", "budget"):
            continue
        rows, seconds, raw = campaign.run(seed, games, 200, threads, 0, 1, 30, field=(doctrine, upkeep))
        summary = analyze(rows, seconds, raw, doctrine, upkeep)
        report["arms"][key] = summary
        wins[key] = [(r["seed"], campaign.outcome(r) == "win") for r in rows]
        (folder / (key + ".csv")).write_bytes(raw.encode())
        if verbose:
            print(key, summary["win_pct"], summary["events"], flush=True)
    report["pairs"] = {a + "_minus_" + b: campaign.paired(wins[a], wins[b])
                       for a, b in PAIRS if a in wins and b in wins}
    write_report(folder, report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--games", type=int, default=30)
    parser.add_argument("--threads", type=int, default=1)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--confirm", action="store_true")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if not 1 <= args.games <= 10000:
        parser.error("Choose 1..10000 maps per batch")
    seed = args.seed if args.seed is not None else (600000 if args.confirm else 500000)
    folder = args.out or ROOT / ("out/field-confirm" if args.confirm else "out/field")
    run(folder, seed, args.games, args.threads, confirm=args.confirm, verbose=True)
