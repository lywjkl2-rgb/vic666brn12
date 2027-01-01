"""Matched 2x2 trial for peacetime recruitment and declaration thresholds."""
import argparse
from dataclasses import replace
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
import outbreak
import timing
from lab import PROFILE, ROOT, check_profile

BATCHES = {"anchor": (2100000, 2000), "fresh": (3400000, 20000)}
QUICK = {"anchor": (3350000, 25), "fresh": (3350100, 25)}
ARMS = {"A": (4,4), "B": (4,5), "C": (5,4), "D": (5,5)}
EXTRA = ("opportunity", "ready_army", "ready_wars", "ready_supply", "ready_range",
         "first_out_towns", "opening_army")
PAIRS = ("BA", "DC", "CA", "DB", "DA")


def check(r, declare):
    outbreak.check(r)
    t, u, army = r["opportunity"], r["first_out_towns"], r["opening_army"]
    if not (bool(u)==bool(r["first_out"]) and (not u or u>=declare)
            and 0<=army<=3 and (r["opening"] or not army)
            and (not r["own"] or army>0)):
        raise ValueError(f"Invalid first declaration at {r['seed']}")
    if t:
        if not (0 < r["first_four"] < t <= r["turn"] and 1<=r["ready_army"]<=3
                and 0<=r["ready_wars"]<=7 and r["ready_supply"]>=0 and 1<=r["ready_range"]<=18
                and (declare==5 or 0<r["first_out"]<=t)
                and (declare==4 or r["first_out"]!=t)):
            raise ValueError(f"Invalid four-city opportunity at {r['seed']}")
    elif any(r[k] for k in EXTRA[1:5]) or u==4:
        raise ValueError("Missing opportunity")


def run(folder, name, key, threads, full):
    seed, n = (BATCHES if full else QUICK)[name]
    train,declare = ARMS[key]
    # As in Step 19, both start at 4. A constant choice sets recruit_at
    # permanently when the two thresholds would first produce different orders.
    plan = replace(arena.load_plans()["53"], declare_at=declare)
    rows, seconds, raw = mobilize.simulate(seed,n,str(train),threads,mobilize.FIXED[str(train)],
                                          "gates", outbreak.EXTRA+EXTRA, plan=plan)
    for r in rows:
        check(r,declare)
    stats = campaign.aggregate(rows, seconds, raw)
    stats.update(seed=seed, recruit_at=train, declare_at=declare, **outbreak.describe(rows))
    if name=="anchor" and full and declare==4:
        prev = json.loads((ROOT/"research/step-19.json").read_text(encoding="utf-8"))
        common = "".join(line.rsplit(",",len(EXTRA))[0]+"\n" for line in raw.splitlines())
        digest = hashlib.sha256(common.encode()).hexdigest()
        if digest != prev["batches"]["anchor"]["runs"][str(train)]["csv_sha256"]:
            raise ValueError("Step 19 regression")
        stats["common19_sha256"] = digest
    (folder/f"{name}_{key}.csv").write_bytes(raw.encode())
    print(name,key,stats["win"],stats["early"],stats["losses"],stats["kinds"],flush=True)
    return rows,stats


def describe(rows):
    other = [r for r in rows if outbreak.kind(r)=="other"]
    return dict(opportunities=sum(bool(r["opportunity"]) for r in rows),
                ready50=sum(outbreak.early(r["opportunity"]) for r in rows),
                ready_at_war=sum(r["ready_wars"]>0 for r in rows),
                trained50=sum(outbreak.early(r["first_peace_muster"]) for r in rows),
                armed=sum(r["opening_army"]>0 for r in other),
                cities50=statistics.mean(r["cities50"] for r in rows),
                ceded50=sum(r["ceded50"] for r in rows))


def audit(data):
    for key,rows in data.items():
        train,declare = ARMS[key]
        for r in rows:
            check(r,declare)
            if r["threshold"] not in (0,train):
                raise ValueError("Wrong training threshold")
    for a,b in ("AC","BD"):
        mobilize.paired(data[a], data[b])
    for a,b in ("AB","CD"):
        audit_declarations(data[a], data[b])


