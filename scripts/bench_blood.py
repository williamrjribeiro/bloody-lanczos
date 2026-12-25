#!/usr/bin/env python3
"""Benchmark the tool binary on copies of the given images.

usage: bench_blood.sh BIN [--runs N] [--factors=2,-2,...] [--no-profile] IMAGE...

Per run (after one untimed warm-up): the binary is started from a tiny `python3 -I -S` launcher that
measures wall time and ru_maxrss (/usr/bin/time is not available), with BLOOD_LANCZOS_TIMING=1 to get
decode/resample/encode/write stage times. ru_maxrss cannot go below the launcher's own size (the
"floor", measured with /bin/true and recorded). Unless --no-profile, `blood profile --bin BIN --json`
is also run (same N) for its median wall time and peak RSS, which have no such floor.
Writes results/bench_blood.{csv,md} and bench_blood_runs.csv; copies live in results/tmp/bench/.
"""
import argparse
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
from pathlib import Path

from harness_common import (RESULTS, FACTORS, machine_lines, md_table, out_size, refusal,
                            scan_png, sha256, write_csv)

STAGES = ["decode_ms", "resample_ms", "encode_ms", "write_ms"]
TMP = RESULTS / "tmp" / "bench"
LAUNCHER = """
import os, sys, time
t0 = time.perf_counter_ns()
pid = os.fork()
if pid == 0:
    try:
        os.execv(sys.argv[2], sys.argv[2:])
    finally:
        os._exit(127)
_, status, ru = os.wait4(pid, 0)
t1 = time.perf_counter_ns()
with open(sys.argv[1], 'w') as f:
    f.write('%d %d %d' % (t1 - t0, ru.ru_maxrss, os.waitstatus_to_exitcode(status)))
"""


def measure(argv, env):
    """Returns (wall_ms, rss_mb, exit code, stderr)."""
    result = TMP / "measure.txt"
    p = subprocess.run([sys.executable, "-I", "-S", "-c", LAUNCHER, str(result), *argv],
                       capture_output=True, env=env)
    ns, kb, code = map(int, result.read_text().split())
    result.unlink()
    return ns / 1e6, kb / 1024, code, p.stderr.decode(errors="replace")


def find_blood():
    for c in (shutil.which("blood"), os.path.expanduser("~/.blood/bin/blood"), os.path.expanduser("~/.local/bin/blood")):
        if c and os.access(c, os.X_OK):
            return c
    return None


