"""Step 27: a single home scout can embark, with normal contact-based tourism."""
import argparse
from dataclasses import astuple
import hashlib
import json
import os
from pathlib import Path
import statistics
import subprocess

import campaign
import culture
import declare
import expansion
import mobilize
import once
import reach
import replicate
import timing
import tourism
from lab import PROFILE, ROOT, check_profile

FULL = {"anchor":reach.FULL["anchor"], "fresh":(4300000,10000)}
QUICK = {"anchor":(4250000,25), "fresh":(4250100,25)}
EXTRA = ("coast_ready","ocean_ready","embark","ocean","overseas","fourth","ever100","sea_steps")
MODES = {"T":"voyage-land","S":"voyage"}


def prepare(folder,threads,full):
    check_profile(json.loads(PROFILE.read_text(encoding="utf-8")))
    folder.mkdir(parents=True,exist_ok=True)
    old=json.loads((ROOT/"research/step-26.json").read_text(encoding="utf-8"))
    runs={}
    for name,(seed,n) in (FULL if full else QUICK).items():
        runs[name]={}
        for key,command in MODES.items():
            rows,sec,raw=mobilize.simulate(seed,n,"4",threads,mobilize.FIXED["4"],command,
                culture.BASE+tourism.EXTRA+EXTRA,plan=replicate.plans()["B"],declaration=declare.FIXED["B"])
            for r in rows:
                once.check(r,"B")
            stats=campaign.aggregate(rows,sec,raw)
            if key=="T":
                common="".join(line.rsplit(",",len(EXTRA))[0]+"\n" for line in raw.splitlines())
                stats["common_sha256"]=hashlib.sha256(common.encode()).hexdigest()
                if full and name=="anchor" and stats["common_sha256"]!=old["batches"]["anchor"]["runs"]["T"]["csv_sha256"]:
                    raise ValueError("Step 26 T regression")
            runs[name][key]=dict(stats,seed=seed)
            (folder/f"{name}_{key}.csv").write_bytes(raw.encode())
            print(name,key,n,stats["win"],stats["global_endings"],
                  {k:sum(r[k]>0 for r in rows) for k in EXTRA[:6]},flush=True)
            del rows,raw
    timing.save(folder/"runs.json",runs)
    return runs


def check(r,arm):
    total=r["met0"].bit_count()
    ready,deep,embark,ocean,land,fourth,ever,steps=(r[k] for k in EXTRA)
    if (any(t<0 or t>r["turn"] for t in (ready,deep,embark,ocean,land,fourth,steps))
        or bool(ready)!=(r["knowledge"]>=180) or bool(deep)!=(r["knowledge"]>=900)
        or (deep and deep<ready) or (embark and not 0<ready<embark)
        or bool(steps)!=bool(embark) or steps>r["turn"]-embark+1
        or (ocean and not (0<deep<ocean and 0<embark<ocean))
        or (land and not 0<embark<land) or (arm=="T" and any((steps,ocean,land)))
        or bool(fourth)!=(total>=4) or not r["met100"]<=ever<=total
        or (r["turn"]<100 and ever) or
        (r["turn"]>=100 and (ever>=4)!=(0<fourth<=100))):
        raise ValueError(f"Invalid expedition on {r['seed']}")


def describe(rows,arm):
    for r in rows:
        check(r,arm)
    g=tourism.analyze(rows,arm)
    g["events"]={k:culture.distribution([r[k] for r in rows if r[k]]) for k in EXTRA[:6]}
    g["by100"]=sum(0<r["fourth"]<=100 for r in rows)
    g["landing_only"]=sum(bool(r["overseas"]) and not r["fourth"] for r in rows)
    g["fourth_only"]=sum(bool(r["fourth"]) and not r["overseas"] for r in rows)
    g["before_landing"]=sum(0<r["fourth"]<r["overseas"] for r in rows)
    g["on_landing"]=sum(0<r["fourth"]==r["overseas"] for r in rows)
    g["after_landing"]=culture.distribution([r["fourth"]-r["overseas"] for r in rows
                                             if 0<r["overseas"]<r["fourth"]])
    g["counts"]=[sum(r["met0"].bit_count()==i for r in rows) for i in range(8)]
    return g


def paired(base,sea):
    for a,b in zip(base,sea,strict=True):
        if a["seed"]!=b["seed"] or a["coast_ready"]!=b["coast_ready"]:
            raise ValueError("Pair changed before embarkation eligibility")
    def change(key):
        return campaign.paired([(r["seed"],key(r)) for r in sea],[(r["seed"],key(r)) for r in base])
    fourth=change(lambda r:bool(r["fourth"]))
    p,h=fourth["win_difference_pp"],fourth["approx_95_half_width_pp"]
    result=dict(fourth=dict(only_s=fourth["only_first"],only_t=fourth["only_second"],
                            delta_pp=p,ci95=[round(p-h,4),round(p+h,4)] if h is not None else None),
                wins=change(lambda r:r["winner"]==0))
    for at100 in (True,False):
        pairs=[(a,b) for a,b in zip(base,sea)
               if reach.measure(a,at100) and reach.measure(b,at100)]
        summary=reach.contrast([(reach.measure(a,at100),reach.measure(b,at100)) for a,b in pairs])
        def count(r):
            return r["ever100"] if at100 else r["met0"].bit_count()
        for j,label in enumerate(("baseline","expanded")):
            summary[label]["contacts"]=round(statistics.mean(count(pair[j]) for pair in pairs),6) if pairs else None
        summary["more_contacts"]=sum(count(a)<count(b) for a,b in pairs)
        summary["fewer_contacts"]=sum(count(a)>count(b) for a,b in pairs)
        result["at100" if at100 else "end"]=summary
    return result


