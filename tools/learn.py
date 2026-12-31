"""Train and evaluate a single-decision contextual bandit in Frontier Lab."""
import argparse
from dataclasses import astuple, replace
import hashlib
import json
import os
from pathlib import Path
import random
import subprocess

import arena
import campaign
from lab import PROFILE, ROOT, check_profile, dump

FEATURES = ("towns", "population", "supply", "wars", "rivals", "warnings", "explored",
            "contacts", "knowledge", "culture", "labs", "theatres", "science_eta",
            "culture_eta", "eta_gap")
OBS = tuple("obs_"+name for name in FEATURES)
COINS = (17, 43, 89)
ARMS = {"culture": [(0, -1, 0)]*3, "science": [(0, -1, 1)]*3,
        "eta": [(FEATURES.index("eta_gap"), 0, 1)]*3}
# Distinct maps for each condition, voter and stage. Tiny checks use a separate bank.
EVAL = {"dev": (1100000, 1500, "base", 100), "main": (1200000, 5000, "base", 100),
        "finalists": (1210000, 2000, "finalists", 100),
        "low": (1220000, 2000, "base", 90), "high": (1230000, 2000, "base", 110)}


def score2(row):
    return {"win": 2, "draw": 1, "timeout": 1, "loss": 0}[campaign.outcome(row)]


def predict(voters, x):
    return int(sum((x[f] > cut) == above for f, cut, above in voters) >= 2)


