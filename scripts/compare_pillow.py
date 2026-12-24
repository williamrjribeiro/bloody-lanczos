#!/usr/bin/env python3
"""Compare the outputs left by run_factors.py with Pillow's Lanczos3 (PLAN.md "Correctness tolerance").

usage: compare_pillow.py [--keep-ref] [--work DIR]      (run run_factors.py first; BIN is not re-run)

Reference: source opened with Pillow (16-bit reduced by high byte, see harness_common.load_reference),
converted to RGBA, resize((W,H), LANCZOS). Compared in 8-bit premultiplied space (colour
round(c*a/255), alpha as is), over all four channels. Gate: max <= 3 AND mean <= 0.5 AND
<= 1.0 % of values with |diff| > 1. Straight-RGB diff on pixels opaque in both is reported, not gated.
Writes results/correctness.{csv,md}; --keep-ref saves reference PNGs of the first two images
to results/ref/. Exit 1 on any failure or if there is nothing to compare.
"""
import argparse
import json
import sys
from pathlib import Path

from harness_common import RESULTS, load_reference, md_table, out_size, scan_png, write_csv

MAX_ABS, MAX_MEAN, MAX_PCT_GT1 = 3, 0.5, 1.0  # fixed in PLAN.md before any run; do not loosen
BAND = 256  # rows per block, to bound memory on large outputs


def compare(ref, got):
    import numpy as np
    w, h = ref.size
    mx = smx = 0
    total = gt1 = stotal = sn = 0
    for y in range(0, h, BAND):
        box = (0, y, w, min(h, y + BAND))
        a = np.asarray(ref.crop(box), dtype=np.int32)
        b = np.asarray(got.crop(box), dtype=np.int32)

        def premul(x):
            out = x.copy()
            out[..., :3] = (x[..., :3] * x[..., 3:] * 2 + 255) // 510
            return out

        d = np.abs(premul(a) - premul(b))
        mx = max(mx, int(d.max()))
        total += int(d.sum(dtype=np.int64))
        gt1 += int((d > 1).sum())
        opaque = (a[..., 3] == 255) & (b[..., 3] == 255)
        if opaque.any():
            s = np.abs(a[..., :3][opaque] - b[..., :3][opaque])
            smx = max(smx, int(s.max()))
            stotal += int(s.sum(dtype=np.int64))
            sn += s.size
    n = w * h * 4
    return mx, total / n, 100.0 * gt1 / n, (smx if sn else None), (stotal / sn if sn else None)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--keep-ref", action="store_true")
    ap.add_argument("--work", default=str(RESULTS / "tmp" / "work"))
    args = ap.parse_args()
    manifest = Path(args.work) / "manifest.json"
    if not manifest.exists():
        sys.exit(f"{manifest} not found: run run_factors.py first")
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = None

    rows, gated, failures, keep = [], [], 0, []
    cache = (None, None, None)
    for e in json.loads(manifest.read_text()):
        if e["status"].startswith("refused"):
            continue
        label, f = e["label"], e["factor"]
        try:
            if cache[0] != e["source"]:
                info = scan_png(Path(e["source"]).read_bytes())
                cache = (e["source"], info, load_reference(e["source"], info))
            _, info, src = cache
            size = out_size(info["w"], info["h"], f)
            ref = src.resize(size, Image.Resampling.LANCZOS)
            with Image.open(e["output"]) as im:
                got = im.convert("RGBA")
            if got.size != size:
                raise ValueError(f"size {got.size} != {size}")
        except Exception as ex:
            failures += 1
            rows.append([label, f, "", "", "", "", "", f"FAIL: {ex}"])
            continue
        if args.keep_ref:
            if label not in keep and len(keep) < 2:
                keep.append(label)
            if label in keep:
                (RESULTS / "ref").mkdir(parents=True, exist_ok=True)
                ref.save(RESULTS / "ref" / f"{label.replace('/', '__')[:-4]}_ref_{f}.png")
        mx, mean, pct, smx, smean = compare(ref, got)
        ok = mx <= MAX_ABS and mean <= MAX_MEAN and pct <= MAX_PCT_GT1
        failures += not ok
        rows.append([label, f, mx, f"{mean:.4f}", f"{pct:.4f}", "n/a" if smx is None else smx,
                     "n/a" if smean is None else f"{smean:.4f}", "pass" if ok else "FAIL"])
        gated.append((mx, mean, pct, label, f))
        if not ok:
            print(f"FAIL {label} {f}: max={mx} mean={mean:.4f} pct>1={pct:.4f}", file=sys.stderr)

    header = ["image", "factor", "max", "mean", "pct_gt1", "straight_max", "straight_mean", "result"]
    write_csv(RESULTS / "correctness.csv", header, rows)
    summary = [f"{len(rows)} comparisons, {failures} FAILED (gate: max<={MAX_ABS}, mean<={MAX_MEAN}, "
               f"pct_gt1<={MAX_PCT_GT1})"]
    if gated:
        for i, name, fmt in ((0, "max abs diff", "%d"), (1, "mean abs diff", "%.4f"), (2, "% values > 1", "%.4f")):
            w = max(gated, key=lambda g: g[i])
            summary.append(f"Worst {name}: {fmt % w[i]} ({w[3]}, factor {w[4]})")
    import PIL
    (RESULTS / "correctness.md").write_text(
        f"# Correctness vs Pillow {PIL.__version__} LANCZOS\n\nDifferences in 8-bit premultiplied space; "
        f"straight_* = straight RGB on pixels opaque in both (not gated).\n\n"
        + "".join(f"- {s}\n" for s in summary) + "\n" + md_table(header, rows))
    print("\n".join(summary))
    sys.exit(1 if failures or not rows else 0)


if __name__ == "__main__":
    main()
