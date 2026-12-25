#!/usr/bin/env python3
"""Pillow 13.0.0 Lanczos3 wrapper for the comparison benchmark.

CLI: pillow_resize.py INPUT.png FACTOR OUTPUT.png
One process does the whole job: decode PNG, resize with Image.Resampling.LANCZOS,
encode PNG with Pillow defaults (zlib level 6, adaptive filtering) and write
OUTPUT.png. Pillow's resampler premultiplies RGBA internally and is
single-threaded; PNG decode/encode are single-threaded as well. The whole-process
timing therefore includes Python interpreter start-up and imports.
"""
import sys

from PIL import Image

FACTORS = {"2", "3", "4", "5", "-2", "-3", "-4", "-5"}


def out_size(w, h, factor):
    k = int(factor)
    if k > 0:
        return w * k, h * k
    k = -k
    return max(1, (2 * w + k) // (2 * k)), max(1, (2 * h + k) // (2 * k))


def main():
    if len(sys.argv) != 4 or sys.argv[2] not in FACTORS:
        sys.stderr.write("usage: pillow_resize.py INPUT.png FACTOR OUTPUT.png\n")
        return 2
    inp, factor, outp = sys.argv[1], sys.argv[2], sys.argv[3]
    Image.MAX_IMAGE_PIXELS = None
    with Image.open(inp) as im:
        im.load()
        # Decode to straight RGBA8, matching the existing Pillow benchmark and
        # reference loader (our synthetic inputs are 8-bit RGB/RGBA).
        rgba = im.convert("RGBA")
    size = out_size(rgba.width, rgba.height, factor)
    res = rgba.resize(size, Image.Resampling.LANCZOS)
    if res.getextrema()[3][0] == 255:
        res = res.convert("RGB")
    res.save(outp, "PNG")
    return 0


if __name__ == "__main__":
    sys.exit(main())
