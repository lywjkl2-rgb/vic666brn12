"""Step 25: verify an independent visitor race with a zero-tourism control."""
import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
from statistics import mean

import campaign
import culture
import declare
import mobilize
import once
import replicate
import timing
from lab import PROFILE, ROOT, check_profile

FULL = {"anchor": culture.FULL["anchor"], "fresh": (4100000, 10000)}
QUICK = {"anchor": (4050000, 25), "fresh": (4050100, 25)}
SNAP = ("culture100","writing100","artifacts100","coast100","met100",
        "domestic100","foreign100","target100")
N = 8
RESIDENT, VISITOR = 50, N*100
EXTRA = SNAP + tuple(k for i in range(N) for k in (
    *(f"{a}{i}" for a in ("alive","earned","domestic","foreign","target","met","legacy_projects")),
    *(f"pressure{i}_{j}" for j in range(N))))
MODES = {"legacy":"follow","T":"tourism","Z":"tourism-zero"}


def prepare(folder,threads,full):
    check_profile(json.loads(PROFILE.read_text(encoding="utf-8")))
    folder.mkdir(parents=True,exist_ok=True)
    old=json.loads((ROOT/"research/step-24.json").read_text(encoding="utf-8"))
    runs={}
    for name,(seed,n) in (FULL if full else QUICK).items():
        runs[name]={}
        for arm,command in MODES.items():
            if arm=="legacy" and name!="anchor":
                continue
            rows,sec,raw=mobilize.simulate(seed,n,"4",threads,mobilize.FIXED["4"],command,
                culture.BASE+(() if arm=="legacy" else EXTRA),plan=replicate.plans()["B"],
                declaration=declare.FIXED["B"])
            for r in rows:
                once.check(r,"B")
            stats=campaign.aggregate(rows,sec,raw)
            if arm=="legacy" and full:
                if stats["csv_sha256"]!=old["batches"]["anchor"]["runs"]["off"]["csv_sha256"]:
                    raise ValueError("Step 24 baseline regression")
            runs[name][arm]=dict(stats,seed=seed)
            (folder/f"{name}_{arm}.csv").write_bytes(raw.encode())
            print(name,arm,n,"games completed",flush=True)
            del rows,raw
    timing.save(folder/"runs.json",runs)
    return runs


