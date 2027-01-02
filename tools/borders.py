"""Compare ownership, natural growth and resort radii on paired maps."""
import argparse
from collections import Counter
import csv
import hashlib
import json
import os
import subprocess

import campaign
import evolve
import parity
import resort_clock as clock
import resorts
import scales
from lab import ROOT, PROFILE, check_profile

QUICK = (5850000, 4)
FULL = (5900000, 256)
MODES = dict(L="resort-clock", O="border-0", C="border-1", W="border-2", X="border-3")
PAIRS = ("LO", "OC", "CW", "WX", "CX", "LX")
POLICIES = "ABCDEFGH"
GLOBAL = ("disputes", "foreign_disputes", "captures", "transferred", "gain1", "gain2", "gain3", "gain4", "gain5")
FIELDS = ("owned", "within1_", "within2_", "within3_", "ring1_", "ring2_", "ring3_")
EXTRA = GLOBAL + tuple(f"{k}{i}" for i in range(8) for k in FIELDS)


def collect(folder, threads, full):
    check_profile(json.loads(PROFILE.read_text(encoding="utf-8")))
    folder.mkdir(exist_ok=True, parents=True)
    archive = scales.read(35)["archive"]
    binary = ROOT/"build"/("frontier.exe" if os.name=="nt" else "frontier")
    hashes, seconds = {}, Counter()
    starts = {}
    if full:
        hashes["anchor_D"] = parity.regression(folder, threads)["csv_sha256"]
        previous = scales.read(40)["csv_sha256"]
    view = None
    for arm in (["old"] if full else []) + list(MODES):
        first, n = clock.FULL if arm=="old" else FULL if full else QUICK
        mode = MODES.get(arm,"resort-clock")
        for key, (order, rot) in evolve.schedule().items():
            lineup = "".join(" ".join(map(str, archive[k]))+"\n" for k in order)

            def run(command, maps):
                return subprocess.run([binary, command, *map(str,(first,maps,threads,0,rot,100))],
                                      input=lineup, capture_output=True, text=True, check=True)

            extra = clock.BASE + clock.EXTRA + (EXTRA if mode.startswith("border-") else ())
            rows, elapsed, raw = campaign.parse_run(run(mode,n), first,n,200,extra=extra)
            digest = parity.save_csv(folder, arm+key+".csv", raw)
            if arm=="old" and digest!=previous["new"+key]:
                raise ValueError("Step 40 regression "+key)
            hashes[arm+key] = digest
            seconds[arm] += elapsed
            for row in rows:
                original = tuple(row[f"spawn{(i-rot)%8}"] for i in range(8))
                if len(set(original))!=8 or original!=starts.setdefault(row["seed"],original):
                    raise ValueError("Unpaired starts")
            if arm=="X" and order[0]=="B" and view is None:
                frames = json.loads(run("border-view",1).stdout)
                if (frames[0]["home"]!=rows[0]["spawn0"] or frames[-1]["owned"]!=rows[0]["owned0"]
                        or frames[-1]["turn"]!=rows[0]["turn"]):
                    raise ValueError("Replay frame mismatch")
                view = dict(seed=first,rotation=key,frames=frames)
        print(arm,seconds[arm],flush=True)
    evolve.save(folder/"runs.json",dict(csv_sha256=hashes,engine_seconds=seconds,threads=threads,view=view))


def player_record(row, i, arm):
    r = clock.record(row,i)
    r["built"] = int(row[f"built{i}"])
    for field in ("writing","artifacts","foreign","target","alive"):
        r[field] = int(row[f"{field}{i}"])
    if not r["alive"] and (r["foreign"] or r["target"]):
        raise ValueError("Eliminated player included in tourist race")
    if arm=="L":
        return r
    radius = dict(O=1,C=1,W=2,X=3)[arm]
    r["owned"] = int(row[f"owned{i}"])
    turns = [int(row[f"within{d}_{i}"]) for d in (1,2,3)]
    counts = [int(row[f"ring{d}_{i}"]) for d in (1,2,3)]
    if turns[radius-1]!=r["ready"] or any(a and (not b or a<b) for a,b in zip(turns,turns[1:])):
        raise ValueError("Inconsistent site radii")
    if any(t and not 0<r["radio"]<t<=r["end"] for t in turns):
        raise ValueError("Invalid site turn")
    if sum(counts)!=r["built"] or min(counts)<0 or any(counts[radius:]):
        raise ValueError("Out of range completion")
    if bool(r["owned"])!=bool(r["alive"]):
        raise ValueError("Eliminated owner")
    for d in range(3):
        r[f"within{d+1}"] = bool(turns[d])
        r[f"ring{d+1}"] = counts[d]
    return r


