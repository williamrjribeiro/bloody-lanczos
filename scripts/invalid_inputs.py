#!/usr/bin/env python3
"""Check that bad invocations and bad files are rejected without touching the file system.

usage: invalid_inputs.sh BIN

Builds results/tmp/invalid/ (run cwd) and, for each case, expects: exit 2 (usage) or 1 (other),
empty stdout, stderr starting "blood_lanczos: error: ", identical recursive directory listing
(so no output or temp file) and unchanged sha256 of every file. A .png-less file name may give
1 or 2. Also checks that re-running a valid case replaces the output with identical bytes.
Writes results/invalid.md; exit 1 on any failure.
"""
import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

from harness_common import ROOT, RESULTS, PNG_SIG, find_pngs, md_table, out_path, scan_png, sha256

SCRATCH = RESULTS / "tmp" / "invalid"
PREFIX = "blood_lanczos: error: "


def snapshot():
    return {str(p.relative_to(SCRATCH)): ("dir" if p.is_dir() else sha256(p))
            for p in sorted(SCRATCH.rglob("*"))}


def build():
    """Fill the scratch dir; returns (valid png, [(file, case name)])."""
    from PIL import Image
    shutil.rmtree(SCRATCH, ignore_errors=True)
    SCRATCH.mkdir(parents=True)
    img = SCRATCH / "img.png"
    syn = ROOT / "testdata" / "synthetic"
    for p in find_pngs(syn) if syn.is_dir() else []:
        try:
            info = scan_png(p.read_bytes())
        except Exception:
            continue
        if not info["apng"] and 64 <= info["w"] * info["h"] <= 65536:
            shutil.copyfile(p, img)
            break
    else:
        Image.effect_mandelbrot((40, 30), (-2, -1.2, 1, 1.2), 50).convert("RGB").save(img)
    good = img.read_bytes()
    i = good.index(b"IDAT")
    crc_at = i + 4 + int.from_bytes(good[i - 4:i], "big")
    files = {
        "empty.png": b"",
        "truncated.png": good[:len(good) // 2],
        "no_iend.png": good[:-12],
        "badcrc.png": good[:crc_at] + bytes([good[crc_at] ^ 1]) + good[crc_at + 1:],
        "badsig.png": b"\x89PNX" + good[4:],
        "sig_only.png": PNG_SIG,
        "text.png": b"this is not a png\n",
        "valid_png.txt": good,
    }
    for name, data in files.items():
        (SCRATCH / name).write_bytes(data)
    Image.open(img).convert("RGB").save(SCRATCH / "jpeg.png", "JPEG")
    bad = [(SCRATCH / n, n) for n in list(files) + ["jpeg.png"]]
    provided = ROOT / "testdata" / "invalid"
    if provided.is_dir():
        for p in sorted(provided.iterdir()):
            if p.is_file() and p.suffix.lower() != ".md":
                dest = SCRATCH / f"td_{p.name}"
                shutil.copyfile(p, dest)
                bad.append((dest, f"testdata/invalid/{p.name}"))
    apngs = sorted(syn.glob("syn_apng*.png")) if syn.is_dir() else []
    for p in apngs:
        shutil.copyfile(p, SCRATCH / p.name)
        bad.append((SCRATCH / p.name, f"APNG {p.name}"))
    if not apngs:
        a, b = Image.new("RGB", (8, 8), "red"), Image.new("RGB", (8, 8), "blue")
        a.save(SCRATCH / "apng.png", save_all=True, append_images=[b])
        assert scan_png((SCRATCH / "apng.png").read_bytes())["apng"]
        bad.append((SCRATCH / "apng.png", "APNG (generated)"))
    (SCRATCH / "dir.png").mkdir()
    # an older output next to a broken input must survive a failed run
    (SCRATCH / "truncated_x2.png").write_bytes(b"earlier output")
    return img, bad


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("bin")
    binary = str(Path(ap.parse_args().bin).resolve())
    if not os.access(binary, os.X_OK):
        sys.exit(f"not executable: {binary}")
    img, bad = build()
    a = str(img)
    cases = [("no args", [], {2}), ("one arg", [a], {2}), ("three args", [a, "2", "2"], {2}),
             ("relative path", ["img.png", "2"], {2}), ("./ relative path", ["./img.png", "2"], {2})]
    cases += [(f"factor {f!r}", [a, f], {2}) for f in ["1", "0", "6", "-1", "+2", "02", "2.0", "abc", ""]]
    cases += [("missing file", [str(SCRATCH / "nope.png"), "2"], {1}),
              ("directory dir.png", [str(SCRATCH / "dir.png"), "2"], {1})]
    for path, name in bad:
        cases.append((name, [str(path), "2"], {1} if path.suffix.lower() == ".png" else {1, 2}))
        if path.name in ("truncated.png", "badcrc.png"):
            cases.append((f"{name} (factor -3)", [str(path), "-3"], {1}))

    env = {k: v for k, v in os.environ.items() if k != "BLOOD_LANCZOS_TIMING"}
    run = lambda argv: subprocess.run([binary, *argv], capture_output=True, cwd=SCRATCH, env=env, timeout=120)
    rows, failures = [], 0
    for name, argv, want in cases:
        before = snapshot()
        p = run(argv)
        after = snapshot()
        err = p.stderr.decode(errors="replace").strip()
        problems = []
        if p.returncode not in want:
            problems.append(f"exit {p.returncode}")
        if p.stdout:
            problems.append("stdout not empty")
        if not err:
            problems.append("stderr empty")
        elif not err.startswith(PREFIX):
            problems.append("stderr lacks prefix")
        if after != before:
            changed = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
            problems.append(f"files changed: {changed}")
        failures += bool(problems)
        rows.append([name, "/".join(map(str, sorted(want))), p.returncode, err.splitlines()[0][:90] if err else "",
                     "; ".join(problems) or "pass"])

    # valid run twice: replaces its own output, leaves the source alone
    for factor in ("2", "-2"):
        before = snapshot()
        dest = out_path(img, factor)
        p1 = run([a, factor])
        first = dest.read_bytes() if dest.exists() else None
        p2 = run([a, factor])
        second = dest.read_bytes() if dest.exists() else None
        after = snapshot()
        added = after.pop(dest.name, None)
        problems = []
        if p1.returncode or p2.returncode:
            problems.append(f"exit {p1.returncode},{p2.returncode}")
        if first is None or added is None or first != second:
            problems.append("output missing or differs between runs")
        if after != before:
            problems.append("source or other files changed / temp file left")
        failures += bool(problems)
        rows.append([f"valid run twice (factor {factor})", "0", p2.returncode, "", "; ".join(problems) or "pass"])

    header = ["case", "want exit", "got", "stderr (first line)", "result"]
    summary = f"{len(rows)} cases, {failures} FAILED"
    (RESULTS / "invalid.md").write_text(
        f"# Invalid input checks\n\nBinary: `{binary}`\n\n{summary}\n\n{md_table(header, rows)}")
    for r in rows:
        if r[4] != "pass":
            print(f"FAIL {r[0]}: {r[4]} | {r[3]}", file=sys.stderr)
    print(summary)
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
