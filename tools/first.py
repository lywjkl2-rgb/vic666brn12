"""Learn the first joint civilian decision from paired terminal rewards."""
import argparse
from collections import Counter
import csv
from dataclasses import astuple
import hashlib
import json
import os
from pathlib import Path
import subprocess

import arena
import campaign
import expansion
import joint
import learn
import opportunity
import timing
from lab import PROFILE, ROOT, check_profile

TRAIN = ("train1", "train2", "train3")
BATCHES = {"anchor": (2100000, 2000),
           **{k: (2500000+6000*i, 6000) for i, k in enumerate(TRAIN)},
           "dev": (2600000, 4000), "fresh": (2700000, 12000)}
QUICK = {k: (2450000+100*i, 25) for i, k in enumerate(BATCHES)}
FEATURES = opportunity.FEATURES
OBS = tuple("first_obs_"+k for k in FEATURES)
EXTRA = joint.EXTRA + ("first_action",) + OBS
ALWAYS = [[0, -1, 1]]*3
SINGLE = [[0, -1, 0]]*3


def observation(row):
    return tuple(row[k] for k in OBS)


def check(row, key, policy):
    x, a, n = observation(row), row["first_action"], row["eligible0"]
    if n == 0:
        if a != -1 or any(x):
            raise ValueError("Decision without an opportunity")
    elif not (16 <= x[-4] <= min(120, row["turn"]) and x[-1] == int(x[-4] <= 60)
              and x[2] >= 48 and 0 < x[0] < 6 and x[3] < x[0] and not x[4] and not x[5]
              and x[11] > 0 and x[-3] >= 4 and x[-2] in (2, 3)
              and a == learn.predict(policy, x)):
        raise ValueError(f"Invalid first decision on map {row['seed']}")
    for i in range(8):
        eligible = row[f"eligible{i}"]
        expected = eligible if i else (0 if key == "C" else n-int(a == 0))
        if not 0 <= eligible <= min(120, row["turn"])-15 or row[f"joint{i}"] != expected:
            raise ValueError("Unexpected joint action count")


def run(folder, name, key, threads, full, learned=None):
    seed, n = (BATCHES if full else QUICK)[name]
    policy = {"C": SINGLE, "D": ALWAYS, "F": SINGLE, "L": learned}[key]
    binary = ROOT/"build"/("frontier.exe" if os.name == "nt" else "frontier")
    args = (seed, n, threads, 0, 0, 100, 60, 0, 2 if key == "C" else 3)
    plan = arena.load_plans()["53"]
    data = expansion.policy_line(policy)+"\n"+" ".join(map(str, astuple(plan)))+"\n"
    process = subprocess.run([binary, "first", *map(str, args)], input=data, text=True, capture_output=True)
    if process.returncode:
        raise ValueError(process.stderr.strip())
    rows, seconds, raw = campaign.parse_run(process, seed, n, 200, extra=EXTRA)
    for row in rows:
        check(row, key, policy)
    stats = campaign.aggregate(rows, seconds, raw)
    counts = Counter(r["first_action"] for r in rows)
    stats.update(seed=seed, no_choice=counts[-1], single=counts[0], both=counts[1],
                 joint_total=sum(r["joint0"] for r in rows))
    if name == "anchor" and full and key in "CD":
        previous = json.loads((ROOT/"research/step-15.json").read_text(encoding="utf-8"))
        common = "".join(line.rsplit(",", len(OBS)+1)[0]+"\n" for line in raw.splitlines())
        stats["common_sha256"] = hashlib.sha256(common.encode()).hexdigest()
        if (previous["opening"] != vars(plan) or
                stats["common_sha256"] != previous["batches"]["anchor"]["runs"][key]["csv_sha256"]):
            raise ValueError("Step 15 regression")
    (folder/f"{name}_{key}.csv").write_bytes(raw.encode())
    print(name, key, n, stats["win"], counts[0], counts[1], flush=True)
    return rows, stats


def paired_samples(both, single):
    samples = []
    for d, f in zip(both, single, strict=True):
        if d["seed"] != f["seed"] or observation(d) != observation(f):
            raise ValueError("Unpaired maps or unequal pre-decision observations")
        if d["first_action"] == -1:
            if d != f:
                raise ValueError("No-choice game diverged")
        elif (d["first_action"], f["first_action"]) != (1, 0):
            raise ValueError("Incorrect training branches")
        else:
            samples.append((observation(d), int(d["winner"] == 0)-int(f["winner"] == 0)))
    return samples


