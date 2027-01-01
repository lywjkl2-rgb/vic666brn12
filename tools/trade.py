"""Step 28: isolate the partner-specific tourism bonus on one trade route."""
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
import reach
import replicate
import timing
import tourism
import voyage
from lab import PROFILE, ROOT, check_profile

FULL={"anchor":voyage.FULL["anchor"],"fresh":(4400000,10000)}
QUICK={"anchor":(4350000,25),"fresh":(4350100,25)}
PARTNERS=range(1,tourism.N)
EXTRA=("trade_first","trade_starts","trade_turns","trade_length")+tuple(
    f"trade_{k}{j}" for j in PARTNERS for k in ("duration","base","extra"))
MODES={"T":"voyage-land","C":"trade-control","P":"trade"}


def prepare(folder,threads,full):
    check_profile(json.loads(PROFILE.read_text(encoding="utf-8")))
    folder.mkdir(parents=True,exist_ok=True)
    old=json.loads((ROOT/"research/step-27.json").read_text(encoding="utf-8"))
    runs={}
    for name,(seed,n) in (FULL if full else QUICK).items():
        runs[name]={}
        for key,command in MODES.items():
            if key=="T" and name=="fresh":
                continue
            rows,sec,raw=mobilize.simulate(seed,n,"4",threads,mobilize.FIXED["4"],command,
                culture.BASE+tourism.EXTRA+voyage.EXTRA+(() if key=="T" else EXTRA),
                plan=replicate.plans()["B"],declaration=declare.FIXED["B"])
            for r in rows:
                once.check(r,"B")
                voyage.check(r,"T" if key=="T" else "S")
            stats=campaign.aggregate(rows,sec,raw)
            if name=="anchor" and key in ("T","C"):
                common=raw if key=="T" else "".join(
                    line.rsplit(",",len(EXTRA))[0]+"\n" for line in raw.splitlines())
                stats["common_sha256"]=hashlib.sha256(common.encode()).hexdigest()
                ref=old["batches"]["anchor"]["runs"]["T" if key=="T" else "S"]
                if full and stats["common_sha256"]!=ref["csv_sha256"]:
                    raise ValueError("Step 27 regression")
            runs[name][key]=dict(stats,seed=seed)
            (folder/f"{name}_{key}.csv").write_bytes(raw.encode())
            print(name,key,n,stats["win"],stats["global_endings"],
                  sum(r.get("trade_first",0)>0 for r in rows),flush=True)
            del rows,raw
    timing.save(folder/"runs.json",runs)
    return runs


