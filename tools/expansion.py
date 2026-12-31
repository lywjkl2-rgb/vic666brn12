"""Learn when to resume builder improvements, then test on untouched maps."""
import argparse
from dataclasses import astuple
import json
import os
from pathlib import Path
import random
import statistics
import subprocess

import arena
import campaign
import learn
import timing
from lab import PROFILE, ROOT, check_profile

STARTS = (6, 11, 16, 21, 26)
ENDS = (30, 35, 40, 45, 50, 60)
VARS = ("cities", "population", "supply", "facilities", "settler", "builder", "guards",
        "barbarians", "wars", "enemies", "raids", "sites", "quality", "plains", "hills", "explored")
AUDIT = timing.CHECKPOINT + ("ceded50", "fallen50", "losses50", "breaches50")
EXTRA = AUDIT + tuple(k for j in (0, 1) for k in (f"keep{j}", *(f"s{j}_{v}" for v in VARS)))
MODES = ("original", "fixed", "conditional", "learned")
EVAL = {"base": (1800000, 5000), "finalists": (1810000, 2000), "rotate": (1820000, 2000)}
OLD = (21, 40)


def policy_line(policy):
    if isinstance(policy, str):
        return "coins "+policy
    return "vote "+" ".join(str(z) for split in policy for z in split)


def observation(row, j):
    return tuple(row[f"s{j}_{v}"] for v in VARS)


def check_actions(rows, votes, start, end):
    for i, r in enumerate(rows):
        for j, t in enumerate((max(start, end-10), end)):
            a, x = r[f"keep{j}"], observation(r, j)
            active = (votes and r["turn"] > t and not 0 < r["eliminated"] <= t
                      and (j == 0 or r["keep0"] == 1))
            if not active:
                if a != -1 or any(x):
                    raise ValueError("Unexpected decision or observations")
                continue
            policy = votes[j]
            expected = int(policy[i]) if isinstance(policy, str) else learn.predict(policy, x)
            if not x[0] or a != expected:
                raise ValueError("Inconsistent expansion decision")


def run(folder, name, n, seed, threads, mode, window, votes=(), case="base"):
    if (mode == "learned" and len(votes) != 2) or (mode != "learned" and votes):
        raise ValueError("Expected two rules only for learned policies")
    plans = arena.load_plans()
    rivals, bonus, rotation = arena.CASES[case]
    binary = ROOT / "build" / ("frontier.exe" if os.name == "nt" else "frontier")
    seats = ("53",)+rivals
    args = (seed, n, threads, bonus, rotation, 100, *window, MODES.index(mode))
    data = "".join(policy_line(v)+"\n" for v in votes)
    data += "".join(" ".join(map(str, astuple(plans[k])))+"\n" for k in seats)
    result = subprocess.run([binary, "expand", *map(str, args)], input=data, text=True, capture_output=True)
    if result.returncode:
        raise ValueError(result.stderr.strip())
    rows, seconds, raw = campaign.parse_run(result, seed, n, 200, extra=EXTRA)
    if any(r["turn"] < 50 for r in rows):
        raise ValueError("Unobserved checkpoint")
    check_actions(rows, votes, *window)
    stats = campaign.aggregate(rows, seconds, raw)
    stats.update(seed=seed, seats=seats, case=case, rotation=rotation, mode=mode, window=window,
                 progress={k: statistics.mean(r[k] for r in rows) for k in AUDIT},
                 decisions=[sum(r[f"keep{j}"] >= 0 for r in rows) for j in (0, 1)],
                 continued=[sum(r[f"keep{j}"] == 1 for r in rows) for j in (0, 1)])
    (folder/(name+".csv")).write_bytes(raw.encode())
    return rows, stats


def rank(stats):
    a, b = stats["window"]
    return (stats["win"], a-b, -a)


def screen(folder, threads, full):
    check_profile(json.loads(PROFILE.read_text(encoding="utf-8")))
    folder.mkdir(exist_ok=True, parents=True)
    n, seed = (1200, 1600000) if full else (8, 1550000)
    _, base = run(folder, "scan_original", n, seed, threads, "original", OLD)
    grid = {}
    for start in STARTS:
        for end in ENDS:
            key = f"scan_{start}_{end}"
            _, grid[key] = run(folder, key, n, seed, threads, "fixed", (start, end))
        print(start, [grid[f"scan_{start}_{b}"]["win"] for b in ENDS], flush=True)
    selected = max(grid.values(), key=rank)["window"]
    report = dict(original=base, grid=grid, selected=selected)
    timing.save(folder/"screen.json", report)
    return report


