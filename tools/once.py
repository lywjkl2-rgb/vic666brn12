"""Step 23. Isolate a single four-city declaration from subsequent permissions."""
import argparse
import hashlib
import json
from pathlib import Path

import campaign
import declare
import first
import gates
import mobilize
import outbreak
import replicate
import timing
from lab import PROFILE, ROOT, check_profile

FULL = {"anchor": declare.FULL["anchor"], "fresh": (3900000,30000)}
QUICK = {"anchor": (3850000,25), "fresh": (3850100,25)}
EXTRA = ("first_target","next_four","next_target","next_wars","sent_four","next_sent")
RULES = dict(**declare.FIXED,C=declare.FIXED["A"])


def check(r,key):
    declare.validate(r,RULES[key])
    t,u,s = r["opportunity"],r["next_four"],r["next_sent"]
    n = r["sent_four"]
    if not t:
        if any(r[k] for k in EXTRA):
            raise ValueError("Follow-up without opportunity")
        return
    if not (1<=r["first_target"]<=7 and (not s or t<s<=r["turn"])
            and (not u or t<u<=r["turn"] and 1<=r["next_target"]<=7 and 0<=r["next_wars"]<=6)
            and (u or not (r["next_target"] or r["next_wars"]))):
        raise ValueError("Invalid follow-up observation")
    if key=="A":
        if not (1<=n<=r["turn"]-t+1 and (n>1)==bool(u) and (not u or 0<s<=u)):
            raise ValueError("Missing repeat declaration")
    elif n!=int(key=="C") or (u and u==s):
        raise ValueError("Unexpected four-city declaration")


def run(folder,name,key,threads,full):
    seed,n = (FULL if full else QUICK)[name]
    rows,seconds,raw = mobilize.simulate(seed,n,"4",threads,mobilize.FIXED["4"],
        "once" if key=="C" else "follow",outbreak.EXTRA+gates.EXTRA+declare.EXTRA+EXTRA,
        plan=replicate.plans()["B"],declaration=RULES[key])
    for r in rows:
        check(r,key)
    stats = campaign.aggregate(rows,seconds,raw)
    stats.update(seed=seed,**outbreak.describe(rows),**gates.describe(rows))
    if full and name=="anchor" and key in declare.FIXED:
        previous=json.loads((ROOT/"research/step-22.json").read_text(encoding="utf-8"))
        common="".join(line.rsplit(",",len(EXTRA))[0]+"\n" for line in raw.splitlines())
        digest=hashlib.sha256(common.encode()).hexdigest()
        if digest!=previous["batches"]["anchor"]["runs"][key]["csv_sha256"]:
            raise ValueError("Step 22 regression")
        stats["common22_sha256"]=digest
    (folder/f"{name}_{key}.csv").write_bytes(raw.encode())
    print(name,key,n,"games completed",flush=True)
    return stats


def prepare(folder,threads,full):
    check_profile(json.loads(PROFILE.read_text(encoding="utf-8")))
    folder.mkdir(parents=True,exist_ok=True)
    runs={name:{k:run(folder,name,k,threads,full) for k in RULES} for name in FULL}
    timing.save(folder/"runs.json",runs)
    return runs


def audit(a,b,c):
    declare.paired(a,b)
    gates.audit_declarations(c,b)
    for x,y,z in zip(a,b,c,strict=True):
        if (declare.view(x)!=declare.view(z) or x["first_target"]!=y["first_target"]
                or any(x[k]!=z[k] for k in EXTRA[:4])):
            raise ValueError("Different pre-order observation")
        if any(x[k]!=z[k] for k in ("first_out","first_out_towns","opening","opening_army",
                                     "opponents","own","incoming","reciprocal")):
            raise ValueError("First declaration or first war changed")
        if not x["next_four"] and x!=z:
            raise ValueError("Diverged without a second four-city opportunity")
        if x["next_four"]>50 and any(x[k]!=z[k] for k in
                ("cities50","fallen50","ceded50","sent50","received50","starts50")):
            raise ValueError("Early outcome changed before the second opportunity")