def profile(blood, binary, argv, runs, env):
    """Median wall ms and peak RSS MB from `blood profile` (schema blood.profile.v1)."""
    p = subprocess.run([blood, "profile", "--bin", binary, "--runs", str(runs), "--json", "--", *argv],
                       capture_output=True, env=env, cwd=TMP)
    try:
        d = json.loads(p.stdout)
        if not d.get("ok") or d.get("failure"):
            raise ValueError(d.get("failure") or d.get("message"))
        return d["summary"]["wall_ms"], d["summary"]["rss_bytes"] / 1048576
    except (ValueError, KeyError, TypeError) as e:
        print(f"blood profile failed ({p.returncode}): {e} {p.stderr.decode()[-300:]}", file=sys.stderr)
        return None, None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("bin")
    ap.add_argument("images", nargs="+")
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--factors", default=",".join(FACTORS))
    ap.add_argument("--no-profile", action="store_true")
    args = ap.parse_intermixed_args()
    binary = str(Path(args.bin).resolve())
    factors = args.factors.split(",")
    if not set(factors) <= set(FACTORS) or args.runs < 1:
        ap.error("bad --factors or --runs")
    if not os.access(binary, os.X_OK):
        sys.exit(f"not executable: {binary}")
    blood = None if args.no_profile else find_blood()
    shutil.rmtree(TMP, ignore_errors=True)
    TMP.mkdir(parents=True)
    machine = machine_lines()
    env = {k: v for k, v in os.environ.items() if k != "BLOOD_LANCZOS_TIMING"}
    timing_env = dict(env, BLOOD_LANCZOS_TIMING="1")
    floor = measure(["/bin/true"], env)[1]

    rows, raw = [], []
    for n, img in enumerate(args.images):
        img = Path(img).resolve()
        (TMP / str(n)).mkdir()
        copy = TMP / str(n) / img.name
        shutil.copyfile(img, copy)
        digest = sha256(copy)
        info = scan_png(copy.read_bytes())
        for f in factors:
            ow, oh = out_size(info["w"], info["h"], f)
            key = [img.name, f"{info['w']}x{info['h']}", f, f"{ow}x{oh}"]
            why = refusal(info, f)
            if why:
                print(f"skip {img.name} {f}: {why}", file=sys.stderr)
                continue
            argv = [str(copy), f]
            measure([binary, *argv], env)  # warm-up
            runs = []
            for i in range(args.runs):
                wall, rss, code, err = measure([binary, *argv], timing_env)
                if code:
                    sys.exit(f"{binary} failed ({code}) on {img} {f}: {err[-500:]}")
                m = re.search(r"timing " + " ".join(s + r"=([\d.eE+-]+)" for s in STAGES), err)
                r = {"wall_ms": wall, "rss_mb": rss}
                r.update(zip(STAGES, map(float, m.groups())) if m else {})
                runs.append(r)
                raw.append(key + [i] + [f"{r[s]:.3f}" if s in r else "" for s in STAGES + ["wall_ms", "rss_mb"]])

            def stat(k, fn):
                vals = [r[k] for r in runs if k in r]
                return f"{fn(vals):.3f}" if vals else ""

            row = key + [args.runs]
            for s in STAGES + ["wall_ms"]:
                row += [stat(s, statistics.median), stat(s, min)]
            pwall, prss = profile(blood, binary, argv, args.runs, env) if blood else (None, None)
            rss = statistics.median(r["rss_mb"] for r in runs)
            out_bytes = copy.with_name(f"{copy.stem}_{'x' if int(f) > 0 else 'div'}{abs(int(f))}.png").stat().st_size
            row += [f"{rss:.1f}", "" if pwall is None else f"{pwall:.3f}", "" if prss is None else f"{prss:.1f}",
                    out_bytes]
            rows.append(row)
            print(f"{img.name} {f}: resample {stat('resample_ms', statistics.median) or '?'} ms, "
                  f"wall {stat('wall_ms', statistics.median)} ms, rss {rss:.0f} MB", file=sys.stderr)
        if sha256(copy) != digest:
            sys.exit(f"SOURCE CHANGED: {copy}")

    key = ["image", "size", "factor", "out_size"]
    header = key + ["runs"] + [f"{s}_{k}" for s in STAGES + ["wall_ms"] for k in ("median", "min")] \
        + ["peak_rss_mb", "profile_wall_ms", "profile_rss_mb", "out_bytes", "rss_floor_mb"]
    write_csv(RESULTS / "bench_blood.csv", header, [r + [f"{floor:.1f}"] for r in rows])
    write_csv(RESULTS / "bench_blood_runs.csv", key + ["run"] + STAGES + ["wall_ms", "peak_rss_mb"], raw)
    ver = ""
    if blood:
        ver = subprocess.run([blood, "--version"], capture_output=True, text=True).stdout.strip()
    notes = [f"Binary: `{binary}`" + (f"; {ver}" if ver else "")] + machine + [
        f"{args.runs} timed runs per case after one warm-up, one process each. MB = MiB.",
        f"Peak RSS is ru_maxrss from a minimal launcher; floor {floor:.1f} MB (values at the floor mean 'at most'). "
        "profile columns come from `blood profile --bin` (median)."]
    md_header = key + [f"{s[:-3]} ms (med/min)" for s in STAGES + ["wall_ms"]] \
        + ["peak RSS MB", "profile wall ms", "profile RSS MB"]
    md_rows = [r[:4] + [f"{r[5 + 2 * i]} / {r[6 + 2 * i]}" for i in range(5)] + r[15:18] for r in rows]
    (RESULTS / "bench_blood.md").write_text(
        "# Blood benchmark\n\n" + "".join(f"- {n}\n" for n in notes) + "\n" + md_table(md_header, md_rows))


if __name__ == "__main__":
    main()
