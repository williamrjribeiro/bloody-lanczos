#!/usr/bin/env python3
"""Benchmark Pillow on the same work the tool does, one fresh process per run.

usage: bench_pillow.py [--runs N] [--factors=2,-2,...] IMAGE...
       (use the = form: --factors=-2,-3)

Stages timed inside the worker: decode (open+load+RGBA), resize (LANCZOS; Pillow premultiplies
RGBA internally, single-threaded), encode (PNG to memory, default compress_level; RGB if opaque,
like the tool), write (temp file + rename). total = sum of those (interpreter start-up excluded);
process wall time is reported separately. Peak RSS = the worker's VmHWM (reset at exec, so not
inflated by the parent). Writes results/bench_pillow.{csv,md} and bench_pillow_runs.csv.
"""
import argparse
import json
import os
import platform
import statistics
import subprocess
import sys
import time
from pathlib import Path

from harness_common import (RESULTS, FACTORS, load_reference, machine_lines, md_table, out_size,
                            refusal, scan_png, write_csv)

STAGES = ["decode_ms", "resample_ms", "encode_ms", "write_ms", "total_ms"]
TMP = RESULTS / "tmp" / "bench"


def vm_hwm_mb():
    for line in open("/proc/self/status"):
        if line.startswith("VmHWM:"):
            return int(line.split()[1]) / 1024
    return float("nan")


def worker(path, factor):
    import io
    from PIL import Image
    base = vm_hwm_mb()
    now = time.perf_counter
    info = scan_png(Path(path).read_bytes())  # header facts only; not timed
    info_small = info if info["depth"] == 16 or info["trns"] is not None else dict(info, idat=b"")
    del info
    t0 = now()
    im = load_reference(path, info_small)
    t1 = now()
    res = im.resize(out_size(info_small["w"], info_small["h"], factor), Image.Resampling.LANCZOS)
    t2 = now()
    if res.getextrema()[3][0] == 255:
        res = res.convert("RGB")
    buf = io.BytesIO()
    res.save(buf, "PNG")
    t3 = now()
    dest = TMP / f"pillow_out_{os.getpid()}.png"
    tmp = f"{dest}.tmp"
    with open(tmp, "wb") as f:
        f.write(buf.getbuffer())
    os.replace(tmp, dest)
    t4 = now()
    dest.unlink()
    ms = [(t1 - t0) * 1e3, (t2 - t1) * 1e3, (t3 - t2) * 1e3, (t4 - t3) * 1e3, (t4 - t0) * 1e3]
    print(json.dumps(dict(zip(STAGES, ms), rss_mb=vm_hwm_mb(), base_rss_mb=base, out_bytes=buf.tell())))


def main():
    if sys.argv[1:2] == ["--worker"]:
        return worker(*sys.argv[2:4])
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("images", nargs="+")
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--factors", default=",".join(FACTORS))
    args = ap.parse_args()
    factors = args.factors.split(",")
    if not set(factors) <= set(FACTORS) or args.runs < 1:
        ap.error("bad --factors or --runs")
    TMP.mkdir(parents=True, exist_ok=True)
    machine = machine_lines()

    rows, raw, base = [], [], 0.0
    for img in args.images:
        img = Path(img).resolve()
        info = scan_png(img.read_bytes())
        for f in factors:
            ow, oh = out_size(info["w"], info["h"], f)
            key = [img.name, f"{info['w']}x{info['h']}", f, f"{ow}x{oh}"]
            why = refusal(info, f)
            if why:
                print(f"skip {img.name} {f}: {why}", file=sys.stderr)
                continue
            runs = []
            for i in range(args.runs):
                t0 = time.perf_counter()
                p = subprocess.run([sys.executable, __file__, "--worker", str(img), f], capture_output=True)
                wall = (time.perf_counter() - t0) * 1e3
                if p.returncode:
                    sys.exit(f"worker failed on {img} {f}: {p.stderr.decode()[-800:]}")
                r = json.loads(p.stdout)
                r["wall_ms"] = wall
                runs.append(r)
                raw.append(key + [i] + [f"{r[s]:.3f}" for s in STAGES + ["wall_ms", "rss_mb"]])
            base = runs[0]["base_rss_mb"]
            med = lambda k: statistics.median(r[k] for r in runs)
            row = key + [args.runs]
            for s in STAGES + ["wall_ms"]:
                row += [f"{med(s):.3f}", f"{min(r[s] for r in runs):.3f}"]
            row += [f"{med('rss_mb'):.1f}", runs[0]["out_bytes"]]
            rows.append(row)
            print(f"{img.name} {f}: resample {med('resample_ms'):.1f} ms, total {med('total_ms'):.1f} ms, "
                  f"rss {med('rss_mb'):.0f} MB", file=sys.stderr)

    key = ["image", "size", "factor", "out_size"]
    header = key + ["runs"] + [f"{s}_{k}" for s in STAGES + ["wall_ms"] for k in ("median", "min")] \
        + ["peak_rss_mb", "out_bytes"]
    write_csv(RESULTS / "bench_pillow.csv", header, rows)
    write_csv(RESULTS / "bench_pillow_runs.csv", key + ["run"] + STAGES + ["wall_ms", "peak_rss_mb"], raw)
    import PIL
    notes = [f"Python {platform.python_version()}, Pillow {PIL.__version__}"] + machine + [
        "Pillow's resize is single-threaded. PNG save uses the default compress_level (zlib default, 6).",
        f"{args.runs} runs per case, one fresh process each. MB = MiB. Peak RSS includes the Python + "
        f"Pillow baseline (about {base:.0f} MB).",
        "total = decode+resize+encode+write inside the process; wall also includes interpreter start and imports."]
    md_header = key + [f"{s[:-3]} ms (med/min)" for s in STAGES + ["wall_ms"]] + ["peak RSS MB"]
    md_rows = [r[:4] + [f"{r[5 + 2 * i]} / {r[6 + 2 * i]}" for i in range(6)] + [r[17]] for r in rows]
    (RESULTS / "bench_pillow.md").write_text(
        "# Pillow benchmark\n\n" + "".join(f"- {n}\n" for n in notes) + "\n" + md_table(md_header, md_rows))


if __name__ == "__main__":
    main()
