"""Step 29: passive audit of tourism production, distribution and timing."""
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
import timing
import tourism
import trade
import voyage
from lab import PROFILE, ROOT, check_profile

FULL={"anchor":trade.FULL["anchor"],"fresh":(4500000,10000)}
QUICK={"anchor":(4450000,25),"fresh":(4450100,25)}
SOURCES=("writing","artifacts","coast")
EVENTS=tuple("first_"+s for s in SOURCES)+("first_visitor","fourth")
EXTRA=("first_visitor",)+tuple(k+"_"+s for k in ("first","produced") for s in SOURCES)+tuple(
    field for j in trade.PARTNERS for field in (
        f"contact_turn{j}",*(f"{k}_{s}{j}" for k in ("before","sent") for s in SOURCES)))
BASE=voyage.EXTRA+trade.EXTRA
MODES={"C":"trade-control","P":"trade","log":"tourism-log"}


def common_digest(raw):
    common="".join(line.rsplit(",",len(EXTRA))[0]+"\n" for line in raw.splitlines())
    return hashlib.sha256(common.encode()).hexdigest()


def prepare(folder,threads,full):
    check_profile(json.loads(PROFILE.read_text(encoding="utf-8")))
    folder.mkdir(parents=True,exist_ok=True)
    old=json.loads((ROOT/"research/step-28.json").read_text(encoding="utf-8"))
    runs={}
    for name,(seed,n) in (FULL if full else QUICK).items():
        runs[name]={}
        for key,command in MODES.items():
            if key=="C" and name=="fresh":
                continue
            rows,sec,raw=mobilize.simulate(seed,n,"4",threads,mobilize.FIXED["4"],command,
                culture.BASE+tourism.EXTRA+BASE+(EXTRA if key=="log" else ()),
                plan=replicate.plans()["B"],declaration=declare.FIXED["B"])
            for r in rows:
                once.check(r,"B")
                voyage.check(r,"S")
                trade.check(r,"C" if key=="C" else "P")
            stats=campaign.aggregate(rows,sec,raw)
            if key=="log":
                stats["common_sha256"]=common_digest(raw)
                if stats["common_sha256"]!=runs[name]["P"]["csv_sha256"]:
                    raise ValueError("Tourism logging changed the campaign")
            elif name=="anchor" and full:
                if stats["csv_sha256"]!=old["batches"]["anchor"]["runs"][key]["csv_sha256"]:
                    raise ValueError("Step 28 regression")
            runs[name][key]=dict(stats,seed=seed)
            (folder/f"{name}_{key}.csv").write_bytes(raw.encode())
            print(name,key,n,stats["win"],stats["global_endings"],flush=True)
            del rows,raw
    timing.save(folder/"runs.json",runs)
    return runs


def check(r):
    def require(ok):
        if not ok:
            raise ValueError(f"Inconsistent tourism log on {r['seed']}")
    last=r["eliminated"]-1 if r["eliminated"] else r["turn"]
    visitor=r["first_visitor"]
    require(0<=visitor<=last and (not r["foreign0"] or visitor))
    require(not r["foreign100"] or 0<visitor<=100)
    for s in SOURCES:
        first,total=r["first_"+s],r["produced_"+s]
        require(0<=first<=last and total>=0 and bool(first)==bool(total))
        require(not r[s+"100"] or (0<first<=100 and total>=r[s+"100"]))
    contacts=[]
    for j in trade.PARTNERS:
        turn=r[f"contact_turn{j}"]
        require(0<=turn<=last and bool(turn)==bool(r["met0"] & (1<<j)))
        if turn:
            contacts.append(turn)
        sent=0
        for s in SOURCES:
            before,after=r[f"before_{s}{j}"],r[f"sent_{s}{j}"]
            total=r["produced_"+s]
            require(min(before,after)>=0 and before+after<=total)
            require(not r[f"alive{j}"] or before+after==total)
            require(not after or turn)
            if turn:
                require(bool(before)==(0<r["first_"+s]<turn))
            sent+=after
        require(sent+r[f"trade_extra{j}"]==r[f"pressure0_{j}"])
    require((sorted(contacts)[3] if len(contacts)>=4 else 0)==r["fourth"])
    if r["turn"]>=100:
        require(sum(t<=100 for t in contacts)==r["ever100"])


def link(r,j):
    return [r[f"contact_turn{j}"],r[f"alive{j}"],r[f"trade_extra{j}"],
            *(r[f"before_{s}{j}"] for s in SOURCES),*(r[f"sent_{s}{j}"] for s in SOURCES)]


def diagnostic(r):
    # Hold traded increments, other nations' traffic, targets and end turn fixed.
    counts=[0,0,0]
    if not r["target0"]:
        return None
    for j in trade.PARTNERS:
        if r[f"alive{j}"]:
            pressure=r[f"pressure0_{j}"]
            missing=sum(r[f"before_{s}{j}"] for s in SOURCES)
            counts[0]+=pressure//tourism.VISITOR
            counts[1]+=(pressure+(missing if r[f"contact_turn{j}"] else 0))//tourism.VISITOR
            counts[2]+=(pressure+missing)//tourism.VISITOR
    if counts[0]!=r["foreign0"]:
        raise ValueError("Visitor count mismatch")
    return counts+[r["target0"]]


