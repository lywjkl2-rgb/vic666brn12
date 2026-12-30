"""Build with C++20, then measure repeatable CPU runs without storing all rows in RAM."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

from lab import ROOT, PROFILE, POLICIES, check_profile, dump


def build():
    folder = ROOT / "build"
    folder.mkdir(exist_ok=True)
    binary = folder / ("frontier.exe" if os.name == "nt" else "frontier")
    if shutil.which("g++"):
        cmd = ["g++", "-std=c++20", "-O3", "-pthread", "src/main.cpp", "-o", binary]
    elif os.name == "nt" and shutil.which("cl"):
        cmd = ["cl", "/nologo", "/std:c++20", "/EHsc", "/O2", "/utf-8",
               "/Fobuild/frontier.obj", "/Febuild/frontier.exe", "src/main.cpp"]
    else:
        raise SystemExit("Use GCC with C++20 or the x64 Native Tools Command Prompt for VS 2022.")
    subprocess.run(cmd, cwd=ROOT, check=True)
    return binary


def measure(binary, exp, games, threads):
    # A fresh Python process isolates RUSAGE_CHILDREN from compiler/high-water marks.
    args = [exp["first_seed"], games, exp["rounds"], threads, 1,
            POLICIES.index(exp["player_policy"]), 0, exp["rival_supply_bonus_pct"], int(exp["warfare"])]
    cmd = [str(binary), *map(str, args)]
    start = time.perf_counter()
    with tempfile.TemporaryFile() as f:
        r = subprocess.run(cmd, stdout=f, stderr=subprocess.PIPE, text=True)
        if r.returncode:
            raise RuntimeError(r.stderr)
        wall = time.perf_counter() - start
        digest = hashlib.sha256()
        f.seek(0)
        count = 0
        for row in f:
            digest.update(row.replace(b"\r\n", b"\n"))
            count += 1
        if count != games + 1:
            raise ValueError("Truncated benchmark output")
    peak = None
    if sys.platform.startswith("linux"):
        import resource
        peak = round(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 1024, 2)
    return dict(threads=threads, games=games, wall_seconds=round(wall, 4),
                engine_episodes_per_second=round(games / float(r.stderr), 1),
                peak_child_mib=peak, csv_sha256=digest.hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--games", type=int, default=200)
    parser.add_argument("--threads", type=int, nargs="+", default=[1, 2, 4])
    parser.add_argument("--worker", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not 1 <= args.games <= 10000 or not all(1 <= t <= 12 for t in args.threads):
        parser.error("Expected 1..10000 games and 1..12 threads")
    profile = json.loads(PROFILE.read_text(encoding="utf-8"))
    check_profile(profile)
    if args.worker:
        print(json.dumps(measure(args.worker, profile["experiment"], args.games, args.threads[0])))
        return
    binary = build()
    results = []
    for n in args.threads:
        line = subprocess.check_output([sys.executable, __file__, "--worker", binary,
                                        "--games", str(args.games), "--threads", str(n)])
        result = json.loads(line)
        print(result, flush=True)
        if results and result["csv_sha256"] != results[0]["csv_sha256"]:
            raise RuntimeError("Replay mismatch across threads")
        results.append(result)
    out = ROOT / "out/laptop"
    out.mkdir(parents=True, exist_ok=True)
    (out / "timings.json").write_text(dump(results), encoding="utf-8")
    subprocess.run([sys.executable, "-X", "utf8", ROOT / "tools/lab.py",
                    "--threads", "1", "--games", str(min(200, args.games)),
                    "--out", out, "--report", "--paired"], check=True)


if __name__ == "__main__":
    main()
