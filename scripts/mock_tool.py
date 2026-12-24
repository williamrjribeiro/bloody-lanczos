#!/usr/bin/env python3
"""Stand-in for the real blood_lanczos binary, used ONLY to test the harness.

Implements the same CLI contract with Pillow (premultiplied Lanczos via RGBA resize).
usage: mock_tool.py /abs/path/img.png FACTOR      (FACTOR: 2 3 4 5 -2 -3 -4 -5)
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from harness_common import (BadPng, FACTORS, load_reference, out_path, out_size, refusal, scan_png)


def die(code, msg):
    print(f"blood_lanczos: error: {msg}", file=sys.stderr)
    sys.exit(code)


def main(argv):
    if argv == ["--help"]:
        print(__doc__)
        return
    if len(argv) != 2:
        die(2, "expected exactly two arguments: PATH FACTOR")
    path, factor = argv
    if not path.startswith("/"):
        die(2, "path must be absolute")
    if factor not in FACTORS:
        die(2, "bad factor")
    if not path.lower().endswith(".png"):
        die(2, "path must end in .png")
    t0 = time.perf_counter()
    try:
        with open(path, "rb") as f:
            data = f.read()
        info = scan_png(data)
        why = refusal(info, factor)
        if why:
            die(1, f"refused: {why}")
        im = load_reference(path, info)
    except (OSError, BadPng, ValueError, SyntaxError) as e:
        die(1, str(e))
    from PIL import Image
    t1 = time.perf_counter()
    res = im.resize(out_size(info["w"], info["h"], factor), Image.Resampling.LANCZOS)
    t2 = time.perf_counter()
    import io
    if res.getextrema()[3][0] == 255:
        res = res.convert("RGB")
    buf = io.BytesIO()
    res.save(buf, "PNG")
    t3 = time.perf_counter()
    dest = out_path(path, factor)
    tmp = f"{dest}.tmp-{os.getpid()}"
    try:
        with open(tmp, "wb") as f:
            f.write(buf.getbuffer())
        os.replace(tmp, dest)
    except OSError as e:
        if os.path.exists(tmp):
            os.remove(tmp)
        die(1, str(e))
    t4 = time.perf_counter()
    if os.environ.get("BLOOD_LANCZOS_TIMING") == "1":
        print("timing decode_ms=%.3f resample_ms=%.3f encode_ms=%.3f write_ms=%.3f"
              % ((t1 - t0) * 1e3, (t2 - t1) * 1e3, (t3 - t2) * 1e3, (t4 - t3) * 1e3), file=sys.stderr)
    print(dest)


if __name__ == "__main__":
    main(sys.argv[1:])
