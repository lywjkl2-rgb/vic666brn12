"""Compare numeric cache fields and recover integer divisors from Step 37 logs."""
import argparse
from collections import Counter
import csv
from hashlib import sha256
import json
from pathlib import Path

from lab import ROOT, PROFILE, check_profile
from tourism_rules import WORKS

RESEARCH = ROOT / "research"
CACHE = RESEARCH / "step-38-cache.json"
OUT = ROOT / "out/visitors"
FIELDS = ("parameters", "cost", "other_online_scales", "appeal_scaling")


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def compare(cache, public, writer):
    if cache.get("source") != "gameplay_cache":
        raise ValueError("Expected a gameplay cache")
    fields = []
    for section in FIELDS:
        data = cache.get(section, {})
        if not isinstance(data, dict):
            raise ValueError(section)
        for name, expected in public[section].items():
            value = data.get(name)
            if name not in data:
                status = "missing"
            elif type(value) is not int:
                raise ValueError(name)
            else:
                status = "match" if value == expected else "different"
            fields.append(dict(section=section, name=name, public=expected, cache=value, status=status))
    works = {}
    for name in WORKS:
        counts = cache.get("work_counts_by_tourism", {}).get(name)
        if counts is None:
            continue
        if not isinstance(counts, dict) or any(
            not k.isascii() or not k.isdecimal() or str(int(k)) != k or
            type(n) is not int or n < 0 for k, n in counts.items()
        ):
            raise ValueError(name)
        works[name] = counts
    return dict(fields=fields, counts=dict(Counter(x["status"] for x in fields)),
                works=works, writer_linked=writer["tourism"])


def recover(samples):
    """Intersect constraints sum(floor(amount_i / divisor)) == visitors."""
    if not samples:
        raise ValueError("No usable rows")
    # Above max(amount), every sample predicts zero. Keep that sentinel for
    # the all-zero case, where there is no finite upper bound.
    bound = 1 + max(max(amounts) for amounts, _ in samples)
    low, high = 1, bound
    for amounts, count in samples:
        def total(d):
            return sum(n // d for n in amounts)

        left, right = low, high
        while left < right:
            mid = (left + right) // 2
            if total(mid) > count:
                left = mid + 1
            else:
                right = mid
        if total(left) != count:
            raise ValueError("No consistent divisor")
        low = left
        right = high
        while left < right:
            mid = (left + right + 1) // 2
            if total(mid) < count:
                right = mid - 1
            else:
                left = mid
        high = right
    return [low, high if high < bound else None]


def inspect_case(rows):
    away = [(sent, visitors) for sent, visitors, *_ in rows]
    lower, upper = recover(away)
    if lower != upper:
        raise ValueError("Foreign divisor is ambiguous")
    home = [([culture], domestic + sum(n // lower for n in outgoing))
            for _, _, culture, domestic, outgoing in rows if domestic > 0]
    lo, hi = recover(home)
    if lo != hi:
        raise ValueError("Domestic divisor is ambiguous")
    return dict(foreign=lower, domestic=lo, foreign_rows=len(away), domestic_rows=len(home))


def audit(folder, ref):
    rows = {k: [] for k in "ABCD"}
    for name, expected in ref["csv_sha256"].items():
        raw = (folder / (name + ".csv")).read_bytes()
        if sha256(raw).hexdigest() != expected:
            raise ValueError("Replay differs: " + name)
        if name[0] not in rows:
            continue
        for row in csv.DictReader(raw.decode().splitlines()):
            if all(row[f"alive{i}"] == "1" for i in range(8)):
                rows[name[0]].append((
                    [int(row[f"sent0_{i}"]) for i in range(1, 8)], int(row["foreign0"]),
                    int(row["culture"]), int(row["domestic0"]),
                    [int(row[f"sent{i}_0"]) for i in range(1, 8)]))
    recovered = {k: inspect_case(v) for k, v in rows.items()}
    for k, result in recovered.items():
        if [result["domestic"], result["foreign"]] != ref["cases"][k]:
            raise ValueError("Recovered values disagree with Step 37")
    return dict(files=len(ref["csv_sha256"]), games_per_case=ref["games"]//4,
                recovered=recovered)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=CACHE)
    parser.add_argument("--logs", type=Path, help="Recheck all 81 replay CSVs")
    args = parser.parse_args()
    check_profile(read(PROFILE))
    comparison = compare(read(args.cache), read(RESEARCH/"step-37-rules.json"),
                         read(RESEARCH/"step-31-comparison.json"))
    ref = read(RESEARCH/"step-37.json")
    # Portable report without requiring a replay on the user's laptop.
    replay = audit(args.logs, ref) if args.logs else read(RESEARCH/"step-38-replay.json")
    report = dict(comparison=comparison, replay=replay, cases=ref["cases"], observed_games=0)
    OUT.mkdir(parents=True, exist_ok=True)
    for name, data in (("summary", report), ("replay", replay)):
        (OUT/(name+".json")).write_text(json.dumps(data, indent=2)+"\n", encoding="utf-8")
    template = (ROOT/"tools/visitor_report.html").read_text(encoding="utf-8")
    (OUT/"report.html").write_text(template.replace("__DATA__", json.dumps(report)), encoding="utf-8")
    print(comparison["counts"], "Replay checked" if args.logs else "Archived replay", OUT)


if __name__ == "__main__":
    main()
