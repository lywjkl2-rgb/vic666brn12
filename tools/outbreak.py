"""Paired first-war attribution. Declaration data is for post-game analysis only."""
import argparse
from collections import Counter
from decimal import Decimal
import hashlib
import json
import math
from pathlib import Path
import statistics

import arena
import campaign
import first
import mobilize
import timing
from lab import PROFILE, ROOT, check_profile

BATCHES = {"anchor": (2100000, 2000), "fresh": (3300000, 16000)}
QUICK = {"anchor": (3250000, 25), "fresh": (3250100, 25)}
EXTRA = ("first_out", "first_in", "opening", "opponents", "own", "incoming", "reciprocal",
         "first_multi", "sent50", "received50", "failed_out50", "failed_in50", "starts50", "mutual50")
KINDS = ("none", "own", "other", "both", "multi")


def early(t):
    return 0 < t <= 50


def kind(r, limit=50):
    if not 0 < r["opening"] <= limit:
        return "none"
    if r["opponents"] > 1:
        return "multi"
    if r["reciprocal"]:
        return "both"
    return "own" if r["own"] else "other"


def check(r):
    turn, t, m = r["turn"], r["opening"], r["first_multi"]
    a,b,c,n = (r[k] for k in ("own","incoming","reciprocal","opponents"))
    if not (all(r[k] >= 0 for k in EXTRA) and t == r["first_war"] <= turn
            and n == a+b-c <= 7 and bool(n) == bool(t) and a <= 1 and c <= min(a,b)
            and (not m or 0 < t <= m <= turn) and (n > 1) == (m == t and t > 0)
            and r["starts50"] == r["sent50"]+r["received50"]-r["failed_out50"]
                -r["failed_in50"]-r["mutual50"]
            and bool(r["starts50"]) == early(t)
            and (not early(t) or (n <= r["starts50"] and c <= r["mutual50"]))
            and (not early(m) or r["starts50"] >= 2)):
        raise ValueError(f"Invalid opening on map {r['seed']}")
    for side,count,issued in (("out",a,"sent50"), ("in",b,"received50")):
        first_order = r["first_"+side]
        if not (first_order <= turn and (not count or 0 < first_order <= t)
                and early(first_order) == bool(r[issued])
                and r["mutual50"] <= r[issued]-r["failed_"+side+"50"]):
            raise ValueError(f"Invalid order count on map {r['seed']}")


def describe(rows):
    counts = Counter(kind(r) for r in rows)
    return dict(early=sum(early(r["opening"]) for r in rows),
                kinds={k:counts[k] for k in KINDS},
                ever=dict(Counter(kind(r,200) for r in rows)),
                no_war=sum(not r["opening"] for r in rows),
                multi50=sum(early(r["first_multi"]) for r in rows),
                losses=sum(r["fallen50"] for r in rows),
                own50=sum(early(r["first_out"]) for r in rows),
                other50=sum(early(r["first_in"]) for r in rows),
                totals={k:sum(r[k] for r in rows) for k in EXTRA[8:]})


def run(folder, name, key, threads, full):
    seed, n = (BATCHES if full else QUICK)[name]
    rows, seconds, raw = mobilize.simulate(seed, n, key, threads, mobilize.FIXED[key], "outbreak", EXTRA)
    for r in rows:
        check(r)
    stats = campaign.aggregate(rows, seconds, raw)
    stats.update(seed=seed, **describe(rows))
    if name == "anchor" and full:
        for step, cut in ((18,len(EXTRA)), (17,len(EXTRA)+1+len(mobilize.OBS))):
            prev = json.loads((ROOT/f"research/step-{step}.json").read_text(encoding="utf-8"))
            common = "".join(line.rsplit(",",cut)[0]+"\n" for line in raw.splitlines())
            digest = hashlib.sha256(common.encode()).hexdigest()
            if digest != prev["batches"]["anchor"]["runs"][key]["csv_sha256"]:
                raise ValueError(f"Step {step} regression")
            stats[f"common{step}_sha256"] = digest
    (folder/f"{name}_{key}.csv").write_bytes(raw.encode())
    print(name, key, stats["win"], stats["kinds"], stats["totals"], flush=True)
    return rows, stats


def exact_probability(x, y):
    # A two-sided binomial tail can be much smaller than the smallest double.
    n = x+y
    tail = sum(math.comb(n, i) for i in range(min(x,y)+1))
    return min(Decimal(1), Decimal(2*tail) / Decimal(1 << n))


