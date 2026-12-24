#!/usr/bin/env python3
"""Alternating A/B benchmark harness for blood_lanczos round 3 (opt-scale).

Runs binary A and binary B in alternating order (A, B, A, B, ...) after a 1-round warm-up
on copies of the 13 round-3 benchmark cases, on both 1 thread (BLOOD_THREADS=1) and
8 threads (BLOOD_THREADS=8).

Records medians of:
- resample_ms (from BLOOD_LANCZOS_TIMING=1)
- wall_ms (full process wall time via minimal python3 -I -S fork/execv/wait4 launcher)
- decode_ms, encode_ms, write_ms
- peak_rss_mb (ru_maxrss in MiB)
- out_bytes (output PNG file size)
- pixel diffs between A and B (exact differing pixel count, channel count, max abs diff)
- 1T vs 8T byte-identity check for B

Usage:
  scripts/bench_opt2.py BIN_A BIN_B [--runs 7] [--out-json PATH] [--label-a A] [--label-b B]
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = ROOT / "results" / "tmp" / "bench_opt2"
STAGES = ["decode_ms", "resample_ms", "encode_ms", "write_ms"]

BENCH_CASES = [
    ("icon_favicon16.png", "testdata/real/icon_favicon16.png", "2"),
    ("icon_favicon16.png", "testdata/real/icon_favicon16.png", "5"),
    ("ui_tab_picker.png", "testdata/real/ui_tab_picker.png", "2"),
    ("ui_tab_picker.png", "testdata/real/ui_tab_picker.png", "4"),
    ("ui_tab_picker.png", "testdata/real/ui_tab_picker.png", "5"),
    ("ui_tab_picker.png", "testdata/real/ui_tab_picker.png", "-2"),
    ("diagram_sequence_dark.png", "testdata/real/diagram_sequence_dark.png", "2"),
    ("diagram_sequence_dark.png", "testdata/real/diagram_sequence_dark.png", "4"),
    ("diagram_sequence_dark.png", "testdata/real/diagram_sequence_dark.png", "5"),
    ("diagram_sequence_dark.png", "testdata/real/diagram_sequence_dark.png", "-2"),
    ("logo_eof_softalpha.png", "testdata/real/logo_eof_softalpha.png", "2"),
    ("oversize_c4_components.png", "testdata/real/big/oversize_c4_components.png", "-2"),
    ("oversize_c4_components.png", "testdata/real/big/oversize_c4_components.png", "-5"),
]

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


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def out_name(src_name: str, factor: str) -> str:
    stem = Path(src_name).stem
    f = int(factor)
    return f"{stem}_{'x' if f > 0 else 'div'}{abs(f)}.png"


def measure_one(argv, env, result_file: Path):
    p = subprocess.run(
        [sys.executable, "-I", "-S", "-c", LAUNCHER, str(result_file), *argv],
        capture_output=True,
        env=env,
    )
    ns, kb, code = map(int, result_file.read_text().split())
    result_file.unlink()
    err = p.stderr.decode(errors="replace")
    if code != 0:
        sys.exit(f"Command failed ({code}): {argv}\n{err[-500:]}")
    m = re.search(r"timing " + " ".join(s + r"=([\d.eE+-]+)" for s in STAGES), err)
    rec = {"wall_ms": ns / 1e6, "rss_mb": kb / 1024.0}
    if m:
        for s, val in zip(STAGES, m.groups()):
            rec[s] = float(val)
    return rec


def diff_pngs(path_a: Path, path_b: Path):
    """Compare decoded RGBA pixels between two PNG files. Returns dict of diff stats."""
    if sha256_file(path_a) == sha256_file(path_b):
        return {"bytes_identical": True, "pixels_diff": 0, "channels_diff": 0, "max_diff": 0}
    import numpy as np
    from PIL import Image

    Image.MAX_IMAGE_PIXELS = None
    with Image.open(path_a) as ia, Image.open(path_b) as ib:
        a = np.asarray(ia.convert("RGBA"), dtype=np.int16)
        b = np.asarray(ib.convert("RGBA"), dtype=np.int16)
    if a.shape != b.shape:
        return {"bytes_identical": False, "shape_mismatch": [list(a.shape), list(b.shape)]}
    d = np.abs(a - b)
    ch_diff = int((d > 0).sum())
    px_diff = int((d.max(axis=2) > 0).sum())
    mx = int(d.max()) if ch_diff > 0 else 0
    return {
        "bytes_identical": False,
        "pixels_diff": px_diff,
        "channels_diff": ch_diff,
        "max_diff": mx,
    }


def pct_delta(a: float, b: float) -> float:
    if a == 0.0:
        return 0.0
    return (b - a) / a * 100.0


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("bin_a")
    ap.add_argument("bin_b")
    ap.add_argument("--runs", type=int, default=7)
    ap.add_argument("--label-a", default="A")
    ap.add_argument("--label-b", default="B")
    ap.add_argument("--out-json", default=None)
    args = ap.parse_args()

    bin_a = str(Path(args.bin_a).resolve())
    bin_b = str(Path(args.bin_b).resolve())
    for b in (bin_a, bin_b):
        if not os.access(b, os.X_OK):
            sys.exit(f"Not executable: {b}")

    shutil.rmtree(TMP, ignore_errors=True)
    TMP.mkdir(parents=True)
    res_file = TMP / "measure.txt"

    base_env = {k: v for k, v in os.environ.items() if k not in ("BLOOD_LANCZOS_TIMING", "BLOOD_THREADS")}
    floor_rss = measure_one(["/bin/true"], base_env, res_file)["rss_mb"]

    # Prepare copies for A and B (1T and 8T).
    copies = {}
    unique_imgs = sorted({rel for _, rel, _ in BENCH_CASES})
    for idx, rel in enumerate(unique_imgs):
        src = ROOT / rel
        if not src.exists():
            sys.exit(f"Missing image: {src}")
        for tag in ("a1", "b1", "a8", "b8"):
            d = TMP / f"{idx}_{tag}"
            d.mkdir()
            dst = d / src.name
            shutil.copyfile(src, dst)
            copies[(rel, tag)] = dst

    results = []
    for name, rel, factor in BENCH_CASES:
        case_rec = {
            "image": name,
            "factor": factor,
            "case": f"{name} {factor}",
        }
        sha_b = {}
        out_path_a8 = None
        out_path_b8 = None
        for threads in (1, 8):
            env = dict(base_env, BLOOD_LANCZOS_TIMING="1", BLOOD_THREADS=str(threads))
            copy_a = copies[(rel, f"a{threads}")]
            copy_b = copies[(rel, f"b{threads}")]
            argv_a = [bin_a, str(copy_a), factor]
            argv_b = [bin_b, str(copy_b), factor]

            # Warm-up (1 run each)
            measure_one(argv_a, env, res_file)
            measure_one(argv_b, env, res_file)

            runs_a = []
            runs_b = []
            for r in range(args.runs):
                if r % 2 == 0:
                    runs_a.append(measure_one(argv_a, env, res_file))
                    runs_b.append(measure_one(argv_b, env, res_file))
                else:
                    runs_b.append(measure_one(argv_b, env, res_file))
                    runs_a.append(measure_one(argv_a, env, res_file))

            out_a = copy_a.with_name(out_name(name, factor))
            out_b = copy_b.with_name(out_name(name, factor))
            sha_b[threads] = sha256_file(out_b)
            if threads == 8:
                out_path_a8 = out_a
                out_path_b8 = out_b

            def med(runs, k):
                return round(statistics.median(x[k] for x in runs), 3)

            tkey = f"{threads}t"
            ra_rs = med(runs_a, "resample_ms")
            rb_rs = med(runs_b, "resample_ms")
            ra_w = med(runs_a, "wall_ms")
            rb_w = med(runs_b, "wall_ms")
            case_rec[tkey] = {
                "a_resample_ms": ra_rs,
                "b_resample_ms": rb_rs,
                "resample_pct": round(pct_delta(ra_rs, rb_rs), 2),
                "a_wall_ms": ra_w,
                "b_wall_ms": rb_w,
                "wall_pct": round(pct_delta(ra_w, rb_w), 2),
                "a_decode_ms": med(runs_a, "decode_ms"),
                "b_decode_ms": med(runs_b, "decode_ms"),
                "a_encode_ms": med(runs_a, "encode_ms"),
                "b_encode_ms": med(runs_b, "encode_ms"),
                "a_write_ms": med(runs_a, "write_ms"),
                "b_write_ms": med(runs_b, "write_ms"),
                "a_rss_mb": round(statistics.median(x["rss_mb"] for x in runs_a), 1),
                "b_rss_mb": round(statistics.median(x["rss_mb"] for x in runs_b), 1),
                "a_bytes": out_a.stat().st_size,
                "b_bytes": out_b.stat().st_size,
            }

        case_rec["b_1t_8t_identical"] = sha_b[1] == sha_b[8]
        case_rec["diff"] = diff_pngs(out_path_a8, out_path_b8)
        results.append(case_rec)
        t1 = case_rec["1t"]
        t8 = case_rec["8t"]
        print(
            f"{case_rec['case']:32s} | "
            f"1T rs {t1['a_resample_ms']:6.2f}->{t1['b_resample_ms']:6.2f} ({t1['resample_pct']:+6.2f}%) "
            f"wall {t1['a_wall_ms']:6.1f}->{t1['b_wall_ms']:6.1f} ({t1['wall_pct']:+6.2f}%) | "
            f"8T rs {t8['a_resample_ms']:5.2f}->{t8['b_resample_ms']:5.2f} ({t8['resample_pct']:+6.2f}%) "
            f"wall {t8['a_wall_ms']:5.1f}->{t8['b_wall_ms']:5.1f} ({t8['wall_pct']:+6.2f}%) | "
            f"pxdiff={case_rec['diff'].get('pixels_diff', '?')} 1t==8t:{case_rec['b_1t_8t_identical']}",
            flush=True,
        )

    # Aggregate sums for non-tiny cases (excluding icon_favicon16 where resample_ms ~ 0.0-0.1 ms)
    non_tiny = [r for r in results if not r["image"].startswith("icon_")]
    summary = {
        "label_a": args.label_a,
        "label_b": args.label_b,
        "bin_a": bin_a,
        "bin_b": bin_b,
        "runs": args.runs,
        "rss_floor_mb": round(floor_rss, 1),
        "all_1t_8t_identical": all(r["b_1t_8t_identical"] for r in results),
        "total_pixels_diff": sum(r["diff"].get("pixels_diff", 0) for r in results),
        "sum_1t_resample_a": round(sum(r["1t"]["a_resample_ms"] for r in non_tiny), 3),
        "sum_1t_resample_b": round(sum(r["1t"]["b_resample_ms"] for r in non_tiny), 3),
        "sum_8t_resample_a": round(sum(r["8t"]["a_resample_ms"] for r in non_tiny), 3),
        "sum_8t_resample_b": round(sum(r["8t"]["b_resample_ms"] for r in non_tiny), 3),
        "sum_1t_wall_a": round(sum(r["1t"]["a_wall_ms"] for r in non_tiny), 3),
        "sum_1t_wall_b": round(sum(r["1t"]["b_wall_ms"] for r in non_tiny), 3),
        "sum_8t_wall_a": round(sum(r["8t"]["a_wall_ms"] for r in non_tiny), 3),
        "sum_8t_wall_b": round(sum(r["8t"]["b_wall_ms"] for r in non_tiny), 3),
        "cases": results,
    }
    summary["sum_1t_resample_pct"] = round(pct_delta(summary["sum_1t_resample_a"], summary["sum_1t_resample_b"]), 2)
    summary["sum_8t_resample_pct"] = round(pct_delta(summary["sum_8t_resample_a"], summary["sum_8t_resample_b"]), 2)
    summary["sum_1t_wall_pct"] = round(pct_delta(summary["sum_1t_wall_a"], summary["sum_1t_wall_b"]), 2)
    summary["sum_8t_wall_pct"] = round(pct_delta(summary["sum_8t_wall_a"], summary["sum_8t_wall_b"]), 2)

    print("-" * 130)
    print(
        f"NON-TINY SUM (11 cases)          | "
        f"1T rs {summary['sum_1t_resample_a']:6.2f}->{summary['sum_1t_resample_b']:6.2f} ({summary['sum_1t_resample_pct']:+6.2f}%) "
        f"wall {summary['sum_1t_wall_a']:6.1f}->{summary['sum_1t_wall_b']:6.1f} ({summary['sum_1t_wall_pct']:+6.2f}%) | "
        f"8T rs {summary['sum_8t_resample_a']:5.2f}->{summary['sum_8t_resample_b']:5.2f} ({summary['sum_8t_resample_pct']:+6.2f}%) "
        f"wall {summary['sum_8t_wall_a']:5.1f}->{summary['sum_8t_wall_b']:5.1f} ({summary['sum_8t_wall_pct']:+6.2f}%) | "
        f"total_pxdiff={summary['total_pixels_diff']} all_1t==8t:{summary['all_1t_8t_identical']}"
    )

    if args.out_json:
        out_p = Path(args.out_json)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(summary, indent=2) + "\n")


if __name__ == "__main__":
    main()