def describe(a,b,c):
    audit(a,b,c)
    pairs={}
    for key,base,trial in (("CB",b,c),("AC",c,a),("AB",b,a)):
        diff=replicate.compare(base,trial)["contrasts"]
        diff["starts"]=gates.estimate([y["starts50"]-x["starts50"]
                                      for x,y in zip(base,trial,strict=True)])
        pairs[key]=diff
    follow=[r for r in a if r["next_four"]]
    details=dict(first=sum(bool(r["opportunity"]) for r in a),
                 already_fighting=sum(r["ready_wars"]>0 for r in a),
                 repeat=len(follow), repeat50=sum(outbreak.early(r["next_four"]) for r in follow),
                 repeat_at_war=sum(r["next_wars"]>0 for r in follow),
                 other_target=sum(r["first_target"]!=r["next_target"] for r in follow),
                 extra_orders=sum(r["sent_four"]-1 for r in follow),
                 same_without_repeat=len(a)-len(follow))
    return dict(contrasts=pairs,details=details)


def load(folder,name,runs,full):
    data=[]
    for key in RULES:
        stats=runs[key]
        if (stats["seed"],stats["games"])!=(FULL if full else QUICK)[name]:
            raise ValueError("Unexpected seed block")
        rows=first.read(folder,name,key,stats)
        for r in rows:
            check(r,key)
        counts=dict(win=sum(r["winner"]==0 for r in rows),
                    **outbreak.describe(rows),**gates.describe(rows))
        if any(stats[k]!=v for k,v in counts.items()):
            raise ValueError("Totals differ from CSV")
        data.append(rows)
    return data


def summarize(folder,runs,threads,full):
    batches={}
    for name in FULL:
        data=load(folder,name,runs[name],full)
        batches[name]=dict(runs=runs[name],**describe(*data))
        del data
    stats=[r for batch in runs.values() for r in batch.values()]
    w=batches["fresh"]["contrasts"]["CB"]["win"]
    selected=("C" if replicate.decision(w)=="confirmed" else "B") if full else None
    report=dict(version="Frontier Lab 0.23",threads=threads,full=full,primary="fresh C-B",
                cutoff=.05,selected=selected,batches=batches,
                baseline=json.loads((ROOT/"research/step-20-policy.json").read_text(encoding="utf-8")),
                games=sum(r["games"] for r in stats),maps=sum(r["A"]["games"] for r in runs.values()),
                engine_seconds=sum(r["engine_seconds"] for r in stats))
    timing.save(folder/"summary.json",report)
    return report


def check_replay(report):
    original=json.loads((ROOT/"research/step-23.json").read_text(encoding="utf-8"))
    def stable(item):
        if isinstance(item,dict):
            return {k:stable(v) for k,v in item.items()
                    if k not in ("threads","engine_seconds","games_per_second")}
        return item
    if stable(report)!=stable(original):
        raise ValueError("Step 23 replay mismatch")


def write_report(folder,report):
    records={}
    for name,batch in report["batches"].items():
        data=load(folder,name,batch["runs"],report["full"])
        if any(batch[k]!=v for k,v in describe(*data).items()):
            raise ValueError("Inconsistent comparison")
        def outcome(r):
            return [int(r["winner"]==0),r["first_out"],r["next_sent"],r["sent_four"],
                    r["opening"],r["first_multi"],r["fallen50"],r["starts50"]]
        records[name]=[[x["opportunity"],x["ready_wars"],x["next_four"],x["next_wars"],
                        x["first_target"],x["next_target"],outcome(x),outcome(y),outcome(z)]
                       for x,y,z in zip(*data,strict=True)]
        del data
    template=(ROOT/"tools/once_report.html").read_text(encoding="utf-8")
    payload=json.dumps(dict(**report,records=records),separators=(",",":")).replace("<",r"\u003c")
    (folder/"report.html").write_text(template.replace("__DATA__",payload),encoding="utf-8")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument("--full",action="store_true")
    mode.add_argument("--replay",action="store_true")
    parser.add_argument("--out",type=Path)
    parser.add_argument("--threads",type=int,default=1)
    args=parser.parse_args()
    if not 1<=args.threads<=64:
        parser.error("Choose 1..64 threads")
    full=args.full or args.replay
    folder=args.out or ROOT/"out"/("once-replay" if args.replay else "once-main" if full else "once")
    report=summarize(folder,prepare(folder,args.threads,full),args.threads,full)
    if args.replay:
        check_replay(report)
        print("Six CSVs, opportunities, paired comparisons and decision match")
    else:
        write_report(folder,report)
        print(folder/"report.html")


if __name__=="__main__":
    main()
