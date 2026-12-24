"""Shared helpers for the test/benchmark harness (imported by the other scripts; not run directly).

Holds the size rule, the refusal limits (PLAN.md), a strict PNG chunk scan and the Pillow
"reference loader" that turns any supported PNG into the straight RGBA8 our tool should see.
"""
import csv
import hashlib
import os
import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
FACTORS = ["2", "3", "4", "5", "-2", "-3", "-4", "-5"]
OUTPUT_LIMIT = 67_108_864   # output pixels: image.MAX_RASTER_PIXELS (64 Mi), see PLAN.md
INPUT_LIMIT = 32_000_000   # input pixels, image.Caps.default()
PNG_SIG = b"\x89PNG\r\n\x1a\n"


class BadPng(Exception):
    pass


def scan_png(data):
    """Walk all chunks, checking signature, lengths, CRCs and IEND. Returns header facts."""
    if data[:8] != PNG_SIG:
        raise BadPng("not a PNG (bad signature)")
    pos, info, idat = 8, {"trns": None, "apng": False}, []
    while True:
        if pos + 12 > len(data):
            raise BadPng("truncated")
        n = struct.unpack(">I", data[pos:pos + 4])[0]
        typ, body = data[pos + 4:pos + 8], data[pos + 8:pos + 8 + n]
        if pos + 12 + n > len(data):
            raise BadPng("truncated chunk")
        if struct.unpack(">I", data[pos + 8 + n:pos + 12 + n])[0] != zlib.crc32(typ + body):
            raise BadPng("bad CRC in " + typ.decode("latin1"))
        if pos == 8:
            if typ != b"IHDR" or n != 13:
                raise BadPng("IHDR missing")
            w, h, depth, ctype, _, _, interlace = struct.unpack(">IIBBBBB", body)
            info.update(w=w, h=h, depth=depth, ctype=ctype, interlace=interlace)
        elif typ == b"tRNS":
            info["trns"] = body
        elif typ == b"acTL" and not idat:
            info["apng"] = True
        elif typ == b"IDAT":
            idat.append(body)
        elif typ == b"IEND":
            break
        pos += 12 + n
    if not idat:
        raise BadPng("no IDAT")
    info["idat"] = b"".join(idat)
    return info


def out_size(w, h, factor):
    k = int(factor)
    if k > 0:
        return w * k, h * k
    k = -k
    return max(1, (2 * w + k) // (2 * k)), max(1, (2 * h + k) // (2 * k))


def out_path(src, factor):
    src = Path(src)
    k = int(factor)
    return src.with_name(f"{src.stem}_{'x' if k > 0 else 'div'}{abs(k)}.png")


def refusal(info, factor):
    """Why the tool is expected to refuse this (valid) input, or None."""
    if info["apng"]:
        return "animated PNG"
    if info["w"] * info["h"] > INPUT_LIMIT:
        return "input limit"
    w, h = out_size(info["w"], info["h"], factor)
    return "limit" if w * h > OUTPUT_LIMIT else None


def _raw_rgb16(info):
    """Minimal decoder for 16-bit RGB samples (only needed for 16-bit RGB + tRNS, which
    Pillow gets wrong). Returns a (h, w, 3) uint16 numpy array. Slow; small files only."""
    import numpy as np
    raw, pos, bpp = zlib.decompress(info["idat"]), 0, 6
    w, h = info["w"], info["h"]
    out = np.zeros((h, w, 3), np.uint16)
    passes = [(0, 0, 1, 1)] if not info["interlace"] else [
        (0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4), (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2)]
    for x0, y0, dx, dy in passes:
        xs, ys = range(x0, w, dx), range(y0, h, dy)
        if not xs or not ys:
            continue
        stride = len(xs) * bpp
        prev = bytearray(stride)
        for y in ys:
            f, line = raw[pos], bytearray(raw[pos + 1:pos + 1 + stride])
            pos += 1 + stride
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                if f == 1:
                    p = a
                elif f == 2:
                    p = b
                elif f == 3:
                    p = (a + b) // 2
                elif f == 4:
                    q = a + b - c
                    pa, pb, pc = abs(q - a), abs(q - b), abs(q - c)
                    p = a if pa <= pb and pa <= pc else b if pb <= pc else c
                else:
                    p = 0
                line[i] = (line[i] + p) & 255
            out[y, x0::dx] = np.frombuffer(bytes(line), ">u2").reshape(len(xs), 3)
            prev = line
    return out


def load_reference(path, info=None):
    """Pillow's view of `path` as straight RGBA8, with 16-bit reduced by high byte (v >> 8).

    Pillow 13 facts this relies on / works around:
      * 16-bit RGB, RGBA, grey+alpha: Pillow already keeps the high byte on open.
      * 16-bit grey opens as I;16 and convert("RGBA") would CLIP; we shift with numpy.
      * tRNS on 16-bit grey / 16-bit RGB / 2- and 4-bit grey is not applied correctly by
        convert("RGBA"); we compare raw sample values ourselves.
    """
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = None
    if info is None:
        info = scan_png(Path(path).read_bytes())
    depth, ctype, trns = info["depth"], info["ctype"], info["trns"]
    im = Image.open(path)
    im.load()
    if depth == 16 and ctype == 0:
        import numpy as np
        v = np.asarray(im).astype(np.uint16)
        g = (v >> 8).astype(np.uint8)
        a = np.full(g.shape, 255, np.uint8)
        if trns is not None:
            a[v == struct.unpack(">H", trns)[0]] = 0
        return Image.fromarray(np.dstack([g, g, g, a]), "RGBA")
    if depth == 16 and ctype == 2 and trns is not None:
        import numpy as np
        v = _raw_rgb16(info)
        a = np.where((v == np.array(struct.unpack(">HHH", trns))).all(axis=2), 0, 255).astype(np.uint8)
        return Image.fromarray(np.dstack([(v >> 8).astype(np.uint8), a]), "RGBA")
    if depth in (2, 4) and ctype == 0 and trns is not None:
        g = im.convert("L")
        key = struct.unpack(">H", trns)[0] * (255 // ((1 << depth) - 1))
        a = g.point([0 if i == key else 255 for i in range(256)])
        return Image.merge("RGBA", (g, g, g, a))
    return im.convert("RGBA")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def find_pngs(directory):
    return sorted(p for p in Path(directory).iterdir() if p.is_file() and p.suffix.lower() == ".png")


def write_csv(path, header, rows):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)


def md_table(header, rows):
    line = lambda cells: "| " + " | ".join(str(c).replace("|", "\\|") for c in cells) + " |"
    return "\n".join([line(header), line(["---"] * len(header))] + [line(r) for r in rows]) + "\n"


def cpu_model():
    try:
        for line in open("/proc/cpuinfo"):
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return "unknown"


def machine_lines():
    return [f"CPU: {cpu_model()} ({os.cpu_count()} logical CPUs)",
            "Load average at start: %.2f %.2f %.2f" % os.getloadavg()]
