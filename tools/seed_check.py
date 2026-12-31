"""Cross-check two released engine binaries on both published evaluation sets."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import subprocess

from lab import ROOT
import timing

VERSIONS = {11: ("35fae7b99aa2b1c31075dda985266b6e6039b7ef", "best"),
            12: ("a16e86402e01792703961fbe48dad3d7155e8878", "old")}
BATCHES = {11: (1800000, 5000), 12: (2100000, 8000)}


def match(left, right, seed, n):
    if len(left) != n or len(right) != n or not n:
        raise ValueError("Unexpected batch size")
    shared = sorted(left[0].keys() & right[0].keys())
    if not {"seed", "winner", "turn", "reason"} <= set(shared):
        raise ValueError("Missing outcome columns")
    for i, (x, y) in enumerate(zip(left, right, strict=True)):
        if int(x["seed"]) != seed+i or any(x[k] != y[k] for k in shared):
            raise ValueError(f"Different shared record at seed {seed+i}")
    return shared


def summarize(folder):
    batches = []
    for source, (seed, n) in BATCHES.items():
        archived = json.loads((ROOT/f"research/step-{source}.json").read_text(encoding="utf-8"))
        original = archived["evaluation"]["base"]["runs"][VERSIONS[source][1]]
        rows, hashes = {}, {}
        for version in VERSIONS:
            path = folder/f"v{version}_{seed}.csv"
            hashes[version] = hashlib.sha256(path.read_bytes()).hexdigest()
            with path.open(encoding="utf-8", newline="") as f:
                rows[version] = list(csv.DictReader(f))
        if hashes[source] != original["csv_sha256"]:
            raise ValueError("Published CSV mismatch")
        fields = match(rows[11], rows[12], seed, n)
        blocks = [sum(r["winner"] == "0" for r in rows[11][i:i+1000]) for i in range(0, n, 1000)]
        batches.append(dict(source=source, seed=seed, maps=n, shared=fields, csv_sha256=hashes,
                            wins=sum(blocks), wins_per_1000=blocks, win_pct=100*sum(blocks)/n))
    data = dict(commits={v: rev for v,(rev, _) in VERSIONS.items()}, batches=batches)
    timing.save(folder/"check.json", data)
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--v11", type=Path, required=True)
    parser.add_argument("--v12", type=Path, required=True)
    parser.add_argument("--threads", type=int, default=1)
    parser.add_argument("--out", type=Path, default=ROOT/"out/seed-check")
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    for seed, n in BATCHES.values():
        for version, binary, mode, params in ((11, args.v11, "expand", (16, 60, 1)),
                                               (12, args.v12, "opportunity", (60, 0))):
            cmd = [binary, mode, *map(str, (seed, n, args.threads, 30, 0, 100, *params))]
            result = subprocess.run(cmd, check=True, input="4 4 19 2 2 0 1\n",
                                    capture_output=True, text=True)
            (args.out/f"v{version}_{seed}.csv").write_bytes(result.stdout.encode())
    for b in summarize(args.out)["batches"]:
        print(b["source"], b["wins"], b["maps"], len(b["shared"]), "matched fields")


if __name__ == "__main__":
    main()
