"""Step 30: automatic books vs a shared Great Writer pool."""
import argparse
import hashlib
import json
from pathlib import Path
import statistics as st

import campaign
import culture
import declare
import mobilize
import once
import replicate
import sources
import timing
import tourism
import trade
import voyage
from lab import PROFILE, ROOT, check_profile

FULL={"anchor":sources.FULL["anchor"],"fresh":(4600000,10000)}
QUICK={"anchor":(4550000,25),"fresh":(4550100,25)}
EXTRA=("writer_first","writer_awards","writer_hired","writer_waiting","writer_points",
       "book_slots","books","all_books","all_waiting")
COLUMNS=sources.BASE+sources.EXTRA+EXTRA


def prepare(folder,threads,full):
    check_profile(json.loads(PROFILE.read_text(encoding="utf-8")))
    folder.mkdir(parents=True,exist_ok=True)
    old=json.loads((ROOT/"research/step-29.json").read_text(encoding="utf-8"))
    runs={}
    for name,(seed,n) in (FULL if full else QUICK).items():
        runs[name]={}
        for key,command in (("P","writers-auto"),("W","writers")):
            rows,sec,raw=mobilize.simulate(seed,n,"4",threads,mobilize.FIXED["4"],command,
                culture.BASE+tourism.EXTRA+COLUMNS,plan=replicate.plans()["B"],declaration=declare.FIXED["B"])
            for r in rows:
                once.check(r,"B")
                voyage.check(r,"S")
                trade.check(r,"P")
                sources.check(r)
            stats=campaign.aggregate(rows,sec,raw)
            if key=="P":
                common="".join(line.rsplit(",",len(EXTRA))[0]+"\n" for line in raw.splitlines())
                stats["common_sha256"]=hashlib.sha256(common.encode()).hexdigest()
                if full and name=="anchor" and stats["common_sha256"]!=old["batches"]["anchor"]["runs"]["log"]["csv_sha256"]:
                    raise ValueError("Step 29 regression")
            runs[name][key]=dict(stats,seed=seed)
            (folder/f"{name}_{key}.csv").write_bytes(raw.encode())
            print(name,key,n,stats["win"],stats["global_endings"],sec,flush=True)
            del rows,raw
    timing.save(folder/"runs.json",runs)
    return runs


def check(r,key,limit=25):
    first,awards,hired,waiting,points,slots,books,total,pending=(r[k] for k in EXTRA)
    if not (min(r[k] for k in EXTRA)>=0 and books<=slots and books<=total and slots%2==0
            and hired<=awards<=limit and first<=r["turn"] and bool(first)==bool(hired)
            and waiting<=2*hired and waiting<=pending):
        raise ValueError("Invalid writer accounting")
    if key=="W" and total+pending!=2*awards:
        raise ValueError("Book conservation failed")
    if key=="P" and (awards or pending or points):
        raise ValueError("Race active in baseline")


def describe(rows,key,limit=25):
    for r in rows:
        check(r,key,limit)
    slots=sum(r["book_slots"] for r in rows)
    books=sum(r["books"] for r in rows)
    return dict(flow=sources.flow(rows,"writing"),n=len(rows),first=culture.distribution([r["first_writing"] for r in rows if r["first_writing"]]),
                hire=culture.distribution([r["writer_first"] for r in rows if r["writer_first"]]),
                occupancy=round(100*books/slots,5) if slots else None,slots=slots,books=books,
                means=tourism.average(rows,("writer_awards","writer_hired","writer_waiting","books","book_slots",
                    "produced_writing","produced_artifacts","produced_coast","foreign0","target0")),
                waiting=sum(r["writer_waiting"]>0 for r in rows),
                eliminated=sum(bool(r["eliminated"]) for r in rows),
                captured_first=sum(bool(r["first_writing"]) and (not r["writer_first"] or
                    r["first_writing"]<r["writer_first"]) for r in rows) if key=="W" else 0)


def paired(a,b):
    if any(x["seed"]!=y["seed"] for x,y in zip(a,b,strict=True)):
        raise ValueError("Unpaired seeds")
    delta=[y["produced_writing"]-x["produced_writing"] for x,y in zip(a,b)]
    return dict(primary=trade.estimate(delta),higher=sum(d>0 for d in delta),lower=sum(d<0 for d in delta),
                visitors=trade.estimate([y["foreign0"]-x["foreign0"] for x,y in zip(a,b)]))


def summarize(folder,runs,threads,full,html=True):
    batches={}
    records={}
    for name,(seed,n) in (FULL if full else QUICK).items():
        stats=runs[name]
        groups={}
        arms={}
        for key in ("P","W"):
            s=stats[key]
            rows=list(tourism.read(folder,name,key,s,extra=COLUMNS))
            if len(rows)!=n or s["seed"]!=seed or s["games"]!=n:
                raise ValueError("Invalid writer schedule")
            for r in rows:
                tourism.verify(r,key)
            groups[key]=describe(rows,key)
            arms[key]=rows
        batches[name]=dict(runs=stats,groups=groups,paired=paired(arms["P"],arms["W"]))
        if html:
            records[name]=[[[r[k] for k in ("first_writing","writer_first","writer_hired","writer_waiting",
                "books","book_slots","produced_writing","foreign0","target0","turn")] for r in pair]
                for pair in zip(arms["P"],arms["W"])]
        print(name,batches[name]["paired"],flush=True)
        del rows,arms
    all_stats=[s for batch in runs.values() for s in batch.values()]
    report=dict(version="Frontier Lab 0.30",full=full,threads=threads,batches=batches,
                baseline=json.loads((ROOT/"research/step-20-policy.json").read_text(encoding="utf-8")),
                games=sum(s["games"] for s in all_stats),engine_seconds=sum(s["engine_seconds"] for s in all_stats))
    timing.save(folder/"summary.json",report)
    if html:
        payload=json.dumps(dict(**report,records=records),separators=(",",":")).replace("<",r"\u003c")
        template=(ROOT/"tools/writers_report.html").read_text(encoding="utf-8")
        (folder/"report.html").write_text(template.replace("__DATA__",payload),encoding="utf-8")
    return report


def replay(report):
    ref=json.loads((ROOT/"research/step-30.json").read_text(encoding="utf-8"))
    def stable(obj):
        if isinstance(obj,dict):
            return {k:stable(v) for k,v in obj.items()
                    if k not in ("threads","engine_seconds","games_per_second")}
        return obj
    if stable(report)!=stable(ref):
        raise ValueError("Step 30 replay mismatch")
    print("All four CSVs, outcomes and writer ledgers match")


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
    folder=args.out or ROOT/"out"/("writers-replay" if args.replay else "writers-main" if full else "writers")
    report=summarize(folder,prepare(folder,args.threads,full),args.threads,full,not args.replay)
    if args.replay:
        replay(report)
    else:
        print(folder/"report.html")


if __name__=="__main__":
    main()
