"""Screen early decisions, then train on independent games and test on held-out maps."""
import argparse
import json
import math
from pathlib import Path
import random
import statistics

import arena
import learn
from lab import PROFILE, ROOT, check_profile, dump

TURNS = (0, 10, 20, 30, 50, 70)
EFFECTS = ("route", "scout", "settle", "guard", "army")
FEATURES = learn.FEATURES + ("plains", "groves", "ridges", "camps", "guards",
                             "improvements", "settling", "raids")
OBS = tuple("obs_"+f for f in FEATURES)
CHECKPOINT = ("cities50", "population50", "improvements50", "supply50")
FIXED = {"turn": 20, "effect": "settle", "duration": 20}
CONTROL = learn.ARMS["culture"]
CHANGE = learn.ARMS["science"]
EVAL = {"base": (1500000, 5000), "finalists": (1510000, 2000)}


def save(path, data):
    path.write_text(dump(data)+"\n", encoding="utf-8")


def run_arm(folder, key, seed, n, threads, turn, effect, policy, case="base"):
    rows, stats = learn.rollout(folder, key, seed, n, threads, case, 100, policy,
                                timing=(turn, EFFECTS.index(effect)), obs=OBS)
    stats.update(turn=turn, effect=effect)
    return rows, stats


def observations(rows):
    return [tuple(r[k] for k in OBS) for r in rows]


def select(records):
    return max(records, key=lambda r: (r["room"], r["only_first"], -r["turn"],
                                       -EFFECTS.index(r["effect"])))


def screen(folder, threads, full):
    check_profile(json.loads(PROFILE.read_text(encoding="utf-8")))
    folder.mkdir(exist_ok=True, parents=True)
    seed, n = (1300000, 2000) if full else (990000, 12)
    runs, views, records = {}, {}, []
    outcomes = None
    for t in TURNS:
        tag = f"scan_{t}_"
        base, runs[tag+"base"] = run_arm(folder, tag+"base", seed, n, threads, t, "route", CONTROL)
        # Holding the 53 policy must give exactly the same terminal states at every time.
        terminal = [{k: v for k,v in r.items() if k not in OBS and k != "action"} for r in base]
        if outcomes is not None and outcomes != terminal:
            raise ValueError("Baseline changed across decision times")
        outcomes = terminal
        active = [r for r in base if r["action"] >= 0]
        views[t] = dict(decisions=len(active), **{
            f: round(statistics.mean(r["obs_"+f] for r in active), 3)
            for f in ("explored", "towns", "ridges", "groves", "contacts", "warnings",
                      "labs", "theatres", "improvements")})
        before = observations(base)
        for effect in EFFECTS:
            key = tag+effect
            rows, runs[key] = run_arm(folder, key, seed, n, threads, t, effect, CHANGE)
            if observations(rows) != before:
                raise ValueError("Pre-decision observations differ")
            pair = learn.compare(rows, base)
            a, b = pair["only_first"], pair["only_second"]
            records.append(dict(turn=t, effect=effect, flips=a+b, room=min(a,b), **pair))
        print("screen", t, [(r["effect"], r["only_first"], r["only_second"])
                            for r in records[-len(EFFECTS):]], flush=True)
    picks = {group: select(r for r in records if (r["effect"]=="route")==route)
             for group, route in (("route", True), ("opening", False))}
    report = dict(maps=n, seed=seed, runs=runs, views=views, records=records, picks=picks)
    save(folder/"screen.json", report)
    return report


def train(folder, threads, full, picks):
    seed, n = (1400000, 6000) if full else (991000, 48)
    runs, policies = {}, {}
    for group, pick in picks.items():
        turn, effect = pick["turn"], pick["effect"]
        voters = []
        for i, coin in enumerate(learn.COINS):
            rng = random.Random(coin)
            coins = "".join(str(rng.getrandbits(1)) for _ in range(n))
            name = f"train_{group}_{coin}"
            rows, runs[name] = run_arm(folder, name, seed+i*n, n, threads, turn, effect, coins)
            samples = [(x, r["action"], learn.score2(r)) for x,r in zip(observations(rows), rows)
                       if r["action"] >= 0]
            voters.append(learn.fit(samples))
        policies[group] = dict(turn=turn, effect=effect, voters=voters)
        print(group, policies[group], flush=True)
    model = dict(version=1, features=FEATURES, opening=vars(arena.load_plans()["53"]),
                 coins=learn.COINS, full=full, policies=policies, fixed=FIXED)
    save(folder/"model.json", model)
    save(folder/"training.json", runs)
    return runs


def load_model(path):
    model = json.loads(path.read_text(encoding="utf-8"))
    if (model.get("fixed") != FIXED or model["version"] != 1 or tuple(model["features"]) != FEATURES
            or model["opening"] != vars(arena.load_plans()["53"])
            or set(model["policies"]) != {"route", "opening"}):
        raise ValueError("Incompatible timing model")
    for key, policy in model["policies"].items():
        if (policy["turn"] not in TURNS or policy["effect"] not in EFFECTS
                or (policy["effect"] == "route") != (key == "route") or len(policy["voters"]) != 3):
            raise ValueError("Invalid timing policy")
        for f, cut, above in policy["voters"]:
            if not (0 <= f < len(OBS) and -1000000 <= cut <= 1000000 and above in (0, 1)):
                raise ValueError("Invalid vote")
    return model


def exact_p(a, b):
    """Two-sided exact sign test on discordant paired wins."""
    n = a+b
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, i) for i in range(min(a,b)+1))
    return min(1.0, 2*tail/(1 << n))


def contrast(a, b):
    pair = learn.compare(a, b)
    pair["p"] = exact_p(pair["only_first"], pair["only_second"])
    return pair


