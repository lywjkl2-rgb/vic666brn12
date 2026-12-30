"""Measure the rival bonus with and without inter-faction combat on matched seeds."""
import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import statistics as stats
from lab import PROFILE, ROOT, check_profile, dump, engine, summarize

FIELDS = ("cities", "survived", "home_held", "battles", "taken", "ceded")


def estimate(values):
    mean = stats.mean(values)
    half = 1.96 * stats.stdev(values) / math.sqrt(len(values))
    return [round(v, 6) for v in (mean, mean - half, mean + half)]


def contrasts(groups):
    """Four matched arms. Differences are +30 minus 0, then war minus peace."""
    deltas = {field: [] for field in FIELDS}
    for p0, p30, w0, w30 in zip(groups["peace0"], groups["peace30"],
                               groups["war0"], groups["war30"], strict=True):
        if len({(r["seed"], r["turn"]) for r in (p0, p30, w0, w30)}) != 1:
            raise ValueError("Unmatched map or horizon")
        for k in FIELDS:
            deltas[k].append((p30[k]-p0[k], w30[k]-w0[k]))
    result = {}
    for k, pairs in deltas.items():
        result[k] = {"peace": estimate([p for p, w in pairs]),
                     "war": estimate([w for p, w in pairs]),
                     "interaction": estimate([w-p for p, w in pairs])}
    return result


def run(profile, games, threads, out):
    out.mkdir(parents=True, exist_ok=True)
    check_profile(profile)
    report = {"model": "Frontier 0.3", "profile": profile, "games_per_arm": games,
              "threads": threads, "societies": True, "windows": {}}
    for turn in (50, 100):
        groups = {}
        results = {}
        for war in (False, True):
            for bonus in (0, 30):
                name = ("war" if war else "peace") + str(bonus)
                exp = dict(profile["experiment"], rounds=turn, warfare=war,
                           rival_supply_bonus_pct=bonus)
                rows, elapsed, raw = engine(exp, games, threads)
                if not war and any(r["first_war"] or r["battles"] or r["ceded"] for r in rows):
                    raise RuntimeError("Peace control entered combat")
                groups[name] = rows
                (out / f"{turn}-{name}.csv").write_bytes(raw.encode())
                summary = summarize(rows, elapsed)
                summary["csv_sha256"] = sha256(raw.encode()).hexdigest()
                results[name] = summary
                print(turn, name, summary["mean"]["cities"], summary["mean"]["survived"], flush=True)
        report["windows"][str(turn)] = {"arms": results, "paired": contrasts(groups)}
    # Demonstrate the earliest seed with a defeat, keeping every map in the statistics.
    examples = groups["war30"]
    example = next((r for r in examples if r["eliminated"]), examples[0])
    experiment = dict(profile["experiment"], first_seed=example["seed"], rounds=100,
                      warfare=True, rival_supply_bonus_pct=30)
    frames = engine(experiment, 1, 1, trace=True)
    if any(frames[-1][k] != v for k,v in example.items()):
        raise RuntimeError("Replay disagrees with batch")
    report["example_seed"] = example["seed"]
    summary = {"profile": dict(profile, experiment=dict(experiment, first_seed=examples[0]["seed"])),
               "threads": threads, "on": results["war30"], "model": report["model"]}
    template = (ROOT / "tools/report.html").read_text(encoding="utf-8")
    data = dump(dict(summary=summary, frames=frames, study=report)).replace("<", "\\u003c")
    (out / "report.html").write_text(template.replace("/*DATA*/null", data), encoding="utf-8")
    (out / "summary.json").write_text(dump(summary), encoding="utf-8")
    (out / "experiment.json").write_text(dump(report)+"\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--games", type=int, default=1000)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--out", type=Path, default=ROOT / "out/competition")
    args = parser.parse_args()
    if not 2 <= args.games <= 10000 or not 1 <= args.threads <= 64:
        parser.error("Use 2..10000 maps and 1..64 workers")
    run(json.loads(PROFILE.read_text(encoding="utf-8")), args.games, args.threads, args.out)
