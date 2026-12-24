#!/usr/bin/env python3
"""Check that two builds of the tool write byte-identical outputs.

usage: same_output.py BIN_A BIN_B IMAGE_DIR...      (dirs are not searched recursively)

Runs both binaries on separate copies (in results/tmp/same/) of every *.png in the given dirs
with all 8 factors, and compares the sha256 of each output (or the exit code when a run is
refused). Prints every difference and a summary line; exit 1 if anything differs.
"""
import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

from harness_common import RESULTS, FACTORS


def run(binary, path, factor):
    r = subprocess.run([binary, str(path), factor], capture_output=True, text=True)
    if r.returncode:
        return f"exit {r.returncode}"
    out = Path(r.stdout.strip())
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    out.unlink()
    return digest


def main():
    if len(sys.argv) < 4 or sys.argv[1] in ("-h", "--help"):
        sys.exit(__doc__)
    bins = [str(Path(b).resolve()) for b in sys.argv[1:3]]
    tmp = RESULTS / "tmp" / "same"
    shutil.rmtree(tmp, ignore_errors=True)
    cases = differ = 0
    for d in sys.argv[3:]:
        for img in sorted(Path(d).glob("*.png")):
            copies = []
            for side in ("a", "b"):
                (tmp / side).mkdir(parents=True, exist_ok=True)
                copies.append(tmp / side / img.name)
                shutil.copyfile(img, copies[-1])
            for f in FACTORS:
                a, b = (run(binary, copy, f) for binary, copy in zip(bins, copies))
                cases += 1
                if a != b:
                    differ += 1
                    print(f"DIFF {img} {f}: {a} vs {b}")
            for c in copies:
                c.unlink()
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"{cases} cases, {differ} differ")
    sys.exit(1 if differ else 0)


if __name__ == "__main__":
    main()