def train(folder, threads, full, window):
    """Backward induction: learn the last decision first on disjoint maps."""
    rules = [timing.CHANGE, timing.CHANGE]
    stats = {}
    maps, seed = (5000, 1700000) if full else (40, 1551000)
    for stage in (1, 0):
        voters = []
        for i, coin in enumerate(learn.COINS):
            rng = random.Random(coin+100*stage)
            policies = rules.copy()
            policies[stage] = "".join(str(rng.getrandbits(1)) for _ in range(maps))
            name = f"train_{stage}_{coin}"
            first = seed+maps*(3*(1-stage)+i)
            rows, stats[name] = run(folder, name, maps, first, threads, "learned", window, policies)
            samples = [(observation(r, stage), r[f"keep{stage}"], learn.score2(r))
                       for r in rows if r[f"keep{stage}"] >= 0]
            voters.append(learn.fit(samples))
        rules[stage] = voters
        print("stage", stage, voters, flush=True)
    model = dict(version=1, full=full, opening=vars(arena.load_plans()["53"]),
                 window=window, features=VARS, seeds=learn.COINS, rules=rules)
    timing.save(folder/"training.json", stats)
    timing.save(folder/"model.json", model)
    return stats


def load_model(path):
    m = json.loads(path.read_text(encoding="utf-8"))
    a,b = m["window"]
    if (m["version"] != 1 or tuple(m["features"]) != VARS or len(m["rules"]) != 2
            or m["opening"] != vars(arena.load_plans()["53"]) or a not in STARTS or b not in ENDS):
        raise ValueError("Incompatible policy")
    for rule in m["rules"]:
        if len(rule) != 3 or any(not (0 <= f < len(VARS) and -1000000 <= cut <= 1000000
                                     and above in (0, 1)) for f,cut,above in rule):
            raise ValueError("Invalid vote")
    return m


def comparison(rows, baseline):
    pair = timing.contrast(rows, baseline)
    pair["better"] = pair["win_difference_pp"] > 0 and pair["p"] < .05/6
    return pair


def evaluate(folder, threads, model):
    results = {}
    w = model["window"]
    for i, (case, (seed, n)) in enumerate(EVAL.items()):
        if not model["full"]:
            seed, n = 1560000+100*i, 25
        runs, outcomes = {}, {}
        for key, mode, span in (("original","original",OLD), ("old","fixed",OLD),
                                ("best","fixed",w), ("conditional","conditional",w),
                                ("learned","learned",w)):
            votes = model["rules"] if mode=="learned" else ()
            rows, runs[key] = run(folder, case+"_"+key, n, seed, threads, mode, span, votes, case)
            outcomes[key] = [dict(seed=r["seed"], winner=r["winner"]) for r in rows]
        vs = {k: {ref: comparison(outcomes[k], outcomes[ref]) for ref in ("original","old")}
              for k in ("best","conditional","learned")}
        passes = [k for k, pairs in vs.items() if case == "base" and all(x["better"] for x in pairs.values())]
        # Descriptive only. This comparison does not enter the six primary tests.
        results[case] = dict(runs=runs, vs=vs, passes_primary=passes,
                             learned_vs_fixed=learn.compare(outcomes["learned"], outcomes["best"]))
        print(case, {k:v["win"] for k,v in runs.items()}, passes, flush=True)
    return results


def finish(folder, threads, full, scan):
    training = train(folder, threads, full, scan["selected"])
    model = load_model(folder/"model.json")
    evaluation = evaluate(folder, threads, model)
    runs = [scan["original"], *scan["grid"].values(), *training.values()]
    runs.extend(r for test in evaluation.values() for r in test["runs"].values())
    report = dict(version="Frontier Lab 0.11", full=full, threads=threads, limit=200, bonus=30,
                  culture_pct=100, societies=True, truces=True, screening=scan, model=model,
                  training=training, evaluation=evaluation, games=sum(r["games"] for r in runs),
                  engine_seconds=sum(r["engine_seconds"] for r in runs),
                  random_decisions=sum(r["decisions"][int(k.split("_")[1])] for k,r in training.items()))
    timing.save(folder/"summary.json", report)
    return report


def replay(folder, path, threads):
    model = load_model(path)
    folder.mkdir(exist_ok=True, parents=True)
    seed, n = EVAL["base"] if model["full"] else (1560000, 25)
    for key, mode in (("best","fixed"), ("conditional","conditional"), ("learned","learned")):
        votes = model["rules"] if mode=="learned" else ()
        _, stats = run(folder, "replay_"+key, n, seed, threads, mode, model["window"], votes)
        print(key, stats["win"], stats["csv_sha256"])


def write_report(folder):
    template = (ROOT/"tools/expansion_report.html").read_text(encoding="utf-8")
    report = json.loads((folder/"summary.json").read_text(encoding="utf-8"))
    payload = json.dumps(report, ensure_ascii=False).replace("<", r"\u003c")
    (folder/"report.html").write_text(template.replace("__DATA__", payload), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--threads", type=int, default=1)
    parser.add_argument("--out", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--full", action="store_true")
    mode.add_argument("--replay", type=Path)
    args = parser.parse_args()
    if not 1 <= args.threads <= 64:
        parser.error("Choose 1..64 threads")
    check_profile(json.loads(PROFILE.read_text(encoding="utf-8")))
    if args.replay:
        return replay(args.out or ROOT/"out/expansion-replay", args.replay, args.threads)
    folder = args.out or ROOT/("out/expansion-main" if args.full else "out/expansion")
    finish(folder, args.threads, args.full, screen(folder, args.threads, args.full))
    write_report(folder)
    print(folder/"report.html")


if __name__ == "__main__":
    main()
