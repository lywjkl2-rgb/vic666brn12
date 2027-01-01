"""Step 21. Fixed-sample, paired replication of the Step 20 B vs A comparison."""
import argparse
from dataclasses import replace
from decimal import Decimal
import json
from pathlib import Path

import arena
import campaign
import first
import gates
import mobilize
import outbreak
import timing
from lab import PROFILE, ROOT, check_profile

FULL = {"anchor": (2100000, 2000), "fresh": (3500000, 40000)}
QUICK = {"anchor": (3450000, 25), "fresh": (3450100, 25)}
REFERENCE = ROOT / "research" / "step-21.json"


def plans():
    b = gates.load_baseline()
    a = replace(b, declare_at=4)
    if b.declare_at != 5 or a != arena.load_plans()["53"] or a.recruit_at != 4:
        raise ValueError("Step 20 policies changed")
    return {"A": a, "B": b}


def run(folder, threads, full):
    check_profile(json.loads(PROFILE.read_text(encoding="utf-8")))
    folder.mkdir(parents=True, exist_ok=True)
    old = json.loads((ROOT/"research/step-20.json").read_text(encoding="utf-8"))
    all_runs = {}
    for name, (seed, n) in (FULL if full else QUICK).items():
        runs = all_runs[name] = {}
        for key, plan in plans().items():
            rows, seconds, raw = mobilize.simulate(
                seed, n, "4", threads, mobilize.FIXED["4"], "gates",
                outbreak.EXTRA + gates.EXTRA, plan=plan)
            for row in rows:
                gates.check(row, plan.declare_at)
            stats = campaign.aggregate(rows, seconds, raw)
            stats.update(seed=seed, declare_at=plan.declare_at, recruit_at=plan.recruit_at,
                         **outbreak.describe(rows), **gates.describe(rows))
            if full and name == "anchor":
                previous = old["batches"]["anchor"]["runs"][key]
                if stats["csv_sha256"] != previous["csv_sha256"]:
                    raise ValueError(f"Step 20 regression for {key}")
            (folder/f"{name}_{key}.csv").write_bytes(raw.encode())
            runs[key] = stats
            print(name, key, n, "games completed", flush=True)
            del rows, raw
    return all_runs


def decision(win):
    if Decimal(win["p"]) >= Decimal("0.05") or not win["mean"]:
        return "inconclusive"
    return "confirmed" if win["mean"] > 0 else "reversed"


def load_rows(folder, name, runs, full):
    seed, n = (FULL if full else QUICK)[name]
    data = []
    for key, plan in plans().items():
        r = runs[key]
        if (r["seed"], r["games"], r["declare_at"], r["recruit_at"]) != (seed,n,plan.declare_at,4):
            raise ValueError("Unexpected replication schedule")
        rows = first.read(folder, name, key, r)
        for row in rows:
            gates.check(row, plan.declare_at)
            if row["threshold"] not in (0, 4):
                raise ValueError("Unexpected recruitment policy")
        counts = dict(win=sum(x["winner"] == 0 for x in rows),
                      **outbreak.describe(rows), **gates.describe(rows))
        if any(r[k] != value for k, value in counts.items()):
            raise ValueError("Totals differ from raw results")
        data.append(rows)
    gates.audit_declarations(*data)
    return data


def compare(a, b):
    pairs = list(zip(a, b, strict=True))
    if any(x["seed"] != y["seed"] for x, y in pairs):
        raise ValueError("Unmatched seeds")
    measures = {
        "win": lambda r: r["winner"] == 0,
        "war": lambda r: outbreak.early(r["opening"]),
        "multi": lambda r: outbreak.early(r["first_multi"]),
        "loss": lambda r: r["fallen50"],
        "cities_lost": lambda r: r["ceded50"],
    }
    contrasts = {k: gates.estimate([f(y)-f(x) for x,y in pairs], binary=k=="win")
                 for k,f in measures.items()}
    return dict(seed=a[0]["seed"], games=len(a), a=sum(measures["win"](x) for x in a),
                b=sum(measures["win"](x) for x in b), contrasts=contrasts)


def analyze(a, b, split):
    result = compare(a, b)
    result["blocks"] = []
    if split:
        if len(a) % 4:
            raise ValueError("Expected four equal blocks")
        size = len(a)//4
        result["blocks"] = [compare(a[i:i+size], b[i:i+size]) for i in range(0, len(a), size)]
    return result


def summarize(folder, runs, threads, full):
    batches = {}
    for name in FULL:
        a, b = load_rows(folder, name, runs[name], full)
        batches[name] = dict(runs=runs[name], **analyze(a, b, full and name=="fresh"))
        del a, b
    stats = [r for pair in runs.values() for r in pair.values()]
    outcome = decision(batches["fresh"]["contrasts"]["win"]) if full else None
    policy = json.loads((ROOT/"research/step-20-policy.json").read_text(encoding="utf-8"))
    report = dict(version="Frontier Lab 0.21", full=full, batches=batches, threads=threads,
                  games=sum(r["games"] for r in stats), engine_seconds=sum(r["engine_seconds"] for r in stats),
                  primary="fresh B-A", cutoff=.05, decision=outcome, baseline=policy,
                  selected=("A" if outcome=="reversed" else "B") if full else None)
    timing.save(folder/"summary.json", report)
    return report


def check_replay(report):
    expected = json.loads(REFERENCE.read_text(encoding="utf-8"))
    def stable(item):
        if isinstance(item, dict):
            return {k:stable(v) for k,v in item.items()
                    if k not in ("threads","engine_seconds","games_per_second")}
        return item
    if stable(report) != stable(expected):
        raise ValueError("Step 21 replay mismatch")


def write_report(folder, report):
    template = (ROOT/"tools/replicate_report.html").read_text(encoding="utf-8")
    records = {}
    for name, batch in report["batches"].items():
        a, b = load_rows(folder, name, batch["runs"], report["full"])
        summary = analyze(a, b, report["full"] and name=="fresh")
        if any(batch[k] != value for k,value in summary.items()):
            raise ValueError("Inconsistent paired results")
        def record(x):
            return [int(x["winner"]==0), x["first_peace_muster"], x["opportunity"],
                    x["first_out"], x["opening"], x["first_multi"], x["fallen50"], x["ceded50"]]
        records[name] = [[record(x), record(y)] for x,y in zip(a,b,strict=True)]
        del a,b
    old = json.loads((ROOT/"research/step-20.json").read_text(encoding="utf-8"))
    previous = old["batches"]["fresh"]["contrasts"]["BA"]["win"]
    payload = json.dumps(dict(**report, records=records, previous=previous),
                         separators=(",",":")).replace("<", r"\u003c")
    (folder/"report.html").write_text(template.replace("__DATA__",payload), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--full", action="store_true")
    mode.add_argument("--replay", action="store_true")
    parser.add_argument("--threads", type=int, default=1)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if not 1 <= args.threads <= 64:
        parser.error("Choose 1..64 threads")
    full = args.full or args.replay
    name = "replicate-replay" if args.replay else "replicate-main" if full else "replicate"
    folder = args.out or ROOT/"out"/name
    report = summarize(folder, run(folder, args.threads, full), args.threads, full)
    if args.replay:
        check_replay(report)
        print("All four CSVs, paired estimates, blocks and decision match")
    else:
        write_report(folder, report)
        print(folder/"report.html")


if __name__ == "__main__":
    main()