def shares(sent,late,never):
    total=sent+late+never
    return dict(sent=sent,late=late,never=never,possible=total,
                percent=[round(100*x/total,6) if total else None for x in (sent,late,never)])


def flow(rows,s):
    sent=late=never=0
    for r in rows:
        for j in trade.PARTNERS:
            sent+=r[f"sent_{s}{j}"]
            if r[f"contact_turn{j}"]:
                late+=r[f"before_{s}{j}"]
            else:
                never+=r[f"before_{s}{j}"]
    return dict(**shares(sent,late,never),produced=sum(r["produced_"+s] for r in rows))


def describe(rows):
    science=[r for r in rows if r["reason"]=="science" and r["winner"]>0]
    events={}
    for k in EVENTS:
        reached=[r for r in science if r[k]]
        events[k]=dict(first=culture.distribution([r[k] for r in rows if r[k]]),
                       remaining=culture.distribution([r["turn"]-r[k] for r in reached]),
                       missing=len(science)-len(reached))
    sources={s:flow(rows,s) for s in SOURCES}
    total=shares(*(sum(f[k] for f in sources.values()) for k in ("sent","late","never")))
    total["produced"]=sum(f["produced"] for f in sources.values())
    total["bonus"]=sum(r[f"trade_extra{j}"] for r in rows for j in trade.PARTNERS)
    estimates=[d for r in rows if (d:=diagnostic(r))]
    audit=dict(n=len(estimates),means=[round(st.mean(col),6) for col in zip(*estimates)],
               at_target=[sum(d[k]>=d[3] for d in estimates) for k in range(3)])
    example=next((r["seed"] for r in science if r["fourth"] and
                  all(r["first_"+s] for s in SOURCES)),rows[0]["seed"])
    return dict(events=events,science=culture.distribution([r["turn"] for r in science]),
                sources=sources,total=total,audit=audit,example=example)


def record(r):
    return [r["turn"],r["reason"],r["winner"],r["eliminated"],[r[k] for k in EVENTS],
            [r["produced_"+s] for s in SOURCES],diagnostic(r),[link(r,j) for j in trade.PARTNERS]]


def summarize(folder,runs,threads,full,html=True):
    batches={}
    records={}
    for name,(seed,n) in (FULL if full else QUICK).items():
        stats=runs[name]
        if set(stats)!=({"C","P","log"} if name=="anchor" else {"P","log"}):
            raise ValueError("Missing source condition")
        for key,s in stats.items():
            if s["seed"]!=seed or s["games"]!=n:
                raise ValueError("Incorrect schedule")
            raw=(folder/f"{name}_{key}.csv").read_bytes()
            if hashlib.sha256(raw).hexdigest()!=s["csv_sha256"]:
                raise ValueError("CSV digest mismatch")
        common=common_digest((folder/f"{name}_log.csv").read_text(encoding="utf-8"))
        if common!=stats["P"]["csv_sha256"] or common!=stats["log"]["common_sha256"]:
            raise ValueError("Logged data changed the baseline")
        rows=list(tourism.read(folder,name,"log",stats["log"],extra=BASE+EXTRA))
        if len(rows)!=n:
            raise ValueError("Truncated log")
        for r in rows:
            check(r)
        batches[name]=dict(runs=stats,group=tourism.analyze(rows,"P"),**describe(rows))
        if html:
            records[name]=[record(r) for r in rows]
        print(name,"delivered, late, never",batches[name]["total"]["percent"],flush=True)
        del rows
    all_stats=[s for batch in runs.values() for s in batch.values()]
    report=dict(version="Frontier Lab 0.29",full=full,threads=threads,batches=batches,
                baseline=json.loads((ROOT/"research/step-20-policy.json").read_text(encoding="utf-8")),
                reach_from=0,coast=180,ocean=900,trade_range=15,bonus_pct=25,visitor=tourism.VISITOR,
                games=sum(s["games"] for s in all_stats),
                engine_seconds=sum(s["engine_seconds"] for s in all_stats))
    timing.save(folder/"summary.json",report)
    if html:
        payload=json.dumps(dict(**report,records=records),separators=(",",":")).replace("<",r"\u003c")
        template=(ROOT/"tools/sources_report.html").read_text(encoding="utf-8")
        (folder/"report.html").write_text(template.replace("__DATA__",payload),encoding="utf-8")
    return report


def replay(report):
    ref=json.loads((ROOT/"research/step-29.json").read_text(encoding="utf-8"))
    def stable(obj):
        if isinstance(obj,dict):
            return {k:stable(v) for k,v in obj.items()
                    if k not in ("threads","engine_seconds","games_per_second")}
        return obj
    if stable(report)!=stable(ref):
        raise ValueError("Step 29 replay mismatch")
    print("All five CSVs, outcomes and source ledgers match")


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
    folder=args.out or ROOT/"out"/("sources-replay" if args.replay else "sources-main" if full else "sources")
    report=summarize(folder,prepare(folder,args.threads,full),args.threads,full,not args.replay)
    if args.replay:
        replay(report)
    else:
        print(folder/"report.html")


if __name__=="__main__":
    main()
