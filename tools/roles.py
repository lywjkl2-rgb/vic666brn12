"""Isolate enabling our own or all seven rivals' joint actions at zero bonus."""
import csv
import json
from contextlib import ExitStack

import arena
import campaign
import supply
from lab import PROFILE, ROOT, check_profile

BATCHES = {"anchor": (2100000, 2000), "fresh": (2400000, 12000)}
QUICK = {"anchor": (2350000, 25), "fresh": (2350100, 25)}
ARMS = {"A": (0, "off"), "B": (0, "self"), "C": (0, "others"), "D": (0, "all")}
REFERENCE = {"A": "A", "D": "B"}


def collect(folder, threads, full):
    check_profile(json.loads(PROFILE.read_text(encoding="utf-8")))
    folder.mkdir(exist_ok=True, parents=True)
    previous = json.loads((ROOT/"research/step-14.json").read_text(encoding="utf-8"))
    anchor = previous["batches"]["anchor"]
    if previous["opening"] != vars(arena.load_plans()["53"]) or (
            anchor["seed"], anchor["games_per_arm"]) != BATCHES["anchor"]:
        raise ValueError("Step 14 anchor or policy changed")
    for name, (seed, n) in (BATCHES if full else QUICK).items():
        refs = {}
        if full and name == "anchor":
            refs = {k: anchor["runs"][old] for k, old in REFERENCE.items()}
        supply.run_batch(folder, threads, name, seed, n, ARMS, "ADBC", refs)


def check_opportunities(rows, pairs):
    """In a pair with no affected opportunity, even the non-win columns must match."""
    for key, pair in pairs.items():
        enabled, baseline = (rows[k] for k in key)
        seats = (0,) if key in ("BA", "DC") else range(1, 8)
        eligible = any(int(baseline[f"eligible{i}"]) for i in seats)
        acted = any(int(enabled[f"joint{i}"]) for i in seats)
        if acted != eligible or (not eligible and enabled != baseline):
            raise ValueError(f"Unexpected action or divergent record for {key} at {baseline['seed']}")
        if not eligible:
            pair["no_opportunity"] += 1


def audit(folder, name, batch, outcomes, full):
    if (batch["seed"], batch["games_per_arm"]) != (BATCHES if full else QUICK)[name]:
        raise ValueError("Unexpected Step 15 map range")
    for pair in batch["pairs"].values():
        pair["no_opportunity"] = 0
    with ExitStack() as stack:
        readers = [csv.DictReader(stack.enter_context(
            (folder/f"{name}_{k}.csv").open(encoding="utf-8", newline=""))) for k in ARMS]
        for rows in zip(*readers, strict=True):
            check_opportunities(dict(zip(ARMS, rows)), batch["pairs"])
    batch["overall"] = campaign.paired(*(
        [(r["seed"], r["winner"] == 0) for r in outcomes[key]] for key in "DA"))


def summarize(folder, threads, full):
    return supply.summarize(folder, threads, full, arms=ARMS, version="Frontier Lab 0.15", audit=audit)


def write_report(folder):
    supply.write_report(folder, ARMS, "roles_report.html")


if __name__ == "__main__":
    supply.run_cli(__doc__, "roles", 15, collect, summarize, write_report)
