"""Measure the time available to resorts without changing Step 39 actions."""
import argparse
from collections import Counter
import csv
import hashlib
import json
import os
from statistics import mean, median
import subprocess

import campaign
import evolve
import gap
import parity
import resorts
import scales
from lab import ROOT, PROFILE, check_profile

QUICK = (5750000, 4)
FULL = (5800000, 256)
FIELDS = ("radio", "land", "ready", "start", "complete", "output", "producing", "project", "launch", "lost")
SITES = ("shore", "flat", "appeal")
EXTRA = tuple(f"{name}{i}" for group in (FIELDS, SITES) for i in range(8) for name in group)
BASE = parity.EXTRA + gap.EXTRA + resorts.EXTRA


def common(raw):
    return "".join(line.rsplit(",", len(EXTRA))[0]+"\n" for line in raw.splitlines())


def collect(folder, threads, full):
    check_profile(json.loads(PROFILE.read_text(encoding="utf-8")))
    folder.mkdir(exist_ok=True, parents=True)
    archive = scales.read(35)["archive"]
    previous = scales.read(39)["csv_sha256"]
    binary = ROOT/"build"/("frontier.exe" if os.name=="nt" else "frontier")
    hashes, seconds = {}, Counter()
    batches = {}
    if full:
        hashes["anchor_D"] = parity.regression(folder, threads)["csv_sha256"]
        batches["old"] = resorts.FULL
    batches["base"] = batches["new"] = FULL if full else QUICK
    for batch, (first, n) in batches.items():
        clock = batch != "base"
        mode = "resort-clock" if clock else "resort-4"
        for key, (order, rot) in evolve.schedule().items():
            lineup = "".join(" ".join(map(str, archive[k]))+"\n" for k in order)
            proc = subprocess.run([binary, mode, *map(str, (first,n,threads,0,rot,100))],
                                  input=lineup, capture_output=True, text=True, check=True)
            _, elapsed, raw = campaign.parse_run(proc, first, n, 200, extra=BASE+(EXTRA if clock else ()))
            if clock:
                ref = previous["R"+key] if batch=="old" else hashes["base"+key]
                if hashlib.sha256(common(raw).encode()).hexdigest()!=ref:
                    raise ValueError("Observer changed outcomes: "+batch+key)
            hashes[batch+key] = parity.save_csv(folder, batch+key+".csv", raw)
            seconds[batch] += elapsed
        print(batch,seconds[batch],flush=True)
    evolve.save(folder/"runs.json",dict(csv_sha256=hashes,engine_seconds=seconds,threads=threads))


def record(row, i):
    r = {k: int(row[f"{k}{i}"]) for k in FIELDS + SITES}
    end = int(row["turn"])
    r["end"] = end
    r["coast"] = int(row[f"coast{i}"])
    if not all(0 <= r[k] <= end for k in FIELDS + SITES):
        raise ValueError("Turn outside game")
    if r["ready"] and not (0 < r["radio"] < r["ready"] and 0 < r["land"] <= r["ready"]):
        raise ValueError("Site without prerequisites")
    for a,b in zip(("radio",)+SITES, SITES+("ready",)):
        if r[b] and (not r[a] or r[b] < r[a] or r[b] <= r["radio"]):
            raise ValueError("Invalid site sequence")
    if r["start"] and not 0 < r["ready"] <= r["start"]:
        raise ValueError("Start without site")
    if r["complete"] and not 0 < r["start"] <= r["complete"]-2:
        raise ValueError("Invalid construction time")
    if r["output"] and not 0 < r["complete"] <= r["output"]:
        raise ValueError("Tourism before completion")
    if r["producing"] > min(end-r["output"]+1, int(row[f"active{i}"])):
        raise ValueError("Too many production turns")
    if r["project"] and not 0 < r["radio"] < r["project"]:
        raise ValueError("Project before research")
    if r["launch"] and not 0 < r["project"] <= r["launch"]:
        raise ValueError("Completion before project")
    for key, total in (("start","starts"), ("complete","built"), ("output","coast"),
                       ("producing","coast")):
        if bool(r[key]) != bool(int(row[f"{total}{i}"])):
            raise ValueError("Event disagrees with cumulative totals")
    if bool(r["lost"]) == bool(int(row[f"alive{i}"])):
        raise ValueError("Survival mismatch")
    return r


def stage(r):
    if not r["radio"]:
        return "no_radio"
    if r["radio"] == r["end"]:
        return "last_turn"
    if not r["land"]:
        return "no_land"
    if not r["ready"]:
        return "no_overlap"
    for key in ("start","complete","output"):
        if not r[key]:
            return "no_"+key
    return "produced"


def stats(values):
    values = list(values)
    if not values:
        return dict(n=0, avg=None, median=None)
    return dict(n=len(values), avg=round(mean(values),5), median=median(values))