def verify(r,arm,*,reach_from=0):
    def require(ok):
        if not ok:
            raise ValueError(f"Inconsistent tourism in {arm} on {r['seed']}")
    alive={i for i in range(N) if r[f"alive{i}"]}
    require((0 in alive)==bool(r["survived"]) and r["culture"]==r["earned0"])
    require(not r["festivals"] and not any(r[f"legacy_projects{i}"] for i in range(N)))
    visitors=[0]*N
    away=[0]*N
    for i in range(N):
        mask=r[f"met{i}"]
        require(0<=mask<2**N and not mask & (1<<i))
        for j in range(N):
            value=r[f"pressure{i}_{j}"]
            extra=0<reach_from<=r["turn"] and (i==0)!=(j==0)
            require(value>=0 and (not value or mask & (1<<j) or extra))
            require(bool(mask & (1<<j))==bool(r[f"met{j}"] & (1<<i)))
            if i==0 and arm=="Z":
                require(value==0)
            if i in alive and j in alive:
                visitors[i]+=value//VISITOR
                away[j]+=value//VISITOR
    residents=[max(0,r[f"earned{i}"]//RESIDENT-away[i]) if i in alive else 0 for i in range(N)]
    qualified=[]
    for i in range(N):
        others=alive-{i}
        needed=1+max(residents[j] for j in others) if i in alive and others else 0
        require((r[f"domestic{i}"],r[f"foreign{i}"],r[f"target{i}"])==
                (residents[i],visitors[i],needed))
        if needed and visitors[i]>=needed:
            qualified.append(i)
    if r["reason"]=="culture":
        require(qualified==[r["winner"]])
    if qualified:
        require(r["reason"]=="draw" or qualified==[r["winner"]])
    if 0 in qualified:
        require(r["player_finished"])
    if r["turn"]<100 or 0<r["eliminated"]<=100:
        require(not any(r[k] for k in SNAP))
    else:
        require(0<r["culture100"]<=r["culture"] and 0<=r["met100"]<N)
        require(all(r[k]>=0 for k in SNAP))
        require(arm!="Z" or not r["foreign100"])
    return qualified


def read(folder,name,arm,stats,*,extra=()):
    raw=(folder/f"{name}_{arm}.csv").read_bytes()
    if hashlib.sha256(raw).hexdigest()!=stats["csv_sha256"]:
        raise ValueError("CSV digest mismatch")
    with (folder/f"{name}_{arm}.csv").open(encoding="utf-8") as f:
        reader=csv.DictReader(f)
        if tuple(reader.fieldnames)!=campaign.COLUMNS+campaign.EXTRA+mobilize.EXTRA+culture.BASE+EXTRA+extra:
            raise ValueError("Unexpected columns")
        for i,row in enumerate(reader):
            if int(row["seed"])!=stats["seed"]+i:
                raise ValueError("Unexpected map order")
            yield {k:(v if k=="reason" else int(v)) for k,v in row.items()}


def average(rows,keys):
    return {k:round(mean(r[k] for r in rows),5) if rows else None for k in keys}


def analyze(rows,arm,*,reach_from=0):
    qualified=[verify(r,arm,reach_from=reach_from) for r in rows]
    at100=[r for r in rows if r["culture100"]]
    end=[r for r in rows if r["alive0"] and r["target0"]]
    nearest=max(end,key=lambda r:r["foreign0"]/r["target0"],default=None)
    return dict(n=len(rows),endings=dict(Counter(culture.outcome(r) for r in rows)),
                eligible=sum(0 in q for q in qualified),any_eligible=sum(bool(q) for q in qualified),
                own_culture=sum(r["winner"]==0 and r["reason"]=="culture" for r in rows),
                eliminated=sum(bool(r["eliminated"]) for r in rows),
                n100=len(at100),at100=average(at100,SNAP),
                active100=[sum(r[k]>0 for r in at100) for k in SNAP[1:4]],
                contacts100=[sum(r["met100"]==i for r in at100) for i in range(N)],
                survivors=len(end),end=average(end,("culture","domestic0","foreign0","target0")),
                at_least_2500=sum(r["culture"]>=2500 for r in rows),
                positive=sum(r["foreign0"]>0 for r in rows),
                contacts_end=[sum(r["met0"].bit_count()==i for r in end) for i in range(N)],
                closest=nearest["seed"] if nearest else None)


def paired(t,z):
    common=same_end=0
    for a,b in zip(t,z,strict=True):
        if a["seed"]!=b["seed"] or any(a[k]!=b[k] for k in SNAP[:5]):
            raise ValueError("Pre-victory inputs diverged")
        common+=bool(a["culture100"])
        if a["turn"]==b["turn"]:
            same_end+=1
            for k in a:
                if k in ("reason","winner","player_finished") or k.startswith(("domestic","foreign","target","pressure0_")):
                    continue
                if a[k]!=b[k]:
                    raise ValueError(f"Unexpected control difference in {k}")
    return dict(common100=common,same_end=same_end)


def record(r):
    return [r[k] for k in ("turn","reason","winner","eliminated","culture","domestic0","foreign0",
                            "target0",*SNAP,"met0")]+[
        [r[f"pressure0_{i}"],r[f"alive{i}"]] for i in range(1,N)]


def summarize(folder,runs,threads,full,html=True):
    batches={}
    records={}
    for name,(seed,n) in (FULL if full else QUICK).items():
        stats=runs[name]
        arms={}
        groups={}
        for k in ("T","Z"):
            rows=list(read(folder,name,k,stats[k]))
            if len(rows)!=n or stats[k]["seed"]!=seed or stats[k]["games"]!=n:
                raise ValueError("Incorrect sample")
            arms[k]=rows
            groups[k]=analyze(rows,k)
        batches[name]=dict(runs=stats,groups=groups,paired=paired(arms["T"],arms["Z"]))
        if html:
            records[name]=[record(r) for r in arms["T"]]
        print(name,groups["T"],flush=True)
    all_stats=[s for pair in runs.values() for s in pair.values()]
    report=dict(version="Frontier Lab 0.25",full=full,threads=threads,batches=batches,
                baseline=json.loads((ROOT/"research/step-20-policy.json").read_text(encoding="utf-8")),
                resident=RESIDENT,visitor=VISITOR,games=sum(s["games"] for s in all_stats),
                engine_seconds=sum(s["engine_seconds"] for s in all_stats))
    timing.save(folder/"summary.json",report)
    if html:
        payload=json.dumps(dict(**report,records=records),separators=(",",":")).replace("<",r"\u003c")
        template=(ROOT/"tools/tourism_report.html").read_text(encoding="utf-8")
        (folder/"report.html").write_text(template.replace("__DATA__",payload),encoding="utf-8")
    return report


def replay(report):
    ref=json.loads((ROOT/"research/step-25.json").read_text(encoding="utf-8"))
    def stable(obj):
        if isinstance(obj,dict):
            return {k:stable(v) for k,v in obj.items()
                    if k not in ("threads","engine_seconds","games_per_second")}
        return obj
    if stable(report)!=stable(ref):
        raise ValueError("Step 25 replay mismatch")
    print("All five CSVs and tourism summaries match")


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
    folder=args.out or ROOT/"out"/("tourism-replay" if args.replay else "tourism-main" if full else "tourism")
    report=summarize(folder,prepare(folder,args.threads,full),args.threads,full,not args.replay)
    if args.replay:
        replay(report)
    else:
        print(folder/"report.html")


if __name__=="__main__":
    main()
