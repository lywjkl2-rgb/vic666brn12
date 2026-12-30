"""Compare reference player records with the batch at the same turn boundary."""
import argparse
import csv
import json
import statistics as stats
from pathlib import Path
from lab import check_profile, dump

FIELDS = ("profile_id", "game_build", "run_id", "turn", "cities", "population",
          "contacts", "second_city", "joined")


def compare(summary, source):
    profile = summary["profile"]
    check_profile(profile)
    reader = csv.DictReader(source)
    extended = tuple(reader.fieldnames or ()) == FIELDS + ("first_war",)
    war = []
    if not extended and tuple(reader.fieldnames or ()) != FIELDS:
        raise ValueError(f"Expected exactly {','.join(FIELDS)}")
    rows = []
    seen = set()
    build = None
    turn = summary["on"]["rounds"]
    for i, row in enumerate(reader, 2):
        if extended:
            first = row.pop("first_war")
            if first is None or (first and not 0 <= int(first) <= turn):
                raise ValueError(f"Row {i}: invalid war turn")
            if first:
                war.append(int(first))
        if None in row or not all(v and v.strip() for v in row.values()):
            raise ValueError(f"Row {i}: extra or missing data")
        if row["profile_id"] != profile["id"] or int(row["turn"]) != turn:
            raise ValueError(f"Row {i}: mismatched profile or turn")
        build = build or row["game_build"]
        if row["game_build"] != build or row["run_id"] in seen:
            raise ValueError(f"Row {i}: mixed builds or repeated match")
        seen.add(row["run_id"])
        r = {k: int(row[k]) for k in FIELDS[4:]}
        if not (0 <= r["cities"] <= r["population"] and 0 <= r["contacts"] <= 12
                and 0 <= r["second_city"] <= turn and r["joined"] in (0, 1)):
            raise ValueError(f"Row {i}: invalid observation")
        if not r["cities"] and r["population"]:
            raise ValueError(f"Row {i}: population without a city")
        if r["cities"] >= 2 and not r["second_city"]:
            raise ValueError(f"Row {i}: missing second city turn")
        rows.append(r)
    if not rows:
        raise ValueError("No observations. The empty template contains no evidence.")
    sim = summary["on"]
    measured = {k: stats.mean(r[k] for r in rows) for k in ("cities", "population", "contacts")}
    measured["settled_pct"] = 100 * stats.mean(r["second_city"] > 0 for r in rows)
    measured["joined_pct"] = 100 * stats.mean(r["joined"] for r in rows)
    model = dict(sim["mean"], settled_pct=sim["settled_pct"],
                 joined_pct=100 * (1 - sim["societies"].get("미가입", 0) / sim["games"]))
    measured["survival_pct"] = 100 * stats.mean(r["cities"]>0 for r in rows)
    model["survival_pct"] = 100 * sim["mean"]["survived"]
    if war:
        measured["war_pct"] = 100 * stats.mean(t>0 for t in war)
        model["war_pct"] = sim["events"]["first_war"]["pct"]
    return {"war_observations":len(war), "game_build": build, "turn": turn, "observations": len(rows),
            "model_episodes": sim["games"],
            "means": {k: {"model": round(model[k], 4), "observed": round(value, 4),
                          "model_minus_observed": round(model[k] - value, 4)}
                      for k, value in measured.items()}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("summary", type=Path)
    parser.add_argument("records", type=Path)
    args = parser.parse_args()
    with args.records.open(encoding="utf-8-sig", newline="") as f:
        print(dump(compare(json.loads(args.summary.read_text(encoding="utf-8")), f)))
