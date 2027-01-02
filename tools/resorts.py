"""Isolate coastal eligibility, yield and paid construction on matched maps."""
import argparse
from collections import Counter
import csv
import hashlib
import json
from math import sqrt
import os
from statistics import mean, stdev
import subprocess

import campaign
import evolve
import gap
import parity
import scales
from lab import ROOT, PROFILE, check_profile

FULL = (5700000, 256)
QUICK = (5650000, 4)
MODES = dict(L="scale-0", T="resort-1", Y="resort-2", F="resort-3", R="resort-4")
EXTRA = tuple(f"{field}{i}" for i in range(8) for field in ("starts","built","active"))
PAIRS = ("LT","TY","FR","YR","LR")


def collect(folder, threads, full):
    check_profile(json.loads(PROFILE.read_text(encoding="utf-8")))
    if scales.read("38-cache")["appeal_scaling"]["BEACH_RESORT"] != 100:
        raise ValueError("Check appeal scaling")
    folder.mkdir(exist_ok=True, parents=True)
    archive = scales.read(35)["archive"]
    ref = scales.read(37)["csv_sha256"]
    binary = ROOT/"build"/("frontier.exe" if os.name=="nt" else "frontier")
    hashes, seconds = {}, Counter()
    if full:
        hashes["anchor_D"] = parity.regression(folder,threads)["csv_sha256"]
    batches = {"old":scales.NEW} if full else {}
    batches.update({k:FULL if full else QUICK for k in MODES})
    for case,(first,n) in batches.items():
        mode = "scale-0" if case=="old" else MODES[case]
        fields = parity.EXTRA+gap.EXTRA+(() if mode=="scale-0" else EXTRA)
        for key,(order,rot) in evolve.schedule().items():
            lineup = "".join(" ".join(map(str,archive[k]))+"\n" for k in order)
            proc = subprocess.run([binary,mode,*map(str,(first,n,threads,0,rot,100))],
                                  input=lineup,capture_output=True,text=True,check=True)
            _,elapsed,raw = campaign.parse_run(proc,first,n,200,extra=fields)
            digest = parity.save_csv(folder,case+key+".csv",raw)
            if case=="old" and digest!=ref["A"+key]:
                raise ValueError("Step 37 regression")
            hashes[case+key] = digest
            seconds[case] += elapsed
        print(case,seconds[case],flush=True)
    evolve.save(folder/"runs.json",dict(csv_sha256=hashes,engine_seconds=seconds,threads=threads))


def metrics(row, mode):
    def total(name):
        return sum(int(row[name+str(i)]) for i in range(8))

    coast = total("coast")
    active = coast//4 if mode=="L" else total("active")
    starts = 0 if mode=="L" else total("starts")
    built = 0 if mode=="L" else total("built")
    if mode in "LTF" and coast!=4*active:
        raise ValueError("Fixed yield mismatch")
    if mode=="Y" and coast<4*active:
        raise ValueError("Below minimum")
    if mode in "LTY" and (starts or built):
        raise ValueError("Unrequested construction")
    if built>starts or (mode in "FR" and active and not built):
        raise ValueError("Builder mismatch")
    return dict(coast=coast, active=active, starts=starts, built=built,
                foreign=total("foreign"), writing=total("writing"), artifacts=total("artifacts"),
                any_coast=int(coast>0), any_built=int(built>0))


def paired(deltas):
    # Each map contributes one average across the same 16 lineup assignments.
    by_map = [mean(v) for v in deltas]
    avg = mean(by_map)
    half = 1.96*stdev(by_map)/sqrt(len(by_map))
    return dict(delta=round(avg,5), low=round(avg-half,5), high=round(avg+half,5),
                higher=sum(x>0 for v in deltas for x in v),
                lower=sum(x<0 for v in deltas for x in v))