def prepare(folder, threads, full):
    check_profile(json.loads(PROFILE.read_text(encoding="utf-8")))
    folder.mkdir(exist_ok=True, parents=True)
    batches = {}
    for name in ("anchor", *TRAIN, "dev"):
        runs, rows = {}, {}
        for key in ("CD" if name == "anchor" else "DF"):
            rows[key], runs[key] = run(folder, name, key, threads, full)
        samples = paired_samples(rows["D"], rows["C" if name == "anchor" else "F"])
        batches[name] = dict(runs=runs)
        if name != "anchor":
            counts = Counter(y for _, y in samples)
            batches[name].update(decisions=len(samples), only_D=counts[1], only_F=counts[-1])
            print(name, "paired wins", counts[1], counts[-1], flush=True)
    timing.save(folder/"preparation.json", batches)


def fit(samples, features=FEATURES, fallback=ALWAYS[0]):
    """Find the split with highest paired return, relative to always taking F."""
    if not any(y for _, y in samples):
        return fallback
    total = sum(y for _, y in samples)
    best = None
    answer = fallback
    for index in range(len(features)):
        counts, rewards = Counter(), Counter()
        for x, y in samples:
            counts[x[index]] += 1
            rewards[x[index]] += y
        left = gain = 0
        for cut in sorted(counts):
            left += counts[cut]
            gain += rewards[cut]
            if min(left, len(samples)-left)*10 < len(samples):
                continue
            for above, value in enumerate((gain, total-gain)):
                if best is None or value > best:
                    best = value
                    answer = [index, cut, above]
    return answer


def read(folder, name, key, stats):
    path = folder/f"{name}_{key}.csv"
    if hashlib.sha256(path.read_bytes()).hexdigest() != stats["csv_sha256"]:
        raise ValueError("CSV changed")
    with path.open(encoding="utf-8", newline="") as stream:
        rows = [{k: v if k == "reason" else int(v) for k, v in r.items()}
                for r in csv.DictReader(stream)]
    if len(rows) != stats["games"] or any(r["seed"] != stats["seed"]+i for i,r in enumerate(rows)):
        raise ValueError("Unexpected seed order")
    return rows


def train(folder, full):
    batches = json.loads((folder/"preparation.json").read_text(encoding="utf-8"))

    def samples(name):
        runs = batches[name]["runs"]
        if any((r["seed"], r["games"]) != (BATCHES if full else QUICK)[name] for r in runs.values()):
            raise ValueError("Unscheduled training or development maps")
        return paired_samples(*(read(folder, name, k, runs[k]) for k in "DF"))

    groups = [samples(name) for name in TRAIN]
    pooled = fit([s for group in groups for s in group])
    candidates = {"pooled": [pooled]*3, "vote": [fit(group) for group in groups]}
    dev = samples("dev")
    base = batches["dev"]["runs"]["F"]["win"]
    scores = {k: base + sum(y for x,y in dev if learn.predict(policy,x))
              for k,policy in candidates.items()}
    selected = max(scores, key=scores.get)
    model = dict(version=1, full=full, features=FEATURES, opening=vars(arena.load_plans()["53"]),
                 candidates=candidates, dev_wins=scores, selected=selected, policy=candidates[selected])
    print("Development", scores, selected, model["policy"], flush=True)
    timing.save(folder/"model.json", model)


def load_model(path, full):
    model = json.loads(path.read_text(encoding="utf-8"))
    if (model["version"] != 1 or model["full"] is not full or tuple(model["features"]) != FEATURES
            or model["opening"] != vars(arena.load_plans()["53"])
            or model["selected"] not in ("pooled", "vote")
            or model["policy"] != model["candidates"][model["selected"]] or len(model["policy"]) != 3):
        raise ValueError("Incompatible first decision model")
    for f, cut, above in model["policy"]:
        if (any(type(z) is not int for z in (f, cut, above)) or not 0 <= f < len(FEATURES)
                or not -1000000 <= cut <= 1000000 or above not in (0, 1)):
            raise ValueError("Invalid policy split")
    return model