def site_stage(r):
    if not r["radio"] or r["radio"]==r["end"]:
        return "no_turn"
    for key in SITES + ("ready",):
        if not r[key]:
            return "no_"+key
    return "ready"


def describe(rows):
    completed = [r for r in rows if r["complete"]]
    return dict(
        sites=Counter(site_stage(r) for r in rows),
        stages=Counter(stage(r) for r in rows),
        milestones={k:stats(r[k] for r in rows if r[k]) for k in FIELDS + SITES if k!="producing"},
        producing=stats(r["producing"] for r in rows),
        positive=stats(r["producing"] for r in rows if r["producing"]),
        window=stats(r["end"]-r["complete"]+1 for r in completed),
        wait=stats(r["start"]-r["ready"] for r in rows if r["start"]),
        immediate=sum(r["start"]>0 and r["start"]==r["ready"] for r in rows),
        construction=stats(r["complete"]-r["start"] for r in completed),
        coast=stats(r["coast"] for r in rows),
        early_site=sum(0 < r["land"] <= r["radio"] for r in rows),
        radio_and_site=sum(bool(r["land"] and r["radio"]) for r in rows),
        bins=[sum(lo<=r["producing"]<=hi for r in rows)
              for lo,hi in ((0,0),(1,5),(6,10),(11,20),(21,200))])


def race(rows):
    # Compare milestones against the eventual science winner's first project,
    # never against the first project of an unrelated seat.
    ref = [winner for _,winner in rows]
    return dict(
        turn=stats(w["end"] for w in ref),
        project=stats(w["project"] for w in ref),
        duration=stats(w["end"]-w["project"]+1 for w in ref),
        launch=stats(w["launch"] for w in ref),
        comparisons={p:{
            k:Counter("missing" if not group[p][k] else
                      "before" if group[p][k]<w["project"] else
                      "same" if group[p][k]==w["project"] else "after"
                      for group,w in rows)
            for k in ("radio","complete")} for p in "BGD"})


def summarize(folder, full):
    info = json.loads((folder/"runs.json").read_text(encoding="utf-8"))
    first,n = FULL if full else QUICK
    by_policy = {p:[] for p in "ABCDEFGH"}
    differences = {p:[[] for _ in range(n)] for p in "BG"}
    science, examples = [], {}
    wins, endings = Counter(), Counter()
    for key,(order,_) in evolve.schedule().items():
        name = "new"+key
        raw = (folder/(name+".csv")).read_bytes()
        if hashlib.sha256(raw).hexdigest()!=info["csv_sha256"][name]:
            raise ValueError("Changed batch")
        for j,row in zip(range(n),csv.DictReader(raw.decode().splitlines()),strict=True):
            if int(row["seed"])!=first+j:
                raise ValueError("Map mismatch")
            group = {p:record(row,i) for i,p in enumerate(order)}
            for p,r in group.items():
                by_policy[p].append(r)
            for p in differences:
                differences[p][j].append(group[p]["producing"]-group["D"]["producing"])
            endings[row["reason"]] += 1
            seat = int(row["winner"])
            if seat>=0:
                wins[order[seat]] += 1
            if row["reason"]=="science":
                winner = group[order[seat]]
                if seat<0 or not winner["launch"] or winner["lost"]:
                    raise ValueError("Science win without projects")
                science.append((group,winner))
                for label,ok in (("both",group["B"]["output"] and group["D"]["output"]),
                                 ("occupied",site_stage(group["G"])=="no_ready"),
                                 ("no_land",stage(group["B"])=="no_land"),
                                 ("no_radio",not group["G"]["radio"])):
                    if ok and label not in examples:
                        examples[label] = dict(seed=first+j,rotation=key,winner=order[seat],
                                               players={p:group[p] for p in "BGD"},project=winner["project"])
    return dict(**info,first=first,maps=n,games=n*16,wins=wins,endings=endings,
                policies={p:describe(rows) for p,rows in by_policy.items()},
                paired={p:resorts.paired(deltas) for p,deltas in differences.items()},
                race=race(science),examples=examples)


def finish(folder, full, replay=False):
    report = summarize(folder,full)
    evolve.save(folder/"summary.json",report)
    if replay:
        ref = scales.read(40)
        for k in ("engine_seconds","threads"):
            ref[k] = report[k]
        if ref!=report:
            raise ValueError("Replay mismatch")
        print("All CSV hashes and estimates match")
    else:
        template = (ROOT/"tools/clock_report.html").read_text(encoding="utf-8")
        (folder/"report.html").write_text(template.replace("__DATA__",json.dumps(report)),encoding="utf-8")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--full",action="store_true")
    group.add_argument("--replay",action="store_true")
    parser.add_argument("--threads",type=int,default=1,choices=range(1,65))
    args = parser.parse_args()
    full = args.full or args.replay
    folder = ROOT/"out"/("resort-clock-replay" if args.replay else "resort-clock-main" if full else "clock")
    collect(folder,args.threads,full)
    finish(folder,full,args.replay)
