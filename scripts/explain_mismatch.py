#!/usr/bin/env python3
"""Explain the ours-vs-Pillow differences with an exact float64 model (scripts/exact_model.py).

usage: explain_mismatch.py [--work DIR] [-j N]     (run run_factors.py and compare_pillow.py first)

For every case in results/correctness.csv, in the same 8-bit premultiplied metric as
compare_pillow.py (colour round(c*a/255), alpha as is, all 4 channels):
  ours  vs EXACT      (our PNG output vs the float64 model of the same maths)
  pillow vs EXACT     (real Pillow 13 LANCZOS vs the same model)
  ours  vs pillow     (must reproduce results/correctness.csv)
and checks PILLOW_EMU (bit-exact Pillow emulation) against real Pillow, and OURS_F32 (f32 model
of src/resample.blood) against our PNGs, byte for byte.
For the failing cases it also attributes Pillow's error to its rounding steps: EXACT with one
Pillow step switched on, and PILLOW_EMU with one step switched off (vs ours, with the gate).
Writes results/explain.{csv,md}.
"""
import argparse
import csv
import json
import os
import sys
import time
from multiprocessing import Pool
from pathlib import Path

import numpy as np

import exact_model as em
from harness_common import RESULTS, load_reference, md_table, out_size, scan_png, write_csv

MAX_ABS, MAX_MEAN, MAX_PCT_GT1 = 3, 0.5, 1.0  # the PLAN.md gate, unchanged
STEPS = ["premul8", "fixed", "round_mid", "final8"]
STEP_TEXT = {"premul8": "8-bit premultiplied source", "fixed": "22-bit fixed-point coefficients",
             "round_mid": "8-bit intermediate", "final8": "8-bit premultiplied result + integer unpremultiply"}


def premul(x):
    x = x.astype(np.int32)
    out = x.copy()
    out[..., :3] = (x[..., :3] * x[..., 3:] * 2 + 255) // 510
    return out


class Acc:
    """max / sum / count>1 of |premul(a) - premul(b)|, accumulated over bands."""

    def __init__(self):
        self.mx = self.total = self.gt1 = self.n = 0

    def add(self, pa, pb):
        d = np.abs(pa - pb)
        self.mx = max(self.mx, int(d.max()))
        self.total += int(d.sum(dtype=np.int64))
        self.gt1 += int((d > 1).sum())
        self.n += d.size
        return d

    def stats(self):
        return self.mx, self.total / self.n, 100.0 * self.gt1 / self.n

    def ok(self):
        mx, mean, pct = self.stats()
        return mx <= MAX_ABS and mean <= MAX_MEAN and pct <= MAX_PCT_GT1