def fit(samples):
    """Maximize inverse-propensity weighted return for one split; p(action)=1/2."""
    if not samples:
        raise ValueError("no decisions to train on")
    # Each matching event contributes 2*score, nonmatches contribute zero.
    totals = [sum(reward for _, a, reward in samples if a == arm) for arm in (0, 1)]
    best = max(totals)
    split = (0, -1, int(totals[1] > totals[0]))
    minimum = max(1, len(samples)//20)
    for f in range(len(samples[0][0])):
        values = sorted((x[f], a, reward) for x, a, reward in samples)
        left = [0, 0]
        for i, (cut, arm, reward) in enumerate(values[:-1], 1):
            left[arm] += reward
            if i < minimum or len(values)-i < minimum or cut == values[i][0]:
                continue
            for above in (0, 1):
                value = left[1-above] + totals[above] - left[above]
                if value > best:
                    best, split = value, (f, cut, above)
    return split


def rollout(folder, name, seed, maps, threads, case, pct, policy, opening="53", *, timing=None, obs=OBS, audit=()):
    plans = arena.load_plans()
    plans["balanced"] = replace(plans["53"], science_pct=50)
    rivals, bonus, rotation = arena.CASES[case]
    seats = (opening,)+rivals
    binary = ROOT / "build" / ("frontier.exe" if os.name == "nt" else "frontier")
    args = [binary, "choice", *map(str, (seed, maps, threads, bonus, rotation, pct))]
    turn = 70
    if timing is not None:
        turn, effect = timing
        args[1] = "timing50" if audit else "timing"
        args.extend((str(turn), str(effect)))
    if isinstance(policy, str):
        line = "coins "+policy
    else:
        line = "vote "+" ".join(str(z) for split in policy for z in split)
    data = line+"\n"+"".join(" ".join(map(str, astuple(plans[k])))+"\n" for k in seats)
    result = subprocess.run(args, input=data, text=True, capture_output=True)
    if result.returncode:
        raise ValueError(result.stderr.strip())
    rows, seconds, raw = campaign.parse_run(result, seed, maps, 200, extra=("action",)+obs+audit)
    for i, r in enumerate(rows):
        if r["action"] == -1:
            if (r["turn"] > turn and not 0 < r["eliminated"] <= turn) or any(r[k] for k in obs):
                raise ValueError("Missing decision")
            continue
        x = tuple(r[k] for k in obs)
        action = int(policy[i]) if isinstance(policy, str) else predict(policy, x)
        if action != r["action"] or r["turn"] <= turn or not x[0]:
            raise ValueError("Unexpected action")
    (folder / (name+".csv")).write_bytes(raw.encode())
    stats = campaign.aggregate(rows, seconds, raw)
    stats.update(seed=seed, case=case, culture_pct=pct, seats=seats,
                 decisions=sum(r["action"] >= 0 for r in rows),
                 switches=sum(r["action"] == 1 for r in rows),
                 score_pct=50*sum(map(score2, rows))/maps)
    return rows, stats


def train(folder, threads, full, opening="53"):
    profile = json.loads(PROFILE.read_text(encoding="utf-8"))
    check_profile(profile)
    folder.mkdir(parents=True, exist_ok=True)
    runs, voters = {}, []
    maps = 2000 if full else 12
    for i, coin in enumerate(COINS):
        rng = random.Random(coin)
        samples = []
        for j, case in enumerate(("base", "mixed")):
            for k, pct in enumerate((90, 100, 110)):
                idx = 6*i+3*j+k
                seed = (1000000 if full else 940000)+idx*maps
                key = f"train_{coin}_{case}_{pct}"
                actions = "".join(str(rng.getrandbits(1)) for _ in range(maps))
                rows, runs[key] = rollout(folder, key, seed, maps, threads, case, pct, actions, opening)
                samples.extend((tuple(r[c] for c in OBS), r["action"], score2(r))
                               for r in rows if r["action"] >= 0)
        voters.append(fit(samples))
    model = dict(format=1, turn=70, opening=opening, features=FEATURES, voters=voters,
                 exploration_seeds=COINS, full=full, profile_id=profile["id"],
                 policy_hash=hashlib.sha256(arena.POLICY.read_text(encoding="utf-8").encode()).hexdigest())
    (folder / "training.json").write_text(dump(runs)+"\n", encoding="utf-8")
    (folder / "model.json").write_text(dump(model)+"\n", encoding="utf-8")
    return model


def load_model(path):
    model = json.loads(path.read_text(encoding="utf-8"))
    if (model["format"] != 1 or model["turn"] != 70 or tuple(model["features"]) != FEATURES
            or model["opening"] not in ("53", "balanced")
            or model["policy_hash"] != hashlib.sha256(arena.POLICY.read_text(encoding="utf-8").encode()).hexdigest()
            or model["profile_id"] != json.loads(PROFILE.read_text(encoding="utf-8"))["id"]
            or len(model["voters"]) != 3):
        raise ValueError("Incompatible policy")
    for f, cut, above in model["voters"]:
        if not (0 <= f < len(FEATURES) and -1000000 <= cut <= 1000000 and above in (0, 1)):
            raise ValueError("Invalid split")
    return model


def compare(a, b):
    return campaign.paired(*[[(r["seed"], r["winner"] == 0) for r in rows] for rows in (a, b)])


def check_branches(data):
    # Post-game integrity check only. No evaluation rows reach the trainer.
    for culture, science, eta, learned in zip(*(data[k] for k in (*ARMS, "learned")), strict=True):
        if any(culture[c] != science[c] for c in OBS):
            raise ValueError("Opening changed before decision")
        for row in (eta, learned):
            if row != (science if row["action"] == 1 else culture):
                raise ValueError("Policy execution did not reproduce its chosen branch")


def evaluate(folder, threads, model, key):
    seed, maps, case, pct = EVAL[key]
    if not model["full"]:
        seed, maps = 950000+100*list(EVAL).index(key), 25
    data, runs = {}, {}
    for name, voters in dict(**ARMS, learned=model["voters"]).items():
        data[name], runs[name] = rollout(folder, key+"_"+name, seed, maps, threads, case, pct,
                                         voters, model["opening"])
    check_branches(data)
    result = dict(runs=runs, vs={k: compare(data["learned"], data[k]) for k in ARMS},
                  science_vs_culture=compare(data["science"], data["culture"]))
    if key == "main" and model["opening"] == "53":
        import search
        batches, seconds = search.run_batch([arena.load_plans()["53"]], seed, maps, threads)
        for old, new in zip(batches[0], data["culture"], strict=True):
            if any(old[k] != new[k] for k in old.keys() & new.keys()):
                raise ValueError("Culture control differs from frozen 53")
        result["original_53_audit"] = dict(games=maps, seconds=seconds)
    return data["learned"], data["culture"], result


def summarize(folder, threads, full):
    paths = {"53": folder, "balanced": folder / "balanced"}
    models = {k: load_model(p / "model.json") for k, p in paths.items()}
    if any(m["opening"] != k or m["full"] != full for k, m in models.items()):
        raise ValueError("Mismatched training configuration")
    training = {k: json.loads((p / "training.json").read_text(encoding="utf-8")) for k,p in paths.items()}
    results = {}
    for key in EVAL:
        learned, controls, result = {}, {}, {}
        for k, p in paths.items():
            learned[k], controls[k], result[k] = evaluate(p, threads, models[k], key)
        result["balanced_vs_53_learned"] = compare(learned["balanced"], learned["53"])
        result["balanced_vs_original"] = compare(learned["balanced"], controls["53"])
        results[key] = result
        print(key, result["53"]["vs"]["culture"], result["balanced"]["vs"]["culture"], flush=True)
    all_runs = [r for group in training.values() for r in group.values()]
    train_games = sum(r["games"] for r in all_runs)
    train_decisions = sum(r["decisions"] for r in all_runs)
    all_runs.extend(r for test in results.values() for k in paths for r in test[k]["runs"].values())
    summary = dict(version="Frontier Lab 0.9", threads=threads, full=full, models=models,
                   training=training, evaluation=results, bonus=30, limit=200, societies=True,
                   truces=True, training_games=train_games, training_decisions=train_decisions,
                   games=sum(r["games"] for r in all_runs),
                   engine_seconds=sum(r["engine_seconds"] for r in all_runs))
    (folder / "summary.json").write_text(dump(summary)+"\n", encoding="utf-8")
    return summary


def write_report(folder):
    template = (ROOT / "tools/learn_report.html").read_text(encoding="utf-8")
    report = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
    payload = json.dumps(report, ensure_ascii=False).replace("<", r"\u003c")
    (folder / "report.html").write_text(template.replace("__DATA__", payload), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--threads", type=int, default=1)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--replay", type=Path, help="Replay a frozen model on the main maps")
    args = parser.parse_args()
    if not 1 <= args.threads <= 64:
        parser.error("Choose 1..64 threads")
    check_profile(json.loads(PROFILE.read_text(encoding="utf-8")))
    if args.replay:
        folder = args.out or ROOT / "out/learn-replay"
        folder.mkdir(exist_ok=True, parents=True)
        model = load_model(args.replay)
        seed, maps, case, pct = EVAL["main"]
        if not model["full"]:
            seed, maps = 950100, 25
        _, stats = rollout(folder, "replay", seed, maps, args.threads, case, pct,
                           model["voters"], model["opening"])
        print(dump(stats))
        return
    folder = args.out or ROOT / ("out/learn-main" if args.full else "out/learn")
    train(folder, args.threads, args.full)
    train(folder / "balanced", args.threads, args.full, "balanced")
    summarize(folder, args.threads, args.full)
    write_report(folder)
    print(folder / "report.html")


if __name__ == "__main__":
    main()
