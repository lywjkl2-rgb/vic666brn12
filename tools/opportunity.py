"""Learn a choice only when dispatch and construction can both start now."""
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
import expansion
import learn
import timing
from lab import PROFILE, ROOT, check_profile

ENDS = (60, 65, 70, 80, 90, 100, 120)
EVAL = {"base": (2100000, 8000), "finalists": (2110000, 2000), "rotate": (2120000, 2000)}


def screen(folder, threads, full):
    check_profile(json.loads(PROFILE.read_text(encoding="utf-8")))
    folder.mkdir(exist_ok=True, parents=True)
    seed, n = (1900000, 2000) if full else (1850000, 10)
    runs = {}
    for end in ENDS:
        name = f"scan_{end}"
        _, runs[name] = expansion.run(folder, name, n, seed, threads, "fixed", (16, end))
        print(name, runs[name]["win"], flush=True)
    selected = max(ENDS[1:], key=lambda t: (runs[f"scan_{t}"]["win"], -t))
    data = dict(runs=runs, selected=selected)
    timing.save(folder/"screen.json", data)
    return data


FEATURES = expansion.VARS + ("turn", "route_time", "build_time", "priority")
COUNTS = ("shortfall", "no_route", "events", "rich", "late", "departures", "deferred",
          "next_turn", "changed")
EXTRA = timing.CHECKPOINT + COUNTS + tuple(
    k for j in range(2) for k in (f"send{j}", *(f"e{j}_{v}" for v in FEATURES)))


def observation(row, j):
    return tuple(row[f"e{j}_{v}"] for v in FEATURES)


def check(rows, end, policies):
    for i, r in enumerate(rows):
        n = r["events"]
        if (any(r[k] < 0 for k in COUNTS) or n > 105 or r["changed"] > min(n, 2)
                or max(r["rich"], r["late"], r["departures"]) > n
                or not r["next_turn"] <= r["deferred"] <= min(r["rich"], n-r["departures"])):
            raise ValueError("Invalid opportunity counts")
        changed = 0
        prev = 15
        for j in range(2):
            a, x = r[f"send{j}"], observation(r, j)
            if j >= n:
                if a != -1 or any(x):
                    raise ValueError("Decision outside opportunity")
                continue
            t = r[f"e{j}_turn"]
            if not (prev < t <= min(r["turn"], 120) and r[f"e{j}_priority"] == int(t <= end)
                    and 0 < x[0] < 6 and x[2] >= 38 and x[3] < x[0] and not x[4] and not x[5]
                    and x[11] and x[-3] >= 4 and x[-2] in (2, 3)):
                raise ValueError("Invalid opportunity")
            prev = t
            expect = int(t <= end)
            if policies:
                rule = policies[j]
                expect = int(rule[i]) if isinstance(rule, str) else learn.predict(rule, x)
            if a != expect:
                raise ValueError("Unexpected action")
            changed += a != int(t <= end)
        if changed != r["changed"]:
            raise ValueError("Bad change count")


def run(folder, name, seed, n, threads, end, policies=(), case="base"):
    if len(policies) not in (0, 2):
        raise ValueError("Expected a fixed period or two policies")
    rivals, bonus, rotation = arena.CASES[case]
    seats = ("53",)+rivals
    plans = arena.load_plans()
    binary = ROOT / "build" / ("frontier.exe" if os.name == "nt" else "frontier")
    args = (seed, n, threads, bonus, rotation, 100, end, int(bool(policies)))
    data = "".join(expansion.policy_line(p)+"\n" for p in policies)
    data += "".join(" ".join(map(str, astuple(plans[k])))+"\n" for k in seats)
    result = subprocess.run([binary, "opportunity", *map(str, args)], input=data,
                            text=True, capture_output=True)
    if result.returncode:
        raise ValueError(result.stderr.strip())
    rows, seconds, raw = campaign.parse_run(result, seed, n, 200, extra=EXTRA)
    check(rows, end, policies)
    stats = campaign.aggregate(rows, seconds, raw)
    stats.update(seed=seed, seats=seats, rotation=rotation, case=case, end=end,
                 counts={k: sum(r[k] for r in rows) for k in COUNTS},
                 maps={k: sum(r[k] > 0 for r in rows) for k in COUNTS},
                 progress={k: statistics.mean(r[k] for r in rows) for k in timing.CHECKPOINT},
                 decisions=[sum(r[f"send{j}"] >= 0 for r in rows) for j in (0, 1)],
                 sent=[sum(r[f"send{j}"] == 1 for r in rows) for j in (0, 1)])
    (folder/(name+".csv")).write_bytes(raw.encode())
    return rows, stats


