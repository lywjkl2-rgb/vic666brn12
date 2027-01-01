"""Choose one peacetime training threshold from paired terminal rewards."""
import argparse
from collections import Counter
from dataclasses import astuple
import hashlib
import json
import os
from pathlib import Path
import subprocess

import arena
import campaign
import expansion
import first
import joint
import learn
import recruit
import timing
from lab import PROFILE, ROOT, check_profile

TRAIN = first.TRAIN
BATCHES = {"anchor": (2100000, 2000),
           **{k: (3000000+8000*i, 8000) for i, k in enumerate(TRAIN)},
           "dev": (3100000, 6000), "fresh": (3200000, 16000)}
QUICK = {k: (2950000+100*i, 25) for i, k in enumerate(BATCHES)}
FEATURES = ("turn", "population", "supply", "facilities", "settler", "builder", "guards",
            "barbarians", "raids", "sites", "quality", "hills", "explored", "army",
            "rivals", "nearby", "target_distance", "contacts", "fallen", "culture")
OBS = tuple("obs_"+k for k in FEATURES)
EXTRA = joint.EXTRA + recruit.AUDIT + ("threshold",) + OBS
FIXED = {"4": first.SINGLE, "5": first.ALWAYS}


def view(row):
    return tuple(row[k] for k in OBS)


def simulate(seed, n, key, threads, policy, command="mobilize", extra=(), *, plan=None, declaration=None):
    if plan is None:
        plan = arena.load_plans()["53"]
    rule = policy if declaration is None else declaration
    data = expansion.policy_line(rule)+"\n"+" ".join(map(str, astuple(plan)))+"\n"
    binary = ROOT/"build"/("frontier.exe" if os.name == "nt" else "frontier")
    args = (seed, n, threads, 0, 0, 100, 60, 0, 3)
    result = subprocess.run([binary, command, *map(str, args)], input=data, text=True, capture_output=True)
    if result.returncode:
        raise ValueError(result.stderr.strip())
    rows, seconds, raw = campaign.parse_run(result, seed, n, 200, extra=EXTRA+extra)
    recruit.check(rows, 5 if key == "5" else 4)
    for r in rows:
        x, a = view(r), r["threshold"]
        if not a:
            if any(x):
                raise ValueError("Observation without choice")
        elif not (1 <= x[0] <= r["turn"] and x[2] >= 32 and x[13] < 2 and x[15] <= x[14]
                  and a == 4+learn.predict(policy, x) and r["first_four"] < x[0]
                  and (a != 4 or 0 < r["first_peace_muster"] <= x[0])):
            raise ValueError(f"Invalid decision on map {r['seed']}")
    return rows, seconds, raw


def run(folder, name, key, threads, full, learned=None):
    seed, n = (BATCHES if full else QUICK)[name]
    policy = FIXED.get(key, learned)
    rows, seconds, raw = simulate(seed, n, key, threads, policy)
    stats = campaign.aggregate(rows, seconds, raw)
    counts = Counter(r["threshold"] for r in rows)
    stats.update(seed=seed, now=counts[4], wait=counts[5], no_choice=counts[0])
    if name == "anchor" and full and key in FIXED:
        prev = json.loads((ROOT/"research/step-17.json").read_text(encoding="utf-8"))
        common = "".join(line.rsplit(",", len(OBS)+1)[0]+"\n" for line in raw.splitlines())
        stats["common_sha256"] = hashlib.sha256(common.encode()).hexdigest()
        if stats["common_sha256"] != prev["batches"]["anchor"]["runs"][key]["csv_sha256"]:
            raise ValueError("Step 17 regression")
    (folder/f"{name}_{key}.csv").write_bytes(raw.encode())
    print(name, key, n, stats["win"], dict(counts), flush=True)
    return rows, stats


def paired(now, wait):
    samples = []
    for a, b in zip(now, wait, strict=True):
        if a["seed"] != b["seed"] or view(a) != view(b):
            raise ValueError("Unequal maps or pre-decision inputs")
        if not a["threshold"]:
            if a != b:
                raise ValueError("No-choice game diverged")
        elif (a["threshold"], b["threshold"]) != (4, 5):
            raise ValueError("Incorrect fixed thresholds")
        else:
            samples.append((view(a), int(b["winner"] == 0)-int(a["winner"] == 0)))
    return samples


def fixed(folder, name, threads, full):
    now, a = run(folder, name, "4", threads, full)
    wait, b = run(folder, name, "5", threads, full)
    samples = paired(now, wait)
    counts = Counter(y for x,y in samples)
    return dict(runs={"4": a, "5": b}, decisions=len(samples), only4=counts[-1], only5=counts[1])


def prepare(folder, threads, full):
    check_profile(json.loads(PROFILE.read_text(encoding="utf-8")))
    folder.mkdir(exist_ok=True, parents=True)
    batches = {k: fixed(folder, k, threads, full) for k in ("anchor", *TRAIN, "dev")}
    timing.save(folder/"preparation.json", batches)
    return batches


def read_pair(folder, name, batch, full):
    runs = batch["runs"]
    if any((r["seed"], r["games"]) != (BATCHES if full else QUICK)[name] for r in runs.values()):
        raise ValueError("Unexpected map schedule")
    return [first.read(folder, name, k, runs[k]) for k in FIXED]