def trace(row):
    plan=replicate.plans()["B"]
    data=expansion.policy_line(declare.FIXED["B"])+"\n"+" ".join(map(str,astuple(plan)))+"\n"
    binary=ROOT/"build"/("frontier.exe" if os.name=="nt" else "frontier")
    args=[binary,"voyage-view",str(row["seed"]),"1","1","0","0","100","60","0","3"]
    frames=json.loads(subprocess.run(args,input=data,text=True,capture_output=True,check=True).stdout)
    known={}
    first_sea=first_land=fourth=steps=0
    start=frames[0][0]%84<42
    for t,(pos,science,met,tiles) in enumerate(frames):
        known.update(tiles)
        if met>=4 and not fourth:
            fourth=t
        if pos<0:
            continue
        if known[pos]==0:
            if not t or frames[t-1][1]<180:
                raise ValueError("Premature embarkation")
            first_sea=first_sea or t
            steps+=pos!=frames[t-1][0]
        elif (pos%84<42)!=start and not first_land:
            first_land=t
    checks=(len(frames)-1,first_sea,first_land,fourth,steps,len(known),frames[-1][2])
    if checks!=(row["turn"],row["embark"],row["overseas"],row["fourth"],row["sea_steps"],
                row["seen"],row["met0"].bit_count()):
        raise ValueError("Trace does not reproduce CSV")
    return dict(seed=row["seed"],frames=frames)


def record(r):
    return [r[k] for k in ("turn","embark","ocean","overseas","fourth","ever100","foreign0","target0",
                            "eliminated","reason","winner")]+[r["met0"].bit_count()]


def summarize(folder,runs,threads,full,html=True):
    batches={}
    records={}
    for name,(seed,n) in (FULL if full else QUICK).items():
        stats=runs[name]
        arms={}
        groups={}
        records[name]={}
        for key in MODES:
            rows=list(tourism.read(folder,name,key,stats[key],extra=EXTRA))
            if len(rows)!=n or stats[key]["seed"]!=seed or stats[key]["games"]!=n:
                raise ValueError("Incorrect voyage schedule")
            groups[key]=describe(rows,key)
            arms[key]=rows
            if html:
                records[name][key]=[record(r) for r in rows]
        sea=arms["S"]
        example=next((r for r in sea if r["overseas"] and r["fourth"]),sea[0])
        sample=trace(example)
        timing.save(folder/f"{name}_trace.json",sample)
        if html:
            records[name]["trace"]=sample
        batches[name]=dict(runs=stats,groups=groups,paired=paired(arms["T"],sea),
                           example=example["seed"],trace_sha256=hashlib.sha256(
                               (folder/f"{name}_trace.json").read_bytes()).hexdigest())
        print(name,"S vs T",batches[name]["paired"]["fourth"],flush=True)
        del arms,rows,sea
    all_stats=[s for pair in runs.values() for s in pair.values()]
    report=dict(version="Frontier Lab 0.27",full=full,threads=threads,batches=batches,
                baseline=json.loads((ROOT/"research/step-20-policy.json").read_text(encoding="utf-8")),
                reach_from=0,coast=180,ocean=900,games=sum(s["games"] for s in all_stats),
                engine_seconds=sum(s["engine_seconds"] for s in all_stats))
    timing.save(folder/"summary.json",report)
    if html:
        payload=json.dumps(dict(**report,records=records),separators=(",",":")).replace("<",r"\u003c")
        template=(ROOT/"tools/voyage_report.html").read_text(encoding="utf-8")
        (folder/"report.html").write_text(template.replace("__DATA__",payload),encoding="utf-8")
    return report


def replay(report):
    ref=json.loads((ROOT/"research/step-27.json").read_text(encoding="utf-8"))
    def stable(obj):
        if isinstance(obj,dict):
            return {k:stable(v) for k,v in obj.items()
                    if k not in ("threads","engine_seconds","games_per_second")}
        return obj
    if stable(report)!=stable(ref):
        raise ValueError("Step 27 replay mismatch")
    print("All four CSVs, two traces, outcomes and paired comparisons match")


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
    folder=args.out or ROOT/"out"/("voyage-replay" if args.replay else "voyage-main" if full else "voyage")
    report=summarize(folder,prepare(folder,args.threads,full),args.threads,full,not args.replay)
    if args.replay:
        replay(report)
    else:
        print(folder/"report.html")


if __name__=="__main__":
    main()