def summarize(folder, full):
    info = json.loads((folder/"runs.json").read_text(encoding="utf-8"))
    first,n = FULL if full else QUICK
    schedule = evolve.schedule()
    arms, values, outcomes = {}, {}, {}
    for arm in MODES:
        records = {p:[] for p in POLICIES}
        wins, endings, totals = Counter(), Counter(), Counter()
        outcomes[arm] = []
        for key,(order,_) in schedule.items():
            name = arm+key
            raw = (folder/(name+".csv")).read_bytes()
            if hashlib.sha256(raw).hexdigest()!=info["csv_sha256"][name]:
                raise ValueError("Changed batch "+name)
            for j,row in zip(range(n),csv.DictReader(raw.decode().splitlines()),strict=True):
                if int(row["seed"])!=first+j:
                    raise ValueError("Map mismatch")
                for i,p in enumerate(order):
                    records[p].append(player_record(row,i,arm))
                seat = int(row["winner"])
                winner = order[seat] if seat>=0 else "-"
                if seat>=0:
                    wins[winner] += 1
                endings[row["reason"]] += 1
                outcomes[arm].append((winner,int(row["turn"]),row["reason"]))
                if arm!="L":
                    event = {k:int(row[k]) for k in GLOBAL}
                    if event["foreign_disputes"]>event["disputes"] or event["transferred"]<event["captures"]:
                        raise ValueError("Territory totals")
                    if arm=="O" and any(event["gain"+str(d)] for d in range(1,6)):
                        raise ValueError("Unexpected expansion")
                    totals.update(event)
        policies = {}
        values[arm] = {}
        for p,rows in records.items():
            fields = ["built","coast","writing","artifacts","foreign","target","alive"]
            if arm!="L":
                fields.extend(k.rstrip("_") for k in FIELDS)
            policies[p] = dict(totals={k:sum(r[k] for r in rows) for k in fields},
                               producing=clock.stats(r["producing"] for r in rows),
                               events={k:clock.stats(r[k] for r in rows if r[k])
                                       for k in ("radio","ready","start","complete","output")},
                               sites=Counter(clock.site_stage(r) for r in rows))
            values[arm][p] = [r["producing"] for r in rows]
        arms[arm] = dict(wins=wins,endings=endings,policies=policies,territory=totals)

    paired = {}
    for a,b in PAIRS:
        changes = [(j,x,y) for j,(x,y) in enumerate(zip(outcomes[a],outcomes[b],strict=True))
                   if x[0]!=y[0]]
        examples = [dict(seed=first+j%n,rotation=list(schedule)[j//n],before=list(x),after=list(y))
                    for j,x,y in changes[:3]]
        diffs = {}
        for p in POLICIES:
            delta = [y-x for x,y in zip(values[a][p],values[b][p],strict=True)]
            # Each block is a complete rotation of the same n maps.
            diffs[p] = resorts.paired([delta[j::n] for j in range(n)])
        paired[a+b] = dict(changed=len(changes),examples=examples,producing=diffs)
    return dict(**info,first=first,maps=n,games=n*len(schedule),arms=arms,paired=paired)


def finish(folder, full, replay=False):
    report = summarize(folder,full)
    evolve.save(folder/"summary.json",report)
    if replay:
        ref = scales.read(41)
        for k in ("engine_seconds","threads"):
            ref[k] = report[k]
        if ref!=report:
            raise ValueError("Replay mismatch")
        print("All CSV hashes, observations and estimates match")
    else:
        template = (ROOT/"tools/border_report.html").read_text(encoding="utf-8")
        (folder/"report.html").write_text(template.replace("__DATA__",json.dumps(report)),encoding="utf-8")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--full",action="store_true")
    group.add_argument("--replay",action="store_true")
    parser.add_argument("--threads",type=int,default=1,choices=range(1,65))
    args = parser.parse_args()
    full = args.full or args.replay
    folder = ROOT/"out"/("borders-replay" if args.replay else "borders-main" if full else "borders")
    collect(folder,args.threads,full)
    finish(folder,full,args.replay)