def test_maps(full, case):
    if full:
        return EVAL[case]
    return (992000 if case == "base" else 993000), 25


def evaluate(folder, threads, model):
    results = {}
    for case in EVAL:
        seed, n = test_maps(model["full"], case)
        results[case] = {}
        for group, p in model["policies"].items():
            arms, runs = {}, {}
            for name, rule in (("control", CONTROL), ("change", CHANGE), ("learned", p["voters"])):
                key = f"{case}_{group}_{name}"
                arms[name], runs[name] = run_arm(folder, key, seed, n, threads,
                                                  p["turn"], p["effect"], rule, case)
            if observations(arms["control"]) != observations(arms["change"]):
                raise ValueError("Mismatched observations")
            for c, v, l in zip(arms["control"], arms["change"], arms["learned"], strict=True):
                if l != (v if l["action"] == 1 else c):
                    raise ValueError("Learned decision diverged from selected arm")
            vs = {name: contrast(arms["learned"], arms[name]) for name in ("control", "change")}
            passes = case == "base" and all(x["win_difference_pp"]>0 and x["p"]<0.0125
                                             for x in vs.values())
            results[case][group] = dict(runs=runs, vs=vs, passes_primary=passes,
                                        fixed=contrast(arms["change"], arms["control"]))
            print(case, group, [r["win"] for r in runs.values()], vs, flush=True)
    return results


def confirm(folder, threads, full):
    # An additional fixed-policy replication, on maps reserved after screening.
    report = {}
    checkpoint = CHECKPOINT
    for i, case in enumerate(EVAL):
        seed, n = ((1520000+i*10000, (5000, 2000)[i]) if full else (994000+i*1000, 25))
        arms, runs = {}, {}
        for name, policy in (("control", CONTROL), ("change", CHANGE)):
            key = f"confirm_{case}_{name}"
            rows, stats = learn.rollout(folder, key, seed, n, threads, case, 100, policy,
                                        timing=(FIXED["turn"], EFFECTS.index(FIXED["effect"])), obs=OBS, audit=checkpoint)
            if any(r["turn"] < 50 for r in rows):
                raise ValueError("Game ended before checkpoint")
            stats.update(turn=FIXED["turn"], effect=FIXED["effect"], progress={
                c: statistics.mean(r[c] for r in rows) for c in checkpoint})
            arms[name], runs[name] = rows, stats
        if observations(arms["control"]) != observations(arms["change"]):
            raise ValueError("Mismatched confirmation observations")
        pair = contrast(arms["change"], arms["control"])
        report[case] = dict(runs=runs, pair=pair, improved=pair["win_difference_pp"]>0 and pair["p"]<0.025)
        print("confirm", case, pair, flush=True)
    return report


def add_confirmation(folder, report, confirmation):
    runs = [r for case in confirmation.values() for r in case["runs"].values()]
    report["confirmation"] = confirmation
    report["games"] += sum(r["games"] for r in runs)
    report["engine_seconds"] += sum(r["engine_seconds"] for r in runs)
    save(folder/"summary.json", report)
    return report


def finish(folder, threads, full, scan):
    training = train(folder, threads, full, scan["picks"])
    model = load_model(folder/"model.json")
    results = evaluate(folder, threads, model)
    runs = list(scan["runs"].values())+list(training.values())
    runs.extend(r for case in results.values() for group in case.values() for r in group["runs"].values())
    report = dict(version="Frontier Lab 0.10", full=full, threads=threads, limit=200, bonus=30,
                  duration=20, societies=True, truces=True, screening=scan, training=training,
                  training_decisions=sum(r["decisions"] for r in training.values()), model=model,
                  evaluation=results, games=sum(r["games"] for r in runs),
                  engine_seconds=sum(r["engine_seconds"] for r in runs))
    return add_confirmation(folder, report, confirm(folder, threads, full))


def replay(folder, threads, path):
    model = load_model(path)
    seed, n = test_maps(model["full"], "base")
    folder.mkdir(exist_ok=True, parents=True)
    for group,p in model["policies"].items():
        _, stats = run_arm(folder, "replay_"+group, seed, n, threads,
                           p["turn"], p["effect"], p["voters"])
        print(group, stats["win"], stats["csv_sha256"])
    seed, n = (1520000, 5000) if model["full"] else (994000, 25)
    _, stats = learn.rollout(folder, "replay_fixed", seed, n, threads, "base", 100, CHANGE,
                             timing=(FIXED["turn"], EFFECTS.index(FIXED["effect"])),
                             obs=OBS, audit=CHECKPOINT)
    print("fixed", stats["win"], stats["csv_sha256"])


def write_report(folder):
    template = (ROOT/"tools/timing_report.html").read_text(encoding="utf-8")
    report = json.loads((folder/"summary.json").read_text(encoding="utf-8"))
    payload = json.dumps(report, ensure_ascii=False).replace("<", r"\u003c")
    (folder/"report.html").write_text(template.replace("__DATA__", payload), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--threads", type=int, default=1)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--full", action="store_true")
    mode.add_argument("--replay", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if not 1 <= args.threads <= 64:
        parser.error("Choose 1..64 threads")
    check_profile(json.loads(PROFILE.read_text(encoding="utf-8")))
    if args.replay:
        return replay(args.out or ROOT/"out/timing-replay", args.threads, args.replay)
    folder = args.out or ROOT/("out/timing-main" if args.full else "out/timing")
    scan = screen(folder, args.threads, args.full)
    finish(folder, args.threads, args.full, scan)
    write_report(folder)
    print(folder/"report.html")


if __name__ == "__main__":
    main()