def summarize(folder, full):
    info = json.loads((folder/"runs.json").read_text(encoding="utf-8"))
    first,n = FULL if full else QUICK
    games = n*16
    totals = {k:Counter() for k in MODES}
    wins = {k:Counter() for k in MODES}
    endings = {k:Counter() for k in MODES}
    changes = {pair:Counter() for pair in PAIRS}
    deltas = {pair:[[] for _ in range(n)] for pair in PAIRS}
    examples = {}
    by_policy = {k:{s:Counter() for s in 'ABCDEFGH'} for k in MODES}
    for key,(order,_) in evolve.schedule().items():
        batches = {}
        for k in MODES:
            name = k+key
            raw = (folder/(name+".csv")).read_bytes()
            if hashlib.sha256(raw).hexdigest()!=info["csv_sha256"][name]:
                raise ValueError("CSV mismatch")
            batches[k] = csv.DictReader(raw.decode().splitlines())
        for j,*rows in zip(range(n),*batches.values(),strict=True):
            group = dict(zip(MODES,rows,strict=True))
            scores = {}
            for k,r in group.items():
                if int(r["seed"])!=first+j or any(r[f"spawn{i}"]!=rows[0][f"spawn{i}"] for i in range(8)):
                    raise ValueError("Unpaired map or seat")
                scores[k] = metrics(r,k)
                totals[k].update(scores[k])
                for i,policy in enumerate(order):
                    by_policy[k][policy].update({col:int(r.get(col+str(i),0))
                                                  for col in ("coast","foreign","starts","built")})
                endings[k][r["reason"]] += 1
                seat = int(r["winner"])
                if seat>=0:
                    wins[k][order[seat]] += 1
            for pair in PAIRS:
                a,b = pair
                left,right = scores[a],scores[b]
                deltas[pair][j].append(right["coast"]-left["coast"])
                changes[pair].update({col:int(group[a][col]!=group[b][col])
                                      for col in ("turn","winner","reason")})
                changes[pair]["foreign"] += left["foreign"]!=right["foreign"]
                if group[a]["turn"]==group[b]["turn"] and pair in ("LT","TY","FR"):
                    if any(left[x]!=right[x] for x in ("writing","artifacts","built","starts")):
                        raise ValueError("Other sources changed")
                    if pair!="LT" and left["active"]!=right["active"]:
                        raise ValueError("Site exposure changed")
                    if pair=="LT" and left["active"]<right["active"]:
                        raise ValueError("Threshold created sites")
            for label,ok in (("loss",scores["L"]["coast"]>scores["R"]["coast"]),
                             ("gain",scores["L"]["coast"]<scores["R"]["coast"]),
                             ("turn",group["L"]["turn"]!=group["R"]["turn"])):
                if ok and label not in examples:
                    examples[label] = dict(seed=first+j,rotation=key,values=scores,
                                           turns={k:int(r["turn"]) for k,r in group.items()})
    cases = {}
    for k,t in totals.items():
        cases[k] = dict(sums=t,means={col:round(v/games,5) for col,v in t.items()},
                        yield_per_turn=round(t["coast"]/t["active"],5) if t["active"] else None,
                        wins=wins[k],endings=endings[k],by_policy=by_policy[k])
    estimates = {p:dict(**paired(deltas[p]),changed=changes[p]) for p in PAIRS}
    return dict(**info,first=first,maps=n,games_per_case=games,cases=cases,
                estimates=estimates,examples=examples)


def finish(folder, full, replay=False):
    report = summarize(folder,full)
    evolve.save(folder/"summary.json",report)
    if replay:
        ref = scales.read(39)
        for k in ("engine_seconds","threads"):
            ref[k] = report[k]
        if ref!=report:
            raise ValueError("Replay mismatch")
        print("All CSV hashes and estimates match")
    else:
        html = (ROOT/"tools/resort_report.html").read_text(encoding="utf-8")
        (folder/"report.html").write_text(html.replace("__DATA__",json.dumps(report)),encoding="utf-8")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--full",action="store_true")
    group.add_argument("--replay",action="store_true")
    parser.add_argument("--threads",type=int,default=1,choices=range(1,65))
    args = parser.parse_args()
    full = args.full or args.replay
    folder = ROOT/"out"/("resorts-replay" if args.replay else "resorts-main" if full else "resorts")
    collect(folder,args.threads,full)
    finish(folder,full,args.replay)