def audit_declarations(early, late):
    for x,y in zip(early,late,strict=True):
        if x["seed"]!=y["seed"] or any(x[k]!=y[k] for k in EXTRA[:5]):
            raise ValueError("Unmatched declaration decision")
        if not x["opportunity"] and x!=y:
            raise ValueError("Diverged without a declaration opportunity")
        if x["opportunity"]>50 and any(x[k]!=y[k] for k in
                ("fallen50","cities50","ceded50","starts50","sent50","received50")):
            raise ValueError("Early state changed before the decision")


def estimate(delta, binary=False):
    pos,neg = sum(x>0 for x in delta),sum(x<0 for x in delta)
    result = dict(mean=statistics.mean(delta),
                  half95=1.96*statistics.stdev(delta)/math.sqrt(len(delta)),
                  positive=pos,negative=neg)
    if binary:
        result["p"] = str(outbreak.exact_probability(pos,neg))
    return result


def contrasts(data):
    result = {pair:{} for pair in (*PAIRS,"interaction")}
    for metric, fn in (("win",lambda r: r["winner"]==0),
                       ("war",lambda r: outbreak.early(r["opening"])),
                       ("loss",lambda r: r["fallen50"])):
        values = {k:list(map(fn, data[k])) for k in ARMS}
        for pair in PAIRS:
            a,b = pair
            delta = [x-y for x,y in zip(values[a],values[b],strict=True)]
            result[pair][metric] = estimate(delta,metric!="loss")
        # Compute the difference of differences per map before estimating its error.
        delta = [(d-c)-(b-a) for a,b,c,d in zip(*(values[k] for k in "ABCD"),strict=True)]
        result["interaction"][metric] = estimate(delta)
    return result


def openings(data):
    # Identify changes of composition when comparing first wars retrospectively.
    result = {}
    for base,late in ("AB","CD"):
        rows = list(zip(data[base],data[late],strict=True))
        common = [(x,y) for x,y in rows if outbreak.kind(x)==outbreak.kind(y)=="other"]
        result[late+base] = dict(
            common=len(common), armed_base=sum(x["opening_army"]>0 for x,y in common),
            armed_late=sum(y["opening_army"]>0 for x,y in common),
            new_armed=sum(y["opening_army"]>0 and outbreak.kind(y)=="other" and
                          outbreak.kind(x)!="other" for x,y in rows),
            same_first=sum(x["opening"]==y["opening"] and outbreak.kind(x,200)==outbreak.kind(y,200)
                           for x,y in rows),
            already_fighting50=sum(outbreak.early(x["opportunity"]) and x["ready_wars"]>0
                                   for x,y in rows),
            added_fronts=sum(x["ready_wars"]>0 and outbreak.early(x["opportunity"])
                             and not outbreak.early(y["first_multi"]) and outbreak.early(x["first_multi"])
                             for x,y in rows))
    return result


def decision(comparisons):
    win = comparisons["BA"]["win"]
    return "B" if win["mean"]>0 and Decimal(win["p"])<Decimal("0.05") else "A"


def chosen_policy(report):
    if not report["full"] or report["selected"]!=decision(report["batches"]["fresh"]["contrasts"]):
        raise ValueError("Only a completed trial can set the baseline")
    key = report["selected"]
    train,declare = ARMS[key]
    return dict(source="step-20", arm=key,
                plan=report["opening"] | dict(recruit_at=train,declare_at=declare),
                **{k:report[k] for k in ("bonus","societies","truces","rotation","limit",
                                         "priority","joint","culture_pct")})


def load_baseline():
    """Return the accepted plan for future experiments, preserving historical 53."""
    folder = ROOT/"research"
    policy = json.loads((folder/"step-20-policy.json").read_text(encoding="utf-8"))
    trial = json.loads((folder/"step-20.json").read_text(encoding="utf-8"))
    if policy!=chosen_policy(trial):
        raise ValueError("Unexpected baseline")
    return arena.Plan(**policy["plan"])


def load_rows(folder,name,runs,full):
    seed,n = (BATCHES if full else QUICK)[name]
    rows = {}
    for k,(train,declare) in ARMS.items():
        r = runs[k]
        if (r["seed"],r["games"],r["recruit_at"],r["declare_at"])!=(seed,n,train,declare):
            raise ValueError("Unexpected trial schedule")
        rows[k] = first.read(folder,name,k,r)
        if sum(x["winner"]==0 for x in rows[k])!=r["win"] or any(
                r[field]!=v for field,v in outbreak.describe(rows[k]).items()):
            raise ValueError("Totals differ from raw results")
    audit(rows)
    return rows


