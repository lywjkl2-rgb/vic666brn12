"""Learn a once-per-game declaration threshold from paired terminal rewards."""
import argparse
import hashlib
import json
from pathlib import Path

import campaign
import first
import gates
import learn
import mobilize
import outbreak
import replicate
import timing
from lab import PROFILE, ROOT, check_profile

TRAIN = first.TRAIN
FULL = {"anchor": replicate.FULL["anchor"],
        **{k:(3600000+i*6000,6000) for i,k in enumerate(TRAIN)},
        "dev":(3700000,6000), "fresh":(3800000,20000)}
QUICK = {k:(3550000+100*i,25) for i,k in enumerate(FULL)}
FEATURES = ("turn","army","wars","supply","range","rivals","nearby","population",
            "settler","explored","visible","health")
OBS = tuple("declare_"+k for k in FEATURES)
EXTRA = ("declare_choice",)+OBS
FIXED = {"A":first.ALWAYS, "B":first.SINGLE}


def view(row):
    return tuple(row[k] for k in OBS)


def validate(row, rule):
    x, d = view(row), row["declare_choice"]
    gates.check(row,d or 5)
    if row["threshold"] not in (0,4) or x[:5] != tuple(row[k] for k in gates.EXTRA[:5]):
        raise ValueError("Different training or declaration observation")
    if not x[0]:
        if d or any(x):
            raise ValueError("Choice without opportunity")
    elif not (d==5-learn.predict(rule,x) and 0<=x[6]<=x[5] and x[8] in (0,1)
              and x[10] in (0,1) and x[11]>=x[1]):
        raise ValueError("Invalid declaration decision")


def run(folder, name, key, threads, full, rule):
    seed,n = (FULL if full else QUICK)[name]
    rows,seconds,raw = mobilize.simulate(seed,n,"4",threads,mobilize.FIXED["4"],"declare",
        outbreak.EXTRA+gates.EXTRA+EXTRA,plan=replicate.plans()["B"],declaration=rule)
    for row in rows:
        validate(row,rule)
    stats = campaign.aggregate(rows,seconds,raw)
    stats.update(seed=seed, **outbreak.describe(rows), **gates.describe(rows))
    if full and name=="anchor" and key in FIXED:
        previous = json.loads(replicate.REFERENCE.read_text(encoding="utf-8"))
        common = "".join(line.rsplit(",",len(EXTRA))[0]+"\n" for line in raw.splitlines())
        digest = hashlib.sha256(common.encode()).hexdigest()
        if digest != previous["batches"]["anchor"]["runs"][key]["csv_sha256"]:
            raise ValueError("Step 21 regression")
        stats["common21_sha256"] = digest
    (folder/f"{name}_{key}.csv").write_bytes(raw.encode())
    print(name,key,n,"games completed",flush=True)
    return rows,stats


def paired(a,b):
    gates.audit_declarations(a,b)
    samples = []
    for x,y in zip(a,b,strict=True):
        if view(x)!=view(y):
            raise ValueError("Mismatched pre-decision inputs")
        if x["opportunity"]:
            if (x["declare_choice"],y["declare_choice"])!=(4,5):
                raise ValueError("Unexpected fixed choice")
            samples.append((view(x),int(x["winner"]==0)-int(y["winner"]==0)))
    return samples


def fixed(folder,name,threads,full):
    a,sa = run(folder,name,"A",threads,full,FIXED["A"])
    b,sb = run(folder,name,"B",threads,full,FIXED["B"])
    samples = paired(a,b)
    return dict(runs=dict(A=sa,B=sb), decisions=len(samples),
                only_A=sum(y>0 for _,y in samples), only_B=sum(y<0 for _,y in samples))


def prepare(folder,threads,full):
    check_profile(json.loads(PROFILE.read_text(encoding="utf-8")))
    folder.mkdir(parents=True,exist_ok=True)
    batches = {name:fixed(folder,name,threads,full) for name in ("anchor",*TRAIN,"dev")}
    timing.save(folder/"preparation.json",batches)
    return batches


def read(folder,name,batch,key,full,rule):
    stats = batch["runs"][key]
    if (stats["seed"],stats["games"]) != (FULL if full else QUICK)[name]:
        raise ValueError("Unexpected seed block")
    rows = first.read(folder,name,key,stats)
    for row in rows:
        validate(row,rule)
    counts = dict(win=sum(r["winner"]==0 for r in rows),
                  **outbreak.describe(rows), **gates.describe(rows))
    if any(stats[k]!=v for k,v in counts.items()):
        raise ValueError("Summary differs from CSV")
    return rows


def read_pair(folder,name,batch,full):
    return [read(folder,name,batch,k,full,rule) for k,rule in FIXED.items()]


def fit(groups, dev, baseline):
    def split(group):
        return first.fit(group,FEATURES,FIXED["B"][0])

    pooled = split([s for group in groups for s in group])
    candidates = {"pooled":[pooled]*3,"vote":[split(group) for group in groups]}
    scores = {k:baseline+sum(y for x,y in dev if learn.predict(rule,x))
              for k,rule in candidates.items()}
    selected = max(scores,key=scores.get)
    return dict(candidates=candidates,dev_wins=scores,selected=selected,policy=candidates[selected])