def paired(a,b):
    choices = mobilize.paired(a,b)
    cells = {}
    delayed = []
    lags = []
    immediate = 0
    overlap = []
    for x,y in zip(a,b,strict=True):
        if x["obs_turn"] > 50 and any(x[k]!=y[k] for k in
                ("fallen50","cities50","starts50","sent50","received50")):
            raise ValueError("Divergence before the choice")
        if early(x["opening"]) and y["opening"] > 50:
            delayed.append(y["opening"])
            lags.append(y["opening"]-x["opening"])
        if early(x["opening"]) and not early(y["opening"]):
            immediate += (kind(x) == "own" and x["obs_army"] == 0 and x["obs_turn"] > 0
                          and x["first_peace_muster"] == x["obs_turn"] == x["opening"]-1)
        if early(x["opening"]) and early(y["opening"]):
            overlap.append(y["opening"]-x["opening"])
        cell = cells.setdefault(kind(x)+"_"+kind(y), dict(maps=0, losses4=0, losses5=0,
                                wins4=0, wins5=0, late4=0, late5=0))
        cell["maps"] += 1
        for key,r in (("4",x),("5",y)):
            cell["losses"+key] += r["fallen50"]
            cell["wins"+key] += r["winner"] == 0
            cell["late"+key] += r["opening"] > 50
    def contrast(fn):
        delta = [fn(y)-fn(x) for x,y in zip(a,b,strict=True)]
        return dict(mean=statistics.mean(delta), half95=1.96*statistics.stdev(delta)/math.sqrt(len(delta)),
                    positive=sum(x>0 for x in delta), negative=sum(x<0 for x in delta))
    war = contrast(lambda r: early(r["opening"]))
    war["p"] = str(exact_probability(war["positive"], war["negative"]))
    later = dict(immediate=immediate, lag=statistics.median(lags) if lags else None,
                 after50=len(delayed), by60=sum(t<=60 for t in delayed),
                 median=statistics.median(delayed) if delayed else None,
                 both=len(overlap), later=sum(t>0 for t in overlap), earlier=sum(t<0 for t in overlap))
    return dict(choices=len(choices), cells=cells, timing=later, war=war, losses=contrast(lambda r:r["fallen50"]),
                wins=timing.contrast(b,a))


def evaluate(folder, threads, full, replay=False):
    check_profile(json.loads(PROFILE.read_text(encoding="utf-8")))
    folder.mkdir(exist_ok=True, parents=True)
    if replay:
        ref = json.loads((ROOT/"research/step-19.json").read_text(encoding="utf-8"))
    batches = {}
    for name in BATCHES:
        a,x = run(folder, name, "4", threads, full)
        b,y = run(folder, name, "5", threads, full)
        pair = paired(a,b)
        batches[name] = dict(runs={"4":x,"5":y}, pair=pair)
        if replay:
            prev = ref["batches"][name]
            if any(prev["runs"][k]["csv_sha256"] != r["csv_sha256"]
                   for k,r in batches[name]["runs"].items()) or prev["pair"] != pair:
                raise ValueError("Replay mismatch")
        print(name, pair["war"], pair["losses"], flush=True)
        del a,b
    runs = [r for g in batches.values() for r in g["runs"].values()]
    war = batches["fresh"]["pair"]["war"]
    data = dict(version="Frontier Lab 0.19", full=full, threads=threads, batches=batches,
                maps=sum(r["games"] for r in runs)//2, games=sum(r["games"] for r in runs),
                engine_seconds=sum(r["engine_seconds"] for r in runs),
                decrease=(war["mean"] < 0 and Decimal(war["p"]) < Decimal("0.05")) if full else None,
                opening=vars(arena.load_plans()["53"]), bonus=0, societies=True, truces=True,
                rotation=0, limit=200, priority=[16,60], joint="all", culture_pct=100)
    timing.save(folder/"summary.json", data)
    return data


def write_report(folder):
    data = json.loads((folder/"summary.json").read_text(encoding="utf-8"))
    for name,group in data["batches"].items():
        seed,n = (BATCHES if data["full"] else QUICK)[name]
        rows = []
        for k,r in group["runs"].items():
            if (r["seed"],r["games"]) != (seed,n):
                raise ValueError("Unexpected seed block")
            arm = first.read(folder, name, k, r)
            for row in arm:
                check(row)
            if any(r[key]!=v for key,v in describe(arm).items()) or sum(x["winner"]==0 for x in arm)!=r["win"]:
                raise ValueError("Summary differs from raw events")
            rows.append(arm)
        if paired(*rows) != group["pair"]:
            raise ValueError("Matched results differ")
        def detail(r):
            return [KINDS.index(kind(r)), r["opening"], KINDS.index(kind(r,200)), r["first_out"],
                    r["first_in"], r["first_multi"], r["fallen50"], int(r["winner"]==0),
                    r["first_peace_muster"], r["opponents"], r["reciprocal"]]
        group["records"] = [[detail(a),detail(b)] for a,b in zip(*rows,strict=True)]
    template = (ROOT/"tools/outbreak_report.html").read_text(encoding="utf-8")
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    (folder/"report.html").write_text(template.replace("__DATA__", payload), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--full", action="store_true")
    mode.add_argument("--replay", action="store_true")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--threads", type=int, default=1)
    args = parser.parse_args()
    if not 1 <= args.threads <= 64:
        parser.error("Choose 1..64 threads")
    tag = "outbreak-replay" if args.replay else "outbreak-main" if args.full else "outbreak"
    folder = args.out or ROOT/"out"/tag
    evaluate(folder, args.threads, args.full or args.replay, args.replay)
    if args.replay:
        print("All four CSVs and paired comparisons match")
    else:
        write_report(folder)
        print(folder/"report.html")


if __name__ == "__main__":
    main()
