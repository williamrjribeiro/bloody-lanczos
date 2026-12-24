#!/usr/bin/env python3
"""Run BIN on copies of every *.png in the given dirs with all 8 factors and check the results.

usage: run_factors.py BIN IMAGE_DIR...      (dirs are not searched recursively)

Checks per image+factor: exit code, stdout is exactly the expected output path, the output
loads in Pillow with the expected size, the copy's sha256 is unchanged, no stray files appear.
Expected refusals (exit 1, no output) are passes: output > 64 Mi (67,108,864) pixels ("limit"), input >
32 Mi pixels, animated PNG. Writes results/sizes.{csv,md}; copies, outputs and manifest.json
(used by compare_pillow.py) stay in results/tmp/work/. Exit 1 if anything fails.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from harness_common import (RESULTS, FACTORS, BadPng, find_pngs, md_table, out_path, out_size,
                            refusal, scan_png, sha256, write_csv)

WORK = RESULTS / "tmp" / "work"


def check(binary, copy, info, factor, env):
    """Returns (status, got_size_string, ok)."""
    from PIL import Image
    dest = out_path(copy, factor)
    before_files = set(os.listdir(copy.parent))
    digest = sha256(copy)
    try:
        p = subprocess.run([binary, str(copy), factor], capture_output=True, env=env, timeout=900,
                           cwd=copy.parent)
    except (OSError, subprocess.TimeoutExpired) as e:
        return f"FAIL: {e}", "", False
    problems, got = [], ""
    why = refusal(info, factor)
    new = set(os.listdir(copy.parent)) - before_files
    stderr = p.stderr.decode(errors="replace").strip()
    if why:
        if p.returncode != 1:
            problems.append(f"expected refusal ({why}) with exit 1, got {p.returncode}")
        if new:
            problems.append(f"files created on refusal: {sorted(new)}")
        if p.stdout or not stderr:
            problems.append("refusal needs empty stdout and a stderr message")
    else:
        if p.returncode != 0:
            problems.append(f"exit {p.returncode}: {stderr[:200]}")
        else:
            if p.stdout.decode(errors="replace") not in (f"{dest}\n", str(dest)):
                problems.append(f"stdout {p.stdout[:200]!r}")
            try:
                with Image.open(dest) as im:
                    im.load()
                    got = "%dx%d" % im.size
                    if im.size != out_size(info["w"], info["h"], factor):
                        problems.append("wrong size")
            except Exception as e:  # any decoder complaint is a failure
                problems.append(f"Pillow cannot load output: {e}")
        if new - {dest.name}:
            problems.append(f"stray files: {sorted(new - {dest.name})}")
    if sha256(copy) != digest:
        problems.append("SOURCE CHANGED")
    if problems:
        return "FAIL: " + "; ".join(problems), got, False
    return (f"refused ({why})" if why else "ok"), got, True


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("bin")
    ap.add_argument("dirs", nargs="+")
    args = ap.parse_args()
    binary = str(Path(args.bin).resolve())
    if not os.access(binary, os.X_OK):
        sys.exit(f"not executable: {binary}")
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = None
    env = {k: v for k, v in os.environ.items() if k != "BLOOD_LANCZOS_TIMING"}
    shutil.rmtree(WORK, ignore_errors=True)
    WORK.mkdir(parents=True)

    rows, manifest, failures, used = [], [], 0, set()
    for d in args.dirs:
        d = Path(d).resolve()
        pngs = find_pngs(d)
        if not pngs:
            print(f"warning: no PNGs in {d}", file=sys.stderr)
        for src in pngs:
            name = base = f"{d.name}__{src.stem}"
            n = 1
            while name in used:
                n += 1
                name = f"{base}_{n}"
            used.add(name)
            (WORK / name).mkdir()
            copy = WORK / name / src.name
            shutil.copyfile(src, copy)
            label = f"{d.name}/{src.name}"
            try:
                info = scan_png(copy.read_bytes())
            except BadPng as e:
                failures += 1
                rows.append([label, "", "", "", "", "", f"FAIL: harness cannot parse input: {e}"])
                continue
            mode = f"ct{info['ctype']}/{info['depth']}bit" + ("/adam7" if info["interlace"] else "") \
                + ("/trns" if info["trns"] is not None else "")
            for f in FACTORS:
                status, got, ok = check(binary, copy, info, f, env)
                failures += not ok
                rows.append([label, f"{info['w']}x{info['h']}", mode, f,
                             "%dx%d" % out_size(info["w"], info["h"], f), got, status])
                manifest.append({"label": label, "source": str(copy), "factor": f,
                                 "output": str(out_path(copy, f)), "status": status})
                if not ok:
                    print(f"{label} {f}: {status}", file=sys.stderr)
    (WORK / "manifest.json").write_text(json.dumps(manifest, indent=1))
    header = ["image", "WxH", "mode", "factor", "expected", "got", "status"]
    write_csv(RESULTS / "sizes.csv", header, rows)
    ok_n = sum(r[6] == "ok" for r in rows)
    ref_n = sum(r[6].startswith("refused") for r in rows)
    summary = f"{len(rows)} cases: {ok_n} ok, {ref_n} refused as expected, {failures} FAILED"
    (RESULTS / "sizes.md").write_text(f"# Factor runs\n\nBinary: `{binary}`\n\n{summary}\n\n{md_table(header, rows)}")
    print(summary)
    sys.exit(1 if failures or not rows else 0)


if __name__ == "__main__":
    main()