def train(folder,batches,full):
    def samples(name):
        return paired(*read_pair(folder,name,batches[name],full))

    groups = [samples(k) for k in TRAIN]
    model = dict(version=1, full=full, features=list(FEATURES), actions=["B","A"],
                 **fit(groups,samples("dev"),batches["dev"]["runs"]["B"]["win"]))
    timing.save(folder/"model.json",model)
    print("Frozen policy",model,flush=True)
    return model


def audit(a,b,learned,rule):
    paired(a,b)
    choices = {k:0 for k in ("A","B","none")}
    for x,y,z in zip(a,b,learned,strict=True):
        choice = "none" if not x["opportunity"] else ("A" if learn.predict(rule,view(x)) else "B")
        if z != (x if choice=="A" else y):
            raise ValueError("Outcome differs from chosen branch")
        choices[choice] += 1
    pairs = {k:replicate.compare(base,trial)["contrasts"]
             for k,base,trial in (("LB",b,learned),("LA",a,learned),("AB",b,a))}
    return dict(choices=choices,contrasts=pairs)


def evaluate(folder,threads,full,batches,model):
    for name in ("anchor","fresh"):
        if name=="fresh":
            batches[name] = fixed(folder,name,threads,full)
        batch = batches[name]
        a,b = read_pair(folder,name,batch,full)
        learned,batch["runs"]["L"] = run(folder,name,"L",threads,full,model["policy"])
        batch.update(audit(a,b,learned,model["policy"]))
        print(name,batch["choices"],batch["contrasts"]["LB"]["win"],flush=True)
        del a,b,learned
    runs = [r for batch in batches.values() for r in batch["runs"].values()]
    win = batches["fresh"]["contrasts"]["LB"]["win"]
    adopted = replicate.decision(win)=="confirmed" if full else None
    report = dict(version="Frontier Lab 0.22",full=full,threads=threads,
                  primary="fresh L-B",cutoff=.05,adopted=adopted,model=model,
                  maps=sum(batch["runs"]["A"]["games"] for batch in batches.values()),
                  games=sum(r["games"] for r in runs), engine_seconds=sum(r["engine_seconds"] for r in runs),
                  baseline=json.loads((ROOT/"research/step-20-policy.json").read_text(encoding="utf-8")),
                  batches=batches)
    timing.save(folder/"summary.json",report)
    return report


def check_replay(report):
    ref = json.loads((ROOT/"research/step-22.json").read_text(encoding="utf-8"))
    model = json.loads((ROOT/"research/step-22-model.json").read_text(encoding="utf-8"))
    if report["model"]!=model:
        raise ValueError("Different trained model")
    def stable(item):
        if isinstance(item,dict):
            return {k:stable(v) for k,v in item.items()
                    if k not in ("threads","engine_seconds","games_per_second")}
        return item
    if stable(report)!=stable(ref):
        raise ValueError("Different raw results or comparisons")


def write_report(folder,report):
    model = report["model"]
    if model != json.loads((folder/"model.json").read_text(encoding="utf-8")):
        raise ValueError("Unexpected model")
    records = {}
    for name in ("anchor","fresh"):
        batch = report["batches"][name]
        a,b = read_pair(folder,name,batch,report["full"])
        l = read(folder,name,batch,"L",report["full"],model["policy"])
        result = audit(a,b,l,model["policy"])
        if any(batch[k]!=v for k,v in result.items()):
            raise ValueError("Inconsistent comparison")
        def outcome(row):
            return [int(row["winner"]==0),row["first_out"],row["opening"],row["fallen50"]]
        records[name] = [[view(x) if x["opportunity"] else [],z["declare_choice"],outcome(x),outcome(y)]
                         for x,y,z in zip(a,b,l,strict=True)]
        del a,b,l
    template = (ROOT/"tools/declare_report.html").read_text(encoding="utf-8")
    payload = json.dumps(dict(**report,records=records),separators=(",",":")).replace("<",r"\u003c")
    (folder/"report.html").write_text(template.replace("__DATA__",payload),encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--full",action="store_true")
    mode.add_argument("--replay",action="store_true")
    parser.add_argument("--out",type=Path)
    parser.add_argument("--threads",type=int,default=1)
    args = parser.parse_args()
    if not 1 <= args.threads <= 64:
        parser.error("Choose 1..64 threads")
    full = args.full or args.replay
    folder = args.out or ROOT/"out"/("declare-replay" if args.replay else "declare-main" if full else "declare")
    batches = prepare(folder,args.threads,full)
    model = train(folder,batches,full)
    report = evaluate(folder,args.threads,full,batches,model)
    if args.replay:
        check_replay(report)
        print("Trained policy, 14 CSVs, comparisons and decision match")
    else:
        write_report(folder,report)
        print(folder/"report.html")


if __name__=="__main__":
    main()
