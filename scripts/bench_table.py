#!/usr/bin/env python3
"""Join results/bench_blood.csv and bench_pillow.csv into one comparison table.

usage: bench_table.py [--blood CSV] [--pillow CSV] [--out MD]

Medians. Blood total = process wall time; Pillow total = in-process decode+resize+encode+write
(excludes Python start-up, so it favours Pillow). ratio = Blood / Pillow (< 1: Blood is faster/smaller).
Blood peak RSS is the launcher's ru_maxrss, or blood profile's figure when the former is at the floor.
Writes results/bench_table.md and prints it.
"""
import argparse
import csv
import sys
from pathlib import Path

from harness_common import RESULTS, md_table


def load(path):
    if not Path(path).exists():
        sys.exit(f"{path} not found: run the bench scripts first")
    with open(path, newline="") as f:
        return {(r["image"], r["size"], r["factor"]): r for r in csv.DictReader(f)}


def num(s):
    return float(s) if s else None


def fmt(v):
    return "n/a" if v is None else f"{v:.1f}"


def ratio(a, b):
    return "n/a" if a is None or not b else f"{a / b:.2f}"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--blood", default=RESULTS / "bench_blood.csv")
    ap.add_argument("--pillow", default=RESULTS / "bench_pillow.csv")
    ap.add_argument("--out", default=RESULTS / "bench_table.md")
    args = ap.parse_args()
    blood, pillow = load(args.blood), load(args.pillow)
    header = ["image", "size", "factor", "output",
              "Blood decode", "resample", "encode", "total", "RSS MB",
              "Pillow decode", "resample", "encode", "total", "RSS MB",
              "resample ratio", "total ratio", "RSS ratio"]
    rows = []
    for key, b in blood.items():
        p = pillow.get(key)
        if p is None:
            print(f"warning: no Pillow row for {key}", file=sys.stderr)
            continue
        rss = num(b["peak_rss_mb"])
        if rss <= num(b["rss_floor_mb"]) * 1.2 and b["profile_rss_mb"]:
            rss = num(b["profile_rss_mb"])
        bv = [num(b[f"{s}_ms_median"]) for s in ("decode", "resample", "encode")] + [num(b["wall_ms_median"])]
        pv = [num(p[f"{s}_ms_median"]) for s in ("decode", "resample", "encode", "total")]
        prss = num(p["peak_rss_mb"])
        rows.append([*key, b["out_size"], *map(fmt, bv), fmt(rss), *map(fmt, pv), fmt(prss),
                     ratio(bv[1], pv[1]), ratio(bv[3], pv[3]), ratio(rss, prss)])
    if not rows:
        sys.exit("no common (image, size, factor) rows")
    text = ("# Blood vs Pillow (medians, ms)\n\nBlood total is whole-process wall time; Pillow total excludes "
            "interpreter start-up. ratio = Blood / Pillow. Method: see bench_blood.md and bench_pillow.md.\n\n"
            + md_table(header, rows))
    Path(args.out).write_text(text)
    print(text)


if __name__ == "__main__":
    main()