def train(folder, threads, full, end):
    rules = [None, None]
    stats = {}
    seed, n = (2000000, 6000) if full else (1851000, 64)
    for stage in (1, 0):
        voters = []
        for i, coin in enumerate(learn.COINS):
            rng = random.Random(coin+100*stage)
            policies = rules.copy()
            for j in range(stage+1):
                policies[j] = "".join(str(rng.getrandbits(1)) for _ in range(n))
            name = f"train_{stage}_{coin}"
            first = seed+n*(3*(1-stage)+i)
            rows, stats[name] = run(folder, name, first, n, threads, end, policies)
            samples = [(observation(r, stage), r[f"send{stage}"], learn.score2(r))
                       for r in rows if r[f"send{stage}"] >= 0]
            # Tiny smoke tests may not see the second event. Use the fixed rule then.
            split = learn.fit(samples) if samples else (FEATURES.index("priority"), 0, 1)
            voters.append(split)
            print(name, len(samples), split, flush=True)
        rules[stage] = voters
    model = dict(version=1, full=full, end=end, features=FEATURES, rules=rules,
                 seeds=learn.COINS, opening=vars(arena.load_plans()["53"]))
    timing.save(folder/"training.json", stats)
    timing.save(folder/"model.json", model)
    return stats


def load_model(path):
    m = json.loads(path.read_text(encoding="utf-8"))
    if (m["version"] != 1 or type(m["full"]) is not bool or tuple(m["features"]) != FEATURES
            or m["end"] not in ENDS[1:] or len(m["rules"]) != 2
            or m["opening"] != vars(arena.load_plans()["53"])):
        raise ValueError("Incompatible opportunity model")
    for rule in m["rules"]:
        if len(rule) != 3 or any(not (0 <= f < len(FEATURES) and -1000000 <= c <= 1000000
                                     and a in (0, 1)) for f, c, a in rule):
            raise ValueError("Invalid opportunity vote")
    return m


def decide(pairs):
    def wins(key):
        p = pairs[key]
        return p["p"] < .05/3 and p["win_difference_pp"] > 0
    if wins("learned_old") and wins("learned_long"):
        return "learned"
    return "long" if wins("long_old") else "old"


def first_difference(learned, fixed):
    """Describe where matched trajectories first diverge, without selecting policies."""
    groups = [[], [], []]
    for a,b in zip(learned, fixed, strict=True):
        if a["seed"] != b["seed"]:
            raise ValueError("Unpaired runs")
        j = next((i for i in (0, 1) if a[f"send{i}"] != b[f"send{i}"]), 2)
        if (j == 2 and a["winner"] != b["winner"]) or (j < 2 and min(a[f"send{j}"], b[f"send{j}"]) < 0):
            raise ValueError("Divergence without a decision")
        groups[j].append((a["winner"] == 0, b["winner"] == 0))
    return [dict(games=len(group), learned_only=group.count((True, False)),
                 fixed_only=group.count((False, True))) for group in groups]


def evaluate(folder, threads, model, replay=False):
    results = {}
    for i, (case, (seed, n)) in enumerate(EVAL.items()):
        if not model["full"]:
            seed, n = 1860000+i*100, 30
        end = model["end"]
        runs, outcomes = {}, {}
        for key, stop, policies in (("old", 60, ()), ("long", end, ()),
                                    ("learned", end, model["rules"]),
                                    ("builder", end, (timing.CONTROL, timing.CONTROL))):
            rows, stats = run(folder, case+"_"+key, seed, n, threads, stop, policies, case)
            runs[key] = stats
            outcomes[key] = [{k: r[k] for k in ("seed", "winner", "send0", "send1")} for r in rows]
            print(case, key, stats["win"], stats["decisions"], flush=True)
        pairs = {a+"_"+b: timing.contrast(outcomes[a], outcomes[b])
                 for a,b in (("long","old"), ("learned","old"), ("learned","long"))}
        results[case] = dict(runs=runs, pairs=pairs,
                             first_difference=first_difference(outcomes["learned"], outcomes["long"]),
                             diagnostic=learn.compare(outcomes["builder"], outcomes["long"]))
        if replay:
            break
    return results


def finish(folder, threads, full, scan, training):
    model = load_model(folder/"model.json")
    if model["full"] != full or scan["selected"] != model["end"]:
        raise ValueError("Selection mismatch")
    evaluation = evaluate(folder, threads, model)
    runs = [*scan["runs"].values(), *training.values(),
            *(r for e in evaluation.values() for r in e["runs"].values())]
    report = dict(version="Frontier Lab 0.12", threads=threads, full=full, bonus=30, limit=200,
                  societies=True, truces=True, screening=scan, training=training, model=model,
                  evaluation=evaluation, selected=decide(evaluation["base"]["pairs"]),
                  games=sum(r["games"] for r in runs),
                  engine_seconds=sum(r["engine_seconds"] for r in runs),
                  samples=[sum(training[f"train_{j}_{c}"]["decisions"][j] for c in learn.COINS)
                           for j in (0, 1)])
    timing.save(folder/"summary.json", report)
    return report


def write_report(folder):
    template = (ROOT/"tools/opportunity_report.html").read_text(encoding="utf-8")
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
        folder = args.out or ROOT/"out/opportunity-replay"
        folder.mkdir(exist_ok=True, parents=True)
        result = evaluate(folder, args.threads, load_model(args.replay), replay=True)
        for key,r in result["base"]["runs"].items():
            print(key, r["csv_sha256"])
        return
    folder = args.out or ROOT/("out/opportunity-main" if args.full else "out/opportunity")
    scan = screen(folder, args.threads, args.full)
    training = train(folder, args.threads, args.full, scan["selected"])
    finish(folder, args.threads, args.full, scan, training)
    write_report(folder)
    print(folder/"report.html")


if __name__ == "__main__":
    main()
