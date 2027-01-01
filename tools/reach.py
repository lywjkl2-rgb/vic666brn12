"""Step 26. Change bilateral tourism reach without creating real contacts."""
import argparse
import json
from pathlib import Path
import statistics

import campaign
import culture
import declare
import mobilize
import once
import replicate
import timing
import tourism
from lab import PROFILE, ROOT, check_profile

FULL = {"anchor":tourism.FULL["anchor"], "fresh":(4200000,10000)}
QUICK = {"anchor":(4150000,25), "fresh":(4150100,25)}
START = {"T":0, "R75":75, "R100":100, "R1":1}


def prepare(folder,threads,full):
    check_profile(json.loads(PROFILE.read_text(encoding="utf-8")))
    folder.mkdir(parents=True,exist_ok=True)
    old=json.loads((ROOT/"research/step-25.json").read_text(encoding="utf-8"))
    runs={}
    for name,(seed,n) in (FULL if full else QUICK).items():
        runs[name]={}
        for key,start in START.items():
            command=f"reach-{start}" if start else "tourism"
            rows,sec,raw=mobilize.simulate(seed,n,"4",threads,mobilize.FIXED["4"],command,
                culture.BASE+tourism.EXTRA,plan=replicate.plans()["B"],declaration=declare.FIXED["B"])
            for r in rows:
                once.check(r,"B")
            stats=campaign.aggregate(rows,sec,raw)
            if full and name=="anchor" and key=="T":
                if stats["csv_sha256"]!=old["batches"]["anchor"]["runs"]["T"]["csv_sha256"]:
                    raise ValueError("Step 25 T regression")
            runs[name][key]=dict(stats,seed=seed)
            (folder/f"{name}_{key}.csv").write_bytes(raw.encode())
            print(name,key,n,stats["win"],stats["global_endings"],flush=True)
            del rows,raw
    timing.save(folder/"runs.json",runs)
    return runs


def measure(r,at100=False):
    """Return the map's own ratio, with no clipping at 100%."""
    v,g,d=("foreign100","target100","domestic100") if at100 else ("foreign0","target0","domestic0")
    if not r[g]:
        return None
    return (r[v],r[g],r[d],max(0,r[g]-r[v]),100*r[v]/r[g])


METRICS=("visitors","target","domestic","shortfall","percent")


def means(values):
    return {k:round(statistics.mean(row[i] for row in values),6) if values else None
            for i,k in enumerate(METRICS)}


def contrast(pairs):
    left=[x for x,y in pairs if x and y]
    right=[y for x,y in pairs if x and y]
    delta=[tuple(b-a for a,b in zip(x,y)) for x,y in zip(left,right)]
    diffs=[d[-1] for d in delta]
    ci=None
    if len(diffs)>1:
        half=1.96*statistics.stdev(diffs)/len(diffs)**0.5
        ci=[round(statistics.mean(diffs)+sign*half,6) for sign in (-1,1)]
    return dict(n=len(left),baseline=means(left),expanded=means(right),difference=means(delta),
                ci95=ci,higher=sum(d>0 for d in diffs),lower=sum(d<0 for d in diffs))


def check_pair(a,b,start):
    if a["seed"]!=b["seed"]:
        raise ValueError("Map order mismatch")
    if min(a["turn"],b["turn"])<start and a!=b:
        raise ValueError("Difference before onset")
    if min(a["turn"],b["turn"])>=100:
        for k in tourism.SNAP if start>100 else tourism.SNAP[:5]:
            if a[k]!=b[k]:
                raise ValueError(f"Turn 100 difference in {k}")
    if a["turn"]!=b["turn"]:
        return
    for k in a:
        if k in ("reason","winner","player_finished") or k.startswith(("domestic","foreign","target")):
            continue
        if k.startswith("pressure") and (k.startswith("pressure0_") or k.endswith("_0")):
            if b[k]<a[k]:
                raise ValueError("Reduced traffic for an expanded route")
            continue
        if a[k]!=b[k]:
            raise ValueError(f"State diverged on {a['seed']} in {k}")