def summarize(folder, raw_runs, threads, full):
    batches = {}
    for name in BATCHES:
        runs = raw_runs[name]
        data = load_rows(folder,name,runs,full)
        for k in ARMS:
            runs[k].update(describe(data[k]))
        batches[name] = dict(runs=runs, contrasts=contrasts(data), openings=openings(data))
        del data
    stats = [r for b in batches.values() for r in b["runs"].values()]
    report = dict(version="Frontier Lab 0.20", threads=threads, full=full, batches=batches,
                  maps=sum(r["games"] for r in stats)//4, games=sum(r["games"] for r in stats),
                  engine_seconds=sum(r["engine_seconds"] for r in stats),
                  selected=decision(batches["fresh"]["contrasts"]) if full else None,
                  primary="BA", cutoff=.05, opening=vars(arena.load_plans()["53"]),
                  bonus=0, societies=True, truces=True, rotation=0, limit=200,
                  priority=[16,60], joint="all", culture_pct=100)
    if full:
        timing.save(folder/"policy.json",chosen_policy(report))
    timing.save(folder/"summary.json",report)
    return report


def evaluate(folder,threads,full,replay=False):
    check_profile(json.loads(PROFILE.read_text(encoding="utf-8")))
    folder.mkdir(exist_ok=True,parents=True)
    raw_runs = {}
    for name in BATCHES:
        raw_runs[name] = {}
        for k in "ACBD":
            rows,raw_runs[name][k] = run(folder,name,k,threads,full)
            del rows
    report = summarize(folder,raw_runs,threads,full)
    if replay:
        ref = json.loads((ROOT/"research/step-20.json").read_text(encoding="utf-8"))
        for name,b in report["batches"].items():
            old = ref["batches"][name]
            if b["contrasts"]!=old["contrasts"] or b["openings"]!=old["openings"] or any(b["runs"][k]["csv_sha256"]!=
                    old["runs"][k]["csv_sha256"] for k in ARMS):
                raise ValueError("Trial replay mismatch")
        if chosen_policy(report)!=chosen_policy(ref) or vars(load_baseline())!=chosen_policy(report)["plan"]:
            raise ValueError("Decision mismatch")
    return report


def write_report(folder):
    report = json.loads((folder/"summary.json").read_text(encoding="utf-8"))
    for name,b in report["batches"].items():
        data = load_rows(folder,name,b["runs"],report["full"])
        if contrasts(data)!=b["contrasts"] or openings(data)!=b["openings"]:
            raise ValueError("Mismatched comparison")
        for k,rows in data.items():
            if any(b["runs"][k][field]!=v for field,v in describe(rows).items()):
                raise ValueError("Mismatched secondary data")
        def record(r):
            return [r["first_peace_muster"], r["first_out"], r["opening"],
                    outbreak.KINDS.index(outbreak.kind(r,200)), r["opening_army"],
                    r["fallen50"], int(r["winner"]==0), r["opportunity"], r["ready_wars"],
                    r["first_multi"]]
        b["records"] = [[record(row) for row in group] for group in
                        zip(*(data[k] for k in ARMS),strict=True)]
        del data
    template = (ROOT/"tools/gates_report.html").read_text(encoding="utf-8")
    payload = json.dumps(report,ensure_ascii=False,separators=(",",":")).replace("<",r"\u003c")
    (folder/"report.html").write_text(template.replace("__DATA__",payload),encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--full", action="store_true")
    mode.add_argument("--replay", action="store_true")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--threads", type=int, default=1)
    args = parser.parse_args()
    if not 1<=args.threads<=64:
        parser.error("Choose 1..64 threads")
    tag = "gates-replay" if args.replay else "gates-main" if args.full else "gates"
    folder = args.out or ROOT/"out"/tag
    evaluate(folder,args.threads,args.full or args.replay,args.replay)
    if args.replay:
        print("All eight CSVs and paired comparisons match")
    else:
        write_report(folder)
        print(folder/"report.html")


if __name__ == "__main__":
    main()