def check(r,key):
    first,starts,turns,length=(r[k] for k in EXTRA[:4])
    if not (0<=first<=r["turn"] and 0<=starts<=turns<=r["turn"]-first+1
            and 0<=length<=15 and len({bool(x) for x in (first,starts,turns,length)})==1
            and (not first or 0<r["coast_ready"]<=first)
            and sum(r[f"trade_duration{j}"] for j in PARTNERS)==turns
            and sum(r[f"trade_duration{j}"]>0 for j in PARTNERS)<=starts):
        raise ValueError("Invalid trade timing")
    for j in PARTNERS:
        d,b,e=(r[f"trade_{k}{j}"] for k in ("duration","base","extra"))
        if (min(d,b,e)<0 or (d and not r["met0"] & (1<<j)) or (b and not d)
                or e!=(b//4 if key=="P" else 0) or b+e>r[f"pressure0_{j}"]):
            raise ValueError("Invalid partner ledger")


def check_pair(a,b):
    # A different stopping turn needs a common-prefix audit before publication.
    outcome={"reason","winner","player_finished","foreign0","foreign100","target100"}
    for k,x in a.items():
        if k in outcome or k.startswith(("trade_extra","domestic","target")):
            continue
        expected=x+(b["trade_extra"+k[-1]] if k.startswith("pressure0_") and k[-1]!="0" else 0)
        if expected!=b[k]:
            raise ValueError(f"Unexpected change on {a['seed']} in {k}")
    if not a["trade_turns"] and a!=b:
        raise ValueError("Effect without route")


def estimate(values):
    mean=st.mean(values)
    h=1.96*st.stdev(values)/len(values)**0.5 if len(values)>1 else None
    return dict(n=len(values),mean=round(mean,6),
                ci95=None if h is None else [round(mean-h,6),round(mean+h,6)])


def paired(c,p):
    diffs=[]
    positive=0
    reasons=dict(unlinked=0,eliminated=0,no_partner=0,below=0,gain=0)
    for a,b in zip(c,p,strict=True):
        check_pair(a,b)
        diffs.append(b["foreign0"]-a["foreign0"])
        positive+=any(b[f"trade_extra{j}"] for j in PARTNERS)
        if not b["trade_first"]:
            reasons["unlinked"]+=1
        elif not b["alive0"]:
            reasons["eliminated"]+=1
        elif not any(b[f"alive{j}"] and b[f"trade_extra{j}"] for j in PARTNERS):
            reasons["no_partner"]+=1
        elif not diffs[-1]:
            reasons["below"]+=1
        else:
            reasons["gain"]+=1
    linked=[r for r in c if r["trade_first"]]
    return dict(first=culture.distribution([r["trade_first"] for r in linked]),
                duration=culture.distribution([r["trade_turns"] for r in linked]),
                reopened=sum(r["trade_starts"]>1 for r in c),
                reasons=reasons,positive=positive,gained=sum(x>0 for x in diffs),lost=sum(x<0 for x in diffs),
                total=sum(diffs),primary=estimate(diffs),
                means=[round(st.mean(r["foreign0"] for r in rows),6) for rows in (c,p)],
                at100=reach.contrast([(reach.measure(a,True),reach.measure(b,True)) for a,b in zip(c,p)]),
                end=reach.contrast([(reach.measure(a),reach.measure(b)) for a,b in zip(c,p)]))


def record(a,b):
    # Opponent slots are for the postgame audit only.
    ledger=[[j,b[f"trade_duration{j}"],a[f"pressure0_{j}"],b[f"trade_extra{j}"],b[f"alive{j}"]]
            for j in PARTNERS if b[f"trade_duration{j}"]]
    return [a["trade_first"],a["trade_turns"],a["trade_starts"],a["trade_length"],
            a["foreign0"],b["foreign0"],a["target0"],b["target0"],a["turn"],ledger]


def summarize(folder,runs,threads,full,html=True):
    batches={}
    records={}
    for name,(seed,n) in (FULL if full else QUICK).items():
        stats=runs[name]
        if set(stats)!=({"T","C","P"} if name=="anchor" else {"C","P"}):
            raise ValueError("Missing trade condition")
        groups={}
        arms={}
        for key,s in stats.items():
            cols=voyage.EXTRA+(() if key=="T" else EXTRA)
            rows=list(tourism.read(folder,name,key,s,extra=cols))
            if len(rows)!=n or s["seed"]!=seed or s["games"]!=n:
                raise ValueError("Incorrect trade schedule")
            groups[key]=tourism.analyze(rows,key)
            if key!="T":
                for r in rows:
                    check(r,key)
                arms[key]=rows
        result=paired(arms["C"],arms["P"])
        batches[name]=dict(runs=stats,groups=groups,paired=result)
        if html:
            records[name]=[record(a,b) for a,b in zip(arms["C"],arms["P"])]
        print(name,"P vs C",result["primary"],flush=True)
        del arms,rows
    all_stats=[s for batch in runs.values() for s in batch.values()]
    report=dict(version="Frontier Lab 0.28",full=full,threads=threads,batches=batches,
                baseline=json.loads((ROOT/"research/step-20-policy.json").read_text(encoding="utf-8")),
                reach_from=0,coast=180,ocean=900,trade_range=15,bonus_pct=25,
                games=sum(s["games"] for s in all_stats),
                engine_seconds=sum(s["engine_seconds"] for s in all_stats))
    timing.save(folder/"summary.json",report)
    if html:
        progress=json.loads((ROOT/"research/step-28-progress.json").read_text(encoding="utf-8"))
        payload=json.dumps(dict(**report,records=records,progress=progress),separators=(",",":")).replace("<",r"\u003c")
        template=(ROOT/"tools/trade_report.html").read_text(encoding="utf-8")
        (folder/"report.html").write_text(template.replace("__DATA__",payload),encoding="utf-8")
    return report


def replay(report):
    ref=json.loads((ROOT/"research/step-28.json").read_text(encoding="utf-8"))
    def stable(obj):
        if isinstance(obj,dict):
            return {k:stable(v) for k,v in obj.items()
                    if k not in ("threads","engine_seconds","games_per_second")}
        return obj
    if stable(report)!=stable(ref):
        raise ValueError("Step 28 replay mismatch")
    print("All five CSVs, outcomes and paired comparisons match")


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
    folder=args.out or ROOT/"out"/("trade-replay" if args.replay else "trade-main" if full else "trade")
    report=summarize(folder,prepare(folder,args.threads,full),args.threads,full,not args.replay)
    if args.replay:
        replay(report)
    else:
        print(folder/"report.html")


if __name__=="__main__":
    main()
