"""Step 31: isolate observed era counts from other changes to Great Writers."""
import argparse
import hashlib
import json
from pathlib import Path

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
import writers
from lab import PROFILE, ROOT, check_profile

FULL={"anchor":writers.FULL["anchor"],"fresh":(4700000,10000)}
QUICK={"anchor":(4650000,25),"fresh":(4650100,25)}
ERAS="CLASSICAL MEDIEVAL RENAISSANCE INDUSTRIAL MODERN ATOMIC INFORMATION".split()


def compare(data):
    ref=json.loads((ROOT/"research/step-30-rules.json").read_text(encoding="utf-8"))
    if data["source"]!="gameplay_cache":
        raise ValueError("Expected gameplay cache")
    def counts(r):
        values=[r["candidates"]["ERA_"+k] for k in ERAS]
        if len(r["candidates"])!=7 or any(type(v)!=int or not 0<=v<=100 for v in values):
            raise ValueError("Invalid roster")
        if r["works_per_writer"]!={"2":sum(values)} or sum(r["tourism_column"].values())!=sum(values)*2:
            raise ValueError("Check work counts")
        return values
    return dict(W=counts(ref),D=counts(data),tourism={k:data["tourism_column"].get(k,0) for k in ("2","4")},
                matches={k:ref[k]==data[k] for k in ("online","base_cost","slots","points")})


def prepare(folder,threads,full):
    check_profile(json.loads(PROFILE.read_text(encoding="utf-8")))
    folder.mkdir(parents=True,exist_ok=True)
    old=json.loads((ROOT/"research/step-30.json").read_text(encoding="utf-8"))
    rules=json.loads((ROOT/"research/step-31-comparison.json").read_text(encoding="utf-8"))
    runs={}
    for name,(seed,n) in (FULL if full else QUICK).items():
        runs[name]={}
        for key in ("W","D"):
            command="writer-pool-"+",".join(map(str,rules[key]))
            rows,sec,raw=mobilize.simulate(seed,n,"4",threads,mobilize.FIXED["4"],command,
                culture.BASE+tourism.EXTRA+writers.COLUMNS+("writer_second",),
                plan=replicate.plans()["B"],declaration=declare.FIXED["B"])
            for r in rows:
                once.check(r,"B")
                voyage.check(r,"S")
                trade.check(r,"P")
                sources.check(r)
            stats=campaign.aggregate(rows,sec,raw)
            if key=="W" and name=="anchor" and full:
                common="".join(line.rsplit(",",1)[0]+"\n" for line in raw.splitlines())
                stats["common_sha256"]=hashlib.sha256(common.encode()).hexdigest()
                if stats["common_sha256"]!=old["batches"]["anchor"]["runs"]["W"]["csv_sha256"]:
                    raise ValueError("Step 30 regression")
            runs[name][key]=dict(stats,seed=seed)
            (folder/f"{name}_{key}.csv").write_bytes(raw.encode())
            print(name,key,n,stats["win"],stats["global_endings"],sec,flush=True)
            del rows,raw
    timing.save(folder/"runs.json",runs)
    return runs


def describe(rows,limit):
    group=writers.describe(rows,"W",limit)
    for r in rows:
        t=r["writer_second"]
        if bool(t)!=(r["writer_hired"]>=2) or (t and not r["writer_first"]<t<=r["turn"]):
            raise ValueError("Invalid second recruitment")
    group["second"]=culture.distribution([r["writer_second"] for r in rows if r["writer_second"]])
    return group


def summarize(folder,runs,threads,full,html=True):
    rules=json.loads((ROOT/"research/step-31-comparison.json").read_text(encoding="utf-8"))
    batches={}
    records={}
    for name,(seed,n) in (FULL if full else QUICK).items():
        stats=runs[name]
        groups={}
        arms={}
        for key in ("W","D"):
            s=stats[key]
            rows=list(tourism.read(folder,name,key,s,extra=writers.COLUMNS+("writer_second",)))
            if len(rows)!=n or s["seed"]!=seed or s["games"]!=n:
                raise ValueError("Invalid roster schedule")
            for r in rows:
                tourism.verify(r,key)
            groups[key]=describe(rows,sum(rules[key]))
            arms[key]=rows
        result=writers.paired(arms["W"],arms["D"])
        result["same_first"]=sum(a["writer_first"]==b["writer_first"] for a,b in zip(arms["W"],arms["D"]))
        result["earlier_second"]=sum(0<b["writer_second"]<a["writer_second"] for a,b in zip(arms["W"],arms["D"]))
        batches[name]=dict(runs=stats,groups=groups,paired=result)
        if html:
            records[name]=[[[r[k] for k in ("first_writing","writer_first","writer_hired","writer_waiting",
                "books","book_slots","produced_writing","foreign0","target0","turn","writer_second")] for r in pair]
                for pair in zip(arms["W"],arms["D"])]
        print(name,result,flush=True)
        del rows,arms
    all_stats=[s for batch in runs.values() for s in batch.values()]
    report=dict(version="Frontier Lab 0.31",rules=rules,full=full,threads=threads,batches=batches,
                baseline=json.loads((ROOT/"research/step-20-policy.json").read_text(encoding="utf-8")),
                games=sum(s["games"] for s in all_stats),engine_seconds=sum(s["engine_seconds"] for s in all_stats))
    timing.save(folder/"summary.json",report)
    if html:
        payload=json.dumps(dict(**report,records=records),separators=(",",":")).replace("<",r"\u003c")
        template=(ROOT/"tools/roster_report.html").read_text(encoding="utf-8")
        (folder/"report.html").write_text(template.replace("__DATA__",payload),encoding="utf-8")
    return report


def replay(report):
    ref=json.loads((ROOT/"research/step-31.json").read_text(encoding="utf-8"))
    def stable(obj):
        if isinstance(obj,dict):
            return {k:stable(v) for k,v in obj.items()
                    if k not in ("threads","engine_seconds","games_per_second")}
        return obj
    if stable(report)!=stable(ref):
        raise ValueError("Step 31 replay mismatch")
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
    folder=args.out or ROOT/"out"/("roster-replay" if args.replay else "roster-main" if full else "roster")
    report=summarize(folder,prepare(folder,args.threads,full),args.threads,full,not args.replay)
    if args.replay:
        replay(report)
    else:
        print(folder/"report.html")


if __name__=="__main__":
    main()