def train(folder, batches, full):
    def samples(name):
        return paired(*read_pair(folder, name, batches[name], full))

    def split(group):
        return first.fit(group, FEATURES, FIXED["4"][0])

    groups = [samples(name) for name in TRAIN]
    pooled = split([s for g in groups for s in g])
    candidates = {"pooled": [pooled]*3, "vote": [split(g) for g in groups]}
    dev = samples("dev")
    base = batches["dev"]["runs"]["4"]["win"]
    scores = {k: base + sum(y for x,y in dev if learn.predict(policy, x))
              for k,policy in candidates.items()}
    selected = max(scores, key=scores.get)
    model = dict(version=1, full=full, features=list(FEATURES), opening=vars(arena.load_plans()["53"]),
                 candidates=candidates, dev_wins=scores, selected=selected, policy=candidates[selected])
    timing.save(folder/"model.json", model)
    print("Development", scores, selected, model["policy"], flush=True)
    return model


def audit(now, wait, learned):
    paired(now, wait)
    for a,b,l in zip(now, wait, learned, strict=True):
        if l != (b if l["threshold"] == 5 else a):
            raise ValueError("Learned game differs from selected branch")
    return {k: recruit.compare(learned, rows) for k,rows in zip(FIXED, (now, wait))}


def adopt(pairs):
    return all(pairs[k]["only_first"] > pairs[k]["only_second"] and pairs[k]["p"] < .025
               for k in FIXED)


def evaluate(folder, threads, full, batches, model):
    for name in ("anchor", "fresh"):
        if name == "fresh":
            batches[name] = fixed(folder, name, threads, full)
        b = batches[name]
        now, wait = read_pair(folder, name, b, full)
        learned, b["runs"]["L"] = run(folder, name, "L", threads, full, model["policy"])
        b["pairs"] = audit(now, wait, learned)
        print(name, b["pairs"], flush=True)
        del now, wait, learned
    runs = [r for b in batches.values() for r in b["runs"].values()]
    report = dict(version="Frontier Lab 0.18", full=full, threads=threads,
                  maps=sum(b["runs"]["4"]["games"] for b in batches.values()),
                  games=sum(r["games"] for r in runs),
                  engine_seconds=sum(r["engine_seconds"] for r in runs),
                  bonus=0, societies=True, truces=True, rotation=0, limit=200, priority=[16,60],
                  joint="all", culture_pct=100, pair_cutoff=.025, model=model, batches=batches,
                  adopted=adopt(batches["fresh"]["pairs"]) if full else None)
    timing.save(folder/"summary.json", report)
    return report


def replay_check(report):
    frozen = json.loads((ROOT/"research/step-18.json").read_text(encoding="utf-8"))
    if frozen["model"] != report["model"] or frozen["adopted"] != report["adopted"]:
        raise ValueError("Model or adoption mismatch")
    for name,b in frozen["batches"].items():
        for k,r in b["runs"].items():
            if r["csv_sha256"] != report["batches"][name]["runs"][k]["csv_sha256"]:
                raise ValueError(f"Replay mismatch for {name} {k}")
    print("Model and all CSVs match")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--full", action="store_true")
    mode.add_argument("--replay", action="store_true", help="retrain and verify the published model and CSVs")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--threads", type=int, default=1)
    args = parser.parse_args()
    if not 1 <= args.threads <= 64:
        parser.error("Choose 1..64 threads")
    tag = "mobilize-replay" if args.replay else "mobilize-main" if args.full else "mobilize"
    folder = args.out or ROOT/"out"/tag
    full = args.full or args.replay
    batches = prepare(folder, args.threads, full)
    model = train(folder, batches, full)
    report = evaluate(folder, args.threads, full, batches, model)
    if args.replay:
        replay_check(report)
    else:
        write_report(folder)
        print(folder/"report.html")


def write_report(folder):
    data = json.loads((folder/"summary.json").read_text(encoding="utf-8"))
    policy = data["model"]["policy"]
    # Summarize both fixed outcomes on each side of the frozen decision rule.
    signals = {}
    for name,b in data["batches"].items():
        now, wait = read_pair(folder, name, b, data["full"])
        samples = paired(now, wait)
        sides = signals.setdefault("train" if name in TRAIN else name, [[0,0,0], [0,0,0]])
        for x,y in samples:
            side = sides[learn.predict(policy, x)]
            side[0] += 1
            side[1] += y == -1
            side[2] += y == 1
        if "L" not in b["runs"]:
            continue
        learned = first.read(folder, name, "L", b["runs"]["L"])
        if audit(now, wait, learned) != b["pairs"]:
            raise ValueError("Pair totals do not match")
        b["records"] = [[l["threshold"], int(a["winner"] == 0), int(w["winner"] == 0),
                         a["first_peace_muster"], w["first_peace_muster"],
                         *view(l)] if l["threshold"] else [0, int(a["winner"] == 0)]
                        for a,w,l in zip(now, wait, learned, strict=True)]
    data["signals"] = signals
    template = (ROOT/"tools/mobilize_report.html").read_text(encoding="utf-8")
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    (folder/"report.html").write_text(template.replace("__DATA__", payload), encoding="utf-8")


if __name__ == "__main__":
    main()