def run_case(task):
    label, factor, source, output, failing = task
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = None
    t0 = time.perf_counter()
    info = scan_png(Path(source).read_bytes())
    ref = load_reference(source, info)
    src = np.asarray(ref)
    size = out_size(info["w"], info["h"], factor)
    pil_img = ref.resize(size, Image.Resampling.LANCZOS)
    pil = np.asarray(pil_img)
    with Image.open(output) as im:
        ours = np.asarray(im.convert("RGBA"))
    del pil_img
    ow, oh = size
    oe, pe, op = Acc(), Acc(), Acc()
    emu_bytes = 0
    partial_gt1 = op_gt1 = 0     # ours-vs-pillow >1 diffs on pixels with exact alpha in 1..254
    ties = op_nz = 0             # ours-vs-pillow nonzero diffs where EXACT premul is within 0.05 of k+0.5
    oe_worst = None
    f32_bytes = 0
    tie_dist = -1.0   # max distance from k+0.5 of EXACT's unrounded value where ours != EXACT
    emu_gen = em.resize_bands(src, ow, oh, em.PILLOW_EMU)
    f32_gen = em.resize_bands(src, ow, oh, em.OURS_F32)
    for (y0, y1, ex, raw), (_, _, emu), (_, _, o32) in zip(
            em.resize_bands(src, ow, oh, em.EXACT, raw=True), emu_gen, f32_gen):
        f32_bytes += int((o32 != ours[y0:y1]).sum())
        # unrounded straight value of EXACT, and how far from a rounding boundary (k + 0.5) it is
        # wherever our straight output differs from EXACT's
        sa = np.clip(raw[..., 3:], 0.0, 255.0)
        st = np.concatenate([np.clip(raw[..., :3] * (255.0 / np.maximum(sa, 0.5)), 0.0, 255.0), sa], axis=2)
        diff = (ours[y0:y1] != ex) & np.broadcast_to(sa >= 0.5, ex.shape)
        if diff.any():
            tie_dist = max(tie_dist, float(np.abs(st[diff] - np.floor(st[diff]) - 0.5).max()))
        po, pp, px = premul(ours[y0:y1]), premul(pil[y0:y1]), premul(ex)
        d_oe = oe.add(po, px)
        pe.add(pp, px)
        d_op = op.add(po, pp)
        emu_bytes += int((emu != pil[y0:y1]).sum())
        a = ex[..., 3:]
        partial = np.broadcast_to((a > 0) & (a < 255), d_op.shape)
        big = d_op > 1
        op_gt1 += int(big.sum())
        partial_gt1 += int((big & partial).sum())
        # the metric's colour value is round(c*a/255) of the straight 8-bit output; for the tie
        # check use the exact premultiplied float (alpha channel: the float alpha itself)
        frac = np.abs(np.abs(raw - np.floor(raw)) - 0.5)
        nz = d_op != 0
        op_nz += int(nz.sum())
        ties += int((nz & (frac < 0.05)).sum())
        if d_oe.max() > 1 and oe_worst is None:
            yy, xx, cc = np.unravel_index(int(np.argmax(d_oe)), d_oe.shape)
            oe_worst = (y0 + int(yy), int(xx), int(cc), ours[y0 + yy, xx].tolist(), ex[yy, xx].tolist(),
                        raw[yy, xx].round(3).tolist())
    row = dict(image=label, factor=factor, in_w=info["w"], in_h=info["h"], out_w=ow, out_h=oh)
    for name, acc in (("ours_exact", oe), ("pillow_exact", pe), ("ours_pillow", op)):
        mx, mean, pct = acc.stats()
        row.update({f"{name}_max": mx, f"{name}_mean": round(mean, 4), f"{name}_pct_gt1": round(pct, 4)})
    row["ours_pillow_gate"] = "pass" if op.ok() else "FAIL"
    row["emu_vs_pillow_diff_bytes"] = emu_bytes
    row["oursf32_vs_ours_diff_bytes"] = f32_bytes
    row["ours_ne_exact_max_dist_from_half"] = "" if tie_dist < 0 else f"{tie_dist:.2e}"
    row["partial_alpha_share_of_ours_pillow_gt1"] = round(100.0 * partial_gt1 / op_gt1, 1) if op_gt1 else ""
    row["tie_share_of_ours_pillow_nonzero"] = round(100.0 * ties / op_nz, 1) if op_nz else ""
    row["ours_exact_worst"] = "" if oe_worst is None else json.dumps(oe_worst)
    if failing:
        px = premul(em.resize(src, ow, oh, em.EXACT))
        po = premul(ours)
        for s in STEPS:
            one = dict(em.EXACT, **{s: True})
            acc = Acc()
            acc.add(premul(em.resize(src, ow, oh, one)), px)
            mx, mean, pct = acc.stats()
            row[f"only_{s}_vs_exact"] = f"{mx}/{mean:.4f}/{pct:.4f}"
            loo = dict(em.PILLOW_EMU, **{s: False})
            acc = Acc()
            acc.add(premul(em.resize(src, ow, oh, loo)), po)
            mx, mean, pct = acc.stats()
            row[f"pillow_without_{s}_vs_ours"] = f"{mx}/{mean:.4f}/{pct:.4f} {'pass' if acc.ok() else 'FAIL'}"
    row["seconds"] = round(time.perf_counter() - t0, 2)
    return row


