"""Step 24. Passive milestones for the fixed B strategy's culture path."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import statistics

import campaign
import declare
import first
import gates
import mobilize
import once
import outbreak
import replicate
import timing
from lab import PROFILE, ROOT, check_profile

FULL = {"anchor":once.FULL["anchor"], "fresh":(4000000,30000)}
QUICK = {"anchor":(3950000,25), "fresh":(3950100,25)}
TURNS = (25,50,75,100,120)
GOAL, REQUIRED = 2500, 8
MILESTONES = ("culture_goal","festival_start","festival_first","festival_fourth",
              "festival_seventh","festival_eighth")
FIELDS = ("cities","population","culture","base","people")
EXTRA = MILESTONES+("festival_active",)+tuple(f"track_{k}{t}" for t in TURNS for k in FIELDS)
BASE = outbreak.EXTRA+gates.EXTRA+declare.EXTRA+once.EXTRA
STAGES = ("below","idle","started","one_three","four_seven","finished")
OUTCOMES = ("win","opponent","shared","others_tied","timeout")


def outcome(r):
    if r["winner"]==0:
        return "win"
    if r["winner"]>0:
        return "opponent"
    if r["reason"]=="timeout":
        return "timeout"
    return "shared" if r["player_finished"] else "others_tied"


def stage(r):
    for field,label in zip((*MILESTONES[:4],MILESTONES[-1]),STAGES):
        if not r[field]:
            return label
    return "finished"


def snapshot(r,t):
    return tuple(r[f"track_{k}{t}"] for k in FIELDS)


def check(r):
    once.check(r,"B")
    turns=[r[k] for k in MILESTONES]
    end=r["eliminated"]-1 if r["eliminated"] else r["turn"]
    if any(t<0 or t>end for t in turns) or any(
            y and (not x or y<x) for x,y in zip(turns,turns[1:])):
        raise ValueError(f"Unordered culture milestones on {r['seed']}")
    if (bool(turns[0])!=(r["culture"]>=GOAL)
            or any(bool(t)!=(r["festivals"]>=n) for n,t in zip((1,4,7,REQUIRED),turns[2:]))
            or (turns[-1] and (turns[-1]!=r["turn"] or not r["player_finished"]))
            or (r["winner"]==0 and r["reason"]=="culture" and not turns[-1])
            or not 0<=r["festival_active"]<=r["cities"]
            or (r["festival_active"] and not turns[1])):
        raise ValueError(f"Inconsistent project state on {r['seed']}")
    prev=0
    for t in TURNS:
        cities,pop,culture,base,people=snapshot(r,t)
        if t>end:
            if any((cities,pop,culture,base,people)):
                raise ValueError("Observation after elimination or ending")
            continue
        if (cities<1 or pop<0 or not prev<=culture<=r["culture"] or base<t or people<0
                or culture<base+people or (culture-base-people)%4
                or (culture>=GOAL)!=bool(turns[0] and turns[0]<=t)
                or (t==50 and (cities,pop)!=(r["cities50"],r["population50"]))):
            raise ValueError(f"Bad snapshot on {r['seed']} turn {t}")
        prev=culture


def common_digest(raw):
    common="".join(line.rsplit(",",len(EXTRA))[0]+"\n" for line in raw.splitlines())
    return hashlib.sha256(common.encode()).hexdigest()


def prepare(folder,threads,full):
    check_profile(json.loads(PROFILE.read_text(encoding="utf-8")))
    folder.mkdir(parents=True,exist_ok=True)
    old=json.loads((ROOT/"research/step-23.json").read_text(encoding="utf-8"))
    runs={}
    for name,(seed,n) in (FULL if full else QUICK).items():
        pair=runs[name]={}
        for key,command in (("off","follow"),("on","culture")):
            rows,sec,raw=mobilize.simulate(seed,n,"4",threads,mobilize.FIXED["4"],command,
                     BASE+(EXTRA if key=="on" else ()),plan=replicate.plans()["B"],
                     declaration=declare.FIXED["B"])
            stats=campaign.aggregate(rows,sec,raw)
            stats["seed"]=seed
            if key=="off" and full and name=="anchor":
                if stats["csv_sha256"]!=old["batches"]["anchor"]["runs"]["B"]["csv_sha256"]:
                    raise ValueError("Step 23 regression")
            if key=="on":
                if common_digest(raw)!=pair["off"]["csv_sha256"]:
                    raise ValueError("Observer changed game results")
                for r in rows:
                    check(r)
            (folder/f"{name}_{key}.csv").write_bytes(raw.encode())
            pair[key]=stats
            print(name,key,n,"games completed",flush=True)
            del rows,raw
    timing.save(folder/"runs.json",runs)
    return runs


def distribution(values):
    if not values:
        return dict(n=0,q1=None,median=None,q3=None)
    if len(values)==1:
        q1=med=q3=values[0]
    else:
        q1,med,q3=statistics.quantiles(values,n=4,method="inclusive")
    return dict(n=len(values),q1=q1,median=med,q3=q3)


def growth(rows,t):
    samples=[snapshot(r,t) for r in rows if r["turn"]>=t and
             (not r["eliminated"] or r["eliminated"]>t)]
    result=dict(n=len(samples),ended=sum(r["turn"]<t for r in rows))
    result["eliminated"]=len(rows)-result["n"]-result["ended"]
    columns=(*FIELDS,"theatre")
    for i,k in enumerate(columns):
        values=[s[i] if k!="theatre" else s[2]-s[3]-s[4] for s in samples]
        result[k]=round(statistics.mean(values),5) if values else None
    return result


def profile(rows):
    times={k:distribution([r[k] for r in rows if r[k]]) for k in ("turn",*MILESTONES)}
    spans={}
    for a,b in zip(MILESTONES,MILESTONES[1:]):
        spans[b]=distribution([r[b]-r[a] for r in rows if r[b]])
    hist=Counter(min(REQUIRED,r["festivals"]) for r in rows)
    count=Counter(stage(r) for r in rows)
    return dict(n=len(rows),eliminated=sum(bool(r["eliminated"]) for r in rows),
                times=times,spans=spans,stages={k:count[k] for k in STAGES},
                completed=[hist[i] for i in range(REQUIRED+1)],
                active=sum(r["festival_active"]>0 for r in rows),
                active_at_seven=sum(r["festivals"]==7 and r["festival_active"]>0 for r in rows),
                active_mean=round(statistics.mean(r["festival_active"] for r in rows),5) if rows else None,
                same_turn=sum(bool(r["culture_goal"]) and r["festival_start"]==r["culture_goal"]
                              for r in rows),
                growth={str(t):growth(rows,t) for t in TURNS})


def analyze(rows):
    for r in rows:
        check(r)
    groups={"all":profile(rows)}
    for key in OUTCOMES:
        groups[key]=profile([r for r in rows if outcome(r)==key])
    for key in ("science","culture","region"):
        groups[key]=profile([r for r in rows if outcome(r)=="opponent" and r["reason"]==key])
    return groups


def read(folder,name,pair,full):
    seed,n=(FULL if full else QUICK)[name]
    if any((pair[k]["seed"],pair[k]["games"])!=(seed,n) for k in ("off","on")):
        raise ValueError("Unexpected culture schedule")
    off=(folder/f"{name}_off.csv").read_bytes()
    digest=hashlib.sha256(off).hexdigest()
    raw=(folder/f"{name}_on.csv").read_bytes().decode()
    if digest!=pair["off"]["csv_sha256"] or digest!=common_digest(raw):
        raise ValueError("Different baseline CSV")
    if full and name=="anchor":
        old=json.loads((ROOT/"research/step-23.json").read_text(encoding="utf-8"))
        if digest!=old["batches"]["anchor"]["runs"]["B"]["csv_sha256"]:
            raise ValueError("Unexpected fixed B results")
    rows=first.read(folder,name,"on",pair["on"])
    for k in ("off","on"):
        expected=campaign.aggregate(rows,pair[k]["engine_seconds"],raw if k=="on" else off.decode())
        if expected!={field:pair[k][field] for field in expected}:
            raise ValueError("Bad game totals")
    return rows


def summarize(folder,runs,threads,full):
    batches={}
    for name in FULL:
        pair=runs[name]
        groups=analyze(read(folder,name,pair,full))
        batches[name]=dict(runs=pair,groups=groups)
        print(name,groups["opponent"]["stages"],flush=True)
    stats=[r for pair in runs.values() for r in pair.values()]
    report=dict(version="Frontier Lab 0.24",full=full,threads=threads,
                baseline=json.loads((ROOT/"research/step-20-policy.json").read_text(encoding="utf-8")),
                culture_required=GOAL,required=REQUIRED,turns=list(TURNS),
                maps=sum(p["on"]["games"] for p in runs.values()),
                games=sum(r["games"] for r in stats),
                engine_seconds=sum(r["engine_seconds"] for r in stats),batches=batches)
    timing.save(folder/"summary.json",report)
    return report


def check_replay(report):
    ref=json.loads((ROOT/"research/step-24.json").read_text(encoding="utf-8"))
    def stable(item):
        if isinstance(item,dict):
            return {k:stable(v) for k,v in item.items()
                    if k not in ("threads","engine_seconds","games_per_second")}
        return item
    if stable(report)!=stable(ref):
        raise ValueError("Step 24 replay mismatch")


def write_report(folder,report):
    records={}
    for name,batch in report["batches"].items():
        rows=read(folder,name,batch["runs"],report["full"])
        if analyze(rows)!=batch["groups"]:
            raise ValueError("Unexpected milestone summary")
        records[name]=[[OUTCOMES.index(outcome(r)),r["reason"],r["turn"],r["eliminated"],
                        r["festivals"],r["festival_active"],r["culture"],
                        [r[k] for k in MILESTONES],[snapshot(r,t)[:3] for t in TURNS]] for r in rows]
        del rows
    template=(ROOT/"tools/culture_report.html").read_text(encoding="utf-8")
    payload=json.dumps(dict(**report,records=records),separators=(",",":")).replace("<",r"\u003c")
    (folder/"report.html").write_text(template.replace("__DATA__",payload),encoding="utf-8")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument("--full",action="store_true")
    mode.add_argument("--replay",action="store_true")
    parser.add_argument("--threads",type=int,default=1)
    parser.add_argument("--out",type=Path)
    args=parser.parse_args()
    if not 1<=args.threads<=64:
        parser.error("Choose 1..64 threads")
    full=args.full or args.replay
    folder=args.out or ROOT/"out"/("culture-replay" if args.replay else "culture-main" if full else "culture")
    report=summarize(folder,prepare(folder,args.threads,full),args.threads,full)
    if args.replay:
        check_replay(report)
        print("Four CSVs, outcomes, timings and snapshots match")
    else:
        write_report(folder,report)
        print(folder/"report.html")


if __name__=="__main__":
    main()