def audit(rows):
    paired_samples(rows["D"], rows["C"])
    samples = paired_samples(rows["D"], rows["F"])
    for d,f,l in zip(rows["D"], rows["F"], rows["L"], strict=True):
        if l != (f if l["first_action"] == 0 else d):
            raise ValueError("Learned game differs from the selected branch")
    differences = Counter(y for _,y in samples)
    return dict(decisions=len(samples), only_D=differences[1], only_F=differences[-1],
                pairs={k: timing.contrast(rows[k[0]], rows[k[1]]) for k in ("LD","LC","LF","FD","CD")})


def evaluate(folder, threads, full, replay=False):
    folder.mkdir(exist_ok=True, parents=True)
    check_profile(json.loads(PROFILE.read_text(encoding="utf-8")))
    model_path = ROOT/"research/step-16-model.json" if replay else folder/"model.json"
    model = load_model(model_path, full)
    if replay:
        frozen = json.loads((ROOT/"research/step-16.json").read_text(encoding="utf-8"))
        if frozen["model"] != model:
            raise ValueError("Frozen model mismatch")
        batches = {}
    else:
        batches = json.loads((folder/"preparation.json").read_text(encoding="utf-8"))
    for name in ("anchor", "fresh"):
        rows = {}
        runs = batches.setdefault(name, {"runs": {}})["runs"]
        for k in "CDFL":
            if k in runs:
                rows[k] = read(folder, name, k, runs[k])
            else:
                rows[k], runs[k] = run(folder, name, k, threads, full, model["policy"])
            if replay and runs[k]["csv_sha256"] != frozen["batches"][name]["runs"][k]["csv_sha256"]:
                raise ValueError(f"Replay mismatch for {name} {k}")
        batches[name].update(audit(rows))
    pair = batches["fresh"]["pairs"]["LD"]
    runs = [r for batch in batches.values() for r in batch["runs"].values()]
    result = dict(version="Frontier Lab 0.16", full=full, replay=replay, threads=threads,
                  games=sum(r["games"] for r in runs), engine_seconds=sum(r["engine_seconds"] for r in runs),
                  maps=sum(next(iter(b["runs"].values()))["games"] for b in batches.values()),
                  model=model, bonus=0, priority=[16,60], civilian_window=[16,120],
                  societies=True, truces=True, limit=200, rotation=0, culture_pct=100,
                  primary="fresh/LD", adopted=full and pair["win_difference_pp"]>0 and pair["p"]<.05,
                  batches=batches)
    timing.save(folder/"summary.json", result)
    return result


def write_report(folder):
    data = json.loads((folder/"summary.json").read_text(encoding="utf-8"))
    # Post-selection diagnostic only. This never enters training or model selection.
    policy = data["model"]["policy"]
    indices = sorted({f for f, _, _ in policy})
    for name in (*TRAIN, "dev"):
        batch = data["batches"][name]
        samples = paired_samples(*(read(folder, name, k, batch["runs"][k]) for k in "DF"))
        chosen = Counter(y for x,y in samples if not learn.predict(policy, x))
        batch["selected_gains"] = chosen[-1]
        batch["selected_losses"] = chosen[1]
    for name in ("anchor", "fresh"):
        batch = data["batches"][name]
        batch["flags"] = {}
        for key, stats in batch["runs"].items():
            rows = read(folder, name, key, stats)
            batch["flags"][key] = "".join("1" if r["winner"] == 0 else "0" for r in rows)
            if key == "L":
                batch["choices"] = "".join(str(r["first_action"]+1) for r in rows)
                batch["turns"] = [r["first_obs_turn"] for r in rows]
                batch["inputs"] = {f: [r[OBS[f]] for r in rows] for f in indices}
    template = (ROOT/"tools/first_report.html").read_text(encoding="utf-8")
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    (folder/"report.html").write_text(template.replace("__DATA__", payload), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--full", action="store_true")
    mode.add_argument("--replay", action="store_true", help="verify the eight evaluation CSVs")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--threads", type=int, default=1)
    args = parser.parse_args()
    if not 1 <= args.threads <= 64:
        parser.error("Choose 1..64 threads")
    tag = "first-replay" if args.replay else "first-main" if args.full else "first"
    folder = args.out or ROOT/"out"/tag
    if args.replay:
        evaluate(folder, args.threads, True, replay=True)
        print("All eight evaluation CSVs match")
    else:
        prepare(folder, args.threads, args.full)
        train(folder, args.full)
        evaluate(folder, args.threads, args.full)
        write_report(folder)
        print(folder/"report.html")


if __name__ == "__main__":
    main()