def dist(vals):
    v = np.asarray(vals, float)
    return [f"{v.min():.4g}", f"{np.median(v):.4g}", f"{np.percentile(v, 95):.4g}", f"{v.max():.4g}"]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--work", default=str(RESULTS / "tmp" / "work"))
    ap.add_argument("-j", type=int, default=min(4, os.cpu_count() or 1))
    args = ap.parse_args()
    t_start = time.perf_counter()
    manifest = {(e["label"], e["factor"]): e for e in json.loads((Path(args.work) / "manifest.json").read_text())}
    with open(RESULTS / "correctness.csv") as f:
        corr = list(csv.DictReader(f))
    tasks = []
    for c in corr:
        e = manifest[(c["image"], c["factor"])]
        tasks.append((c["image"], c["factor"], e["source"], e["output"], c["result"] != "pass"))
    # biggest outputs first so the long ones do not end up last
    sizes = {t: out_size(*image_size(t[2]), t[1]) for t in tasks}
    tasks.sort(key=lambda t: -sizes[t][0] * sizes[t][1])
    with Pool(args.j) as pool:
        rows = {(r["image"], r["factor"]): r for r in pool.imap_unordered(run_case, tasks)}
    rows = [rows[(c["image"], c["factor"])] for c in corr]
    wall = time.perf_counter() - t_start

    # reproduction of correctness.csv
    mism = []
    for c, r in zip(corr, rows):
        if (str(r["ours_pillow_max"]) != c["max"] or f"{r['ours_pillow_mean']:.4f}" != c["mean"]
                or f"{r['ours_pillow_pct_gt1']:.4f}" != c["pct_gt1"] or r["ours_pillow_gate"] != c["result"]):
            mism.append(f"{c['image']} {c['factor']}")
    keys = list(dict.fromkeys(k for r in rows for k in r))
    write_csv(RESULTS / "explain.csv", keys, [[r.get(k, "") for k in keys] for r in rows])

    fails = [r for r in rows if r["ours_pillow_gate"] != "pass"]
    emu_bad = [r for r in rows if r["emu_vs_pillow_diff_bytes"]]
    oe_gt1 = [r for r in rows if r["ours_exact_max"] > 1]
    f32_bad = [r for r in rows if r["oursf32_vs_ours_diff_bytes"]]
    oe_nz = [r for r in rows if r["ours_exact_max"] > 0]
    tie_max = max((float(r["ours_ne_exact_max_dist_from_half"]) for r in rows
                   if r["ours_ne_exact_max_dist_from_half"] != ""), default=None)
    md = [f"# Why ours and Pillow differ: comparison with an exact float64 model\n",
          f"Generated by `scripts/explain_mismatch.py` (models in `scripts/exact_model.py`). "
          f"{len(rows)} cases, {len(fails)} failing the ours-vs-Pillow gate. Wall time {wall:.0f} s "
          f"with {args.j} processes.\n",
          "Metric: the gate's 8-bit premultiplied space (colour round(c*a/255), alpha as is, all 4 channels). "
          "EXACT = the same Lanczos3 maths in float64 (premultiply c*a/255 unrounded, float64 weights, "
          "intermediate clamped to [0,255] but not rounded, our unpremultiply rule, rounded once). "
          "PILLOW_EMU = numpy emulation of every Pillow 13.0.0 rounding step (MULDIV255 premultiply, "
          "22-bit coefficients, clip8 after each pass, integer unpremultiply of Convert.c rgba2rgbA).\n",
          "## Checks\n",
          f"- PILLOW_EMU vs real Pillow: {'byte-identical on all ' + str(len(rows)) + ' cases' if not emu_bad else str(len(emu_bad)) + ' cases differ: ' + ', '.join(r['image'] + ' ' + r['factor'] for r in emu_bad)}.",
          f"- OURS_F32 (f32 numpy model of src/resample.blood) vs our binary's PNGs: "
          + (f"byte-identical on all {len(rows)} cases." if not f32_bad else
             f"{len(f32_bad)} cases differ (bytes): " + ", ".join(f"{r['image']} {r['factor']} {r['oursf32_vs_ours_diff_bytes']}" for r in f32_bad) + "."),
          f"- ours vs EXACT is nonzero in {len(oe_nz)} of {len(rows)} cases. Wherever our straight output "
          f"differs from EXACT's, EXACT's unrounded value is within {tie_max:.2e} of a rounding boundary k+0.5 "
          f"(an f32-vs-f64 coin flip at a near-tie, not an algorithmic difference).",
          f"- ours vs Pillow reproduces results/correctness.csv: {'yes, all rows' if not mism else 'NO for ' + ', '.join(mism)}.",
          f"- cases where ours deviates from EXACT by more than 1: {len(oe_gt1)}"
          + ("" if not oe_gt1 else " (" + ", ".join(f"{r['image']} {r['factor']} max {r['ours_exact_max']}" for r in oe_gt1) + ")") + ".\n",
          "## Summary (min / median / p95 / max over cases)\n"]
    for title, group in (("Failing cases", fails), ("All cases", rows)):
        tr = []
        for name, lab in (("ours_exact", "ours vs EXACT"), ("pillow_exact", "Pillow vs EXACT"),
                          ("ours_pillow", "ours vs Pillow")):
            for m in ("max", "mean", "pct_gt1"):
                tr.append([lab, m] + dist([r[f"{name}_{m}"] for r in group]))
        md.append(f"### {title} ({len(group)})\n")
        md.append(md_table(["comparison", "metric", "min", "median", "p95", "max"], tr))
    passes_vs_exact = sum(1 for r in rows if r["pillow_exact_max"] <= MAX_ABS and r["pillow_exact_mean"] <= MAX_MEAN
                          and r["pillow_exact_pct_gt1"] <= MAX_PCT_GT1)
    ours_vs_exact = sum(1 for r in rows if r["ours_exact_max"] <= MAX_ABS and r["ours_exact_mean"] <= MAX_MEAN
                        and r["ours_exact_pct_gt1"] <= MAX_PCT_GT1)
    md.append(f"\nGate applied against EXACT instead of Pillow (for information only, the real gate is vs Pillow): "
              f"ours passes {ours_vs_exact}/{len(rows)}, Pillow passes {passes_vs_exact}/{len(rows)}.\n")
    md.append("## Failing cases (max / mean / pct>1)\n")
    md.append(md_table(
        ["image", "factor", "ours vs EXACT", "Pillow vs EXACT", "ours vs Pillow", "share of >1 on partial alpha %",
         "share of diffs at .5 ties %"],
        [[r["image"], r["factor"]] + [f"{r[n + '_max']} / {r[n + '_mean']:.4f} / {r[n + '_pct_gt1']:.4f}"
                                      for n in ("ours_exact", "pillow_exact", "ours_pillow")]
         + [r["partial_alpha_share_of_ours_pillow_gt1"], r["tie_share_of_ours_pillow_nonzero"]] for r in fails]))
    md.append("\n## Attribution of Pillow's error (failing cases)\n")
    md.append("Left: EXACT with ONE Pillow rounding step switched on, vs EXACT (max/mean/pct>1). "
              "Right: PILLOW_EMU with ONE step switched off, vs OURS, with the gate verdict.\n")
    md.append(md_table(["image", "factor"] + [f"only {s}" for s in STEPS] + [f"Pillow w/o {s} vs ours" for s in STEPS],
                       [[r["image"], r["factor"]] + [r[f"only_{s}_vs_exact"] for s in STEPS]
                        + [r[f"pillow_without_{s}_vs_ours"] for s in STEPS] for r in fails]))
    md.append("\nSteps: " + "; ".join(f"`{k}` = {v}" for k, v in STEP_TEXT.items()) + ".\n")
    md.append("\n## Explanation\n\nEXPLANATION_PLACEHOLDER\n")
    md.append(f"\n## Reproduce\n\n```\npython3 scripts/run_factors.py bin/blood_lanczos testdata/synthetic testdata/real testdata/real/big\n"
              f"python3 scripts/compare_pillow.py\npython3 scripts/explain_mismatch.py   # -j N processes\n"
              f"python3 scripts/exact_model.py testdata/synthetic/syn_greya8.png 2   # single-case PILLOW_EMU check\n```\n")
    out = RESULTS / "explain.md"
    old = out.read_text() if out.exists() else ""
    text = "\n".join(md)
    # keep a hand-written explanation across re-runs
    if "## Explanation\n" in old and "EXPLANATION_PLACEHOLDER" not in old:
        expl = old.split("## Explanation\n", 1)[1].split("\n## Reproduce", 1)[0].strip()
        text = text.replace("EXPLANATION_PLACEHOLDER", expl)
    out.write_text(text)
    print(f"{len(rows)} cases in {wall:.1f} s; {len(fails)} failing; PILLOW_EMU mismatching cases: {len(emu_bad)}; "
          f"OURS_F32 mismatching cases: {len(f32_bad)}; correctness.csv mismatches: {len(mism)}; "
          f"ours-vs-EXACT >1: {len(oe_gt1)}")
    slow = sorted(rows, key=lambda r: -r["seconds"])[:3]
    print("slowest:", ", ".join(f"{r['image']} {r['factor']} {r['seconds']} s" for r in slow))


def image_size(path):
    from PIL import Image
    with Image.open(path) as im:
        return im.size


if __name__ == "__main__":
    main()