def compare(base,rows,start):
    for a,b in zip(base,rows,strict=True):
        check_pair(a,b,start)
    same=[(measure(a),measure(b)) for a,b in zip(base,rows) if a["turn"]==b["turn"]]
    return dict(end=contrast([(measure(a),measure(b)) for a,b in zip(base,rows)]),
                at100=contrast([(measure(a,True),measure(b,True)) for a,b in zip(base,rows)]),
                same_turn=contrast(same),changed_turn=len(rows)-len(same),
                wins=campaign.paired([(a["seed"],a["winner"]==0) for a in rows],
                                     [(a["seed"],a["winner"]==0) for a in base]))


def record(r):
    return [r[k] for k in ("turn","reason","winner","eliminated","foreign0","target0","domestic0",
                            "foreign100","target100")]+[r["met0"].bit_count()]


def summarize(folder,runs,threads,full,html=True):
    batches={}
    records={}
    for name,(seed,n) in (FULL if full else QUICK).items():
        stats=runs[name]
        groups={}
        comparisons={}
        records[name]={}
        if set(stats)!=set(START):
            raise ValueError("Incomplete set of conditions")
        for key,start in START.items():
            rows=list(tourism.read(folder,name,key,stats[key]))
            if len(rows)!=n or stats[key]["seed"]!=seed or stats[key]["games"]!=n:
                raise ValueError("Incorrect schedule")
            g=groups[key]=tourism.analyze(rows,key,reach_from=start)
            g["successes"]=[r["seed"] for r in rows if r["target0"] and r["foreign0"]>=r["target0"]]
            if key=="T":
                base=rows
            else:
                comparisons[key]=compare(base,rows,start)
            if html:
                records[name][key]=[record(r) for r in rows]
            del rows
        batches[name]=dict(runs=stats,groups=groups,comparisons=comparisons)
        print(name,"R75 vs T",comparisons["R75"]["end"],flush=True)
        del base
    all_stats=[s for pair in runs.values() for s in pair.values()]
    report=dict(version="Frontier Lab 0.26",full=full,threads=threads,batches=batches,start=START,
                baseline=json.loads((ROOT/"research/step-20-policy.json").read_text(encoding="utf-8")),
                resident=tourism.RESIDENT,visitor=tourism.VISITOR,games=sum(s["games"] for s in all_stats),
                engine_seconds=sum(s["engine_seconds"] for s in all_stats))
    timing.save(folder/"summary.json",report)
    if html:
        write_report(folder,report,records)
    return report


def write_report(folder,report,records):
    payload=json.dumps(dict(**report,records=records),separators=(",",":")).replace("<",r"\u003c")
    template=(ROOT/"tools/reach_report.html").read_text(encoding="utf-8")
    (folder/"report.html").write_text(template.replace("__DATA__",payload),encoding="utf-8")


def replay(report):
    ref=json.loads((ROOT/"research/step-26.json").read_text(encoding="utf-8"))
    def stable(obj):
        if isinstance(obj,dict):
            return {k:stable(v) for k,v in obj.items()
                    if k not in ("threads","engine_seconds","games_per_second")}
        return obj
    if stable(report)!=stable(ref):
        raise ValueError("Step 26 replay mismatch")
    print("All eight CSVs, outcomes and paired comparisons match")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    modes=parser.add_mutually_exclusive_group()
    modes.add_argument("--full",action="store_true")
    modes.add_argument("--replay",action="store_true")
    parser.add_argument("--threads",type=int,default=1)
    parser.add_argument("--out",type=Path)
    args=parser.parse_args()
    if not 1<=args.threads<=64:
        parser.error("Choose 1..64 threads")
    full=args.full or args.replay
    folder=args.out or ROOT/"out"/("reach-replay" if args.replay else "reach-main" if full else "reach")
    report=summarize(folder,prepare(folder,args.threads,full),args.threads,full,not args.replay)
    if args.replay:
        replay(report)
    else:
        print(folder/"report.html")


if __name__=="__main__":
    main()
