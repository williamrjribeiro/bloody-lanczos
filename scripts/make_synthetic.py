#!/usr/bin/env python3
"""Generates the SYNTHETIC test images in testdata/synthetic/ and testdata/invalid/.

Deterministic (fixed seed, fixed ICC date). Most PNGs are written by hand with
zlib + struct so that bit depth, colour type, interlacing and chunks are exact.
Ends by verifying every file and printing a table; exits 1 on any surprise.

--big additionally writes testdata/synthetic/big/ (git-ignored, about 38 MB).
"""

import io
import struct
import sys
import zlib
from pathlib import Path

import numpy as np
from PIL import Image, ImageCms

ROOT = Path(__file__).resolve().parent.parent
SYN = ROOT / "testdata" / "synthetic"
BAD = ROOT / "testdata" / "invalid"

SIG = b"\x89PNG\r\n\x1a\n"
GREY, RGB, PAL, GREYA, RGBA = 0, 2, 3, 4, 6
CHANNELS = {GREY: 1, RGB: 3, PAL: 1, GREYA: 2, RGBA: 4}
# (x0, y0, dx, dy) of the seven Adam7 passes
ADAM7 = [(0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4),
         (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2)]


def chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def pack_row(samples, depth):
    """Packs one row of integer samples into bytes at the given bit depth."""
    if depth == 8:
        return bytes(samples.astype(np.uint8))
    if depth == 16:
        return samples.astype(">u2").tobytes()
    per = 8 // depth
    out = bytearray()
    values = samples.tolist()
    for i in range(0, len(values), per):
        byte = 0
        for k, v in enumerate(values[i:i + per]):
            byte |= v << (8 - depth * (k + 1))
        out.append(byte)
    return bytes(out)


def paeth(a, b, c):
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    return b if pb <= pc else c


def filter_rows(rows, bpp):
    """Applies filter types 0..4 in rotation, so decoders meet all of them."""
    out = bytearray()
    prev = bytes(len(rows[0]))
    for y, row in enumerate(rows):
        kind = y % 5
        out.append(kind)
        for i, x in enumerate(row):
            a = row[i - bpp] if i >= bpp else 0
            b = prev[i]
            c = prev[i - bpp] if i >= bpp else 0
            pred = (0, a, b, (a + b) // 2, paeth(a, b, c))[kind]
            out.append((x - pred) & 0xFF)
        prev = row
    return bytes(out)


def scanlines(pixels, depth, interlace):
    """pixels: (h, w, channels) integer array -> uncompressed IDAT stream."""
    h, w, ch = pixels.shape
    bpp = max(1, ch * depth // 8)
    passes = ADAM7 if interlace else [(0, 0, 1, 1)]
    out = bytearray()
    for x0, y0, dx, dy in passes:
        sub = pixels[y0::dy, x0::dx]
        if sub.shape[0] == 0 or sub.shape[1] == 0:
            continue
        rows = [pack_row(r.reshape(-1), depth) for r in sub]
        out += filter_rows(rows, bpp)
    return bytes(out)


def png(pixels, ctype, depth=8, interlace=0, palette=None, trns=None, extra=()):
    if pixels.ndim == 2:
        pixels = pixels[:, :, None]
    h, w, ch = pixels.shape
    assert ch == CHANNELS[ctype]
    out = SIG + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, depth, ctype, 0, 0, interlace))
    for kind, data in extra:
        out += chunk(kind, data)
    if palette is not None:
        out += chunk(b"PLTE", bytes(np.asarray(palette, dtype=np.uint8).reshape(-1)))
    if trns is not None:
        out += chunk(b"tRNS", trns)
    out += chunk(b"IDAT", zlib.compress(scanlines(pixels, depth, interlace), 9))
    return out + chunk(b"IEND", b"")


# ---- pixel content -------------------------------------------------------

def grid(w, h):
    y, x = np.mgrid[0:h, 0:w]
    return x, y


def colour_pattern(w, h):
    x, y = grid(w, h)
    r = (x * 255) // max(1, w - 1)
    g = (y * 255) // max(1, h - 1)
    b = (((x // 4) + (y // 4)) % 2) * 200 + 30
    return np.stack([r, g, b], axis=2)


def grey_pattern(w, h, depth):
    x, y = grid(w, h)
    top = (1 << depth) - 1
    v = ((x * top) // max(1, w - 1) + (y // 4) * max(1, top // 7)) % (top + 1)
    v[((x // 6) + (y // 6)) % 4 == 0] = 0
    v[((x // 6) + (y // 6)) % 4 == 2] = top
    return v


def wide16(w, h, phase=0):
    """16-bit samples whose low bytes vary, so high-byte reduction is observable."""
    x, y = grid(w, h)
    return (x * 1021 + y * 2039 + phase * 13107) % 65536


def alpha_ramp(w, h):
    x, _ = grid(w, h)
    return (x * 255) // max(1, w - 1)


def palette_of(n):
    i = np.arange(n)
    return np.stack([(i * 97 + 20) % 256, (i * 57 + 80) % 256, (255 - i * 29) % 256], axis=1)


def indices(w, h, n):
    x, y = grid(w, h)
    return ((x // 3) + (y // 3) * 3) % n


def disc(size, soft, hidden):
    """Opaque red disc and bar on transparent ground with the given hidden RGB."""
    ss = 8 if soft else 1
    y, x = (np.mgrid[0:size * ss, 0:size * ss] + 0.5) / ss
    c = size / 2
    inside = (x - c) ** 2 + (y - c * 0.8) ** 2 <= (size * 0.3) ** 2
    inside |= (np.abs(x - c) < size * 0.4) & (np.abs(y - size * 0.85) < 3)
    cover = inside.reshape(size, ss, size, ss).mean(axis=(1, 3))
    alpha = np.rint(cover * 255).astype(np.int64)
    if soft:
        # an extra linear feather on the left half
        fx, _ = grid(size, size)
        alpha = np.where(fx < c, alpha * fx // int(c), alpha)
    out = np.zeros((size, size, 4), dtype=np.int64)
    out[..., :3] = np.where(alpha[..., None] > 0, np.array([255, 0, 0]), np.array(hidden))
    out[..., 3] = alpha
    return out


def photo(w, h):
    rng = np.random.default_rng(20261224)
    x, y = grid(w, h)
    planes = []
    for c in range(3):
        v = (128
             + 60 * np.sin(x / (37 + 11 * c) + y / 91)
             + 40 * np.sin(y / (23 + 5 * c) - x / 67 + c)
             + 20 * np.sin((x + y) / (7 + c)))
        planes.append(v + rng.normal(0, 0.8, v.shape))
    return np.clip(np.rint(np.stack(planes, axis=2)), 0, 255).astype(np.int64)


def srgb_icc():
    data = bytearray(ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes())
    data[24:36] = struct.pack(">6H", 2026, 1, 1, 0, 0, 0)  # fixed creation date
    data[84:100] = bytes(16)  # no profile ID
    return bytes(data)


# ---- files ---------------------------------------------------------------

def valid_files():
    """Returns [(name, bytes, what it tests)]."""
    files = []

    def add(name, data, what):
        files.append((f"syn_{name}.png", data, what))

    w, h = 48, 32
    pal = palette_of(256)
    idx8 = (np.arange(w * h).reshape(h, w) * 7 // 5) % 256
    add("pal8", png(idx8, PAL, palette=pal), "palette 8-bit, no tRNS")
    add("pal8_trns", png(idx8, PAL, palette=pal, trns=bytes((i * 3) % 256 if i % 4 else 0 for i in range(256))),
        "palette 8-bit, tRNS with full and partial alpha")
    for d in (1, 2, 4):
        n = 1 << d
        add(f"pal{d}", png(indices(w + 1, h, n), PAL, d, palette=palette_of(n)), f"palette {d}-bit, odd width")
    add("pal4_trns", png(indices(w + 1, h, 16), PAL, 4, palette=palette_of(16), trns=bytes([0, 64, 128, 192])),
        "palette 4-bit, short tRNS")
    for d in (1, 2, 4, 8):
        add(f"grey{d}", png(grey_pattern(w + 3, h, d), GREY, d), f"greyscale {d}-bit")
    add("grey8_trns", png(grey_pattern(w, h, 8), GREY, trns=struct.pack(">H", 0)),
        "greyscale 8-bit with tRNS colour key")
    add("rgb8_trns", png(colour_pattern(w, h), RGB, trns=struct.pack(">3H", 0, 0, 30)),
        "RGB 8-bit with tRNS colour key")
    add("grey16", png(wide16(w, h), GREY, 16), "greyscale 16-bit (high-byte reduction)")
    add("greya8", png(np.stack([grey_pattern(w, h, 8), alpha_ramp(w, h)], 2), GREYA), "grey+alpha 8-bit")
    add("greya16", png(np.stack([wide16(w, h), alpha_ramp(w, h) * 257], 2), GREYA, 16), "grey+alpha 16-bit")
    add("rgb8", png(colour_pattern(w, h), RGB), "RGB 8-bit baseline")
    rgb16 = np.stack([wide16(w, h, p) for p in range(3)], 2)
    add("rgb16", png(rgb16, RGB, 16), "RGB 16-bit")
    add("rgba16", png(np.dstack([rgb16, alpha_ramp(w, h) * 257]), RGBA, 16), "RGBA 16-bit")
    for edge in ("sharp", "soft"):
        for label, hidden in (("black", (0, 0, 0)), ("green", (0, 255, 0))):
            add(f"rgba_{edge}_hidden_{label}", png(disc(64, edge == "soft", hidden), RGBA),
                f"fringe test: red shape, {edge} alpha edge, transparent pixels hide {label}")
    add("adam7_rgb", png(colour_pattern(37, 29), RGB, interlace=1), "Adam7 interlaced RGB")
    add("adam7_pal4", png(indices(37, 29, 16), PAL, 4, interlace=1, palette=palette_of(16)),
        "Adam7 interlaced palette 4-bit")
    add("adam7_pal8", png(indices(37, 29, 200), PAL, interlace=1, palette=palette_of(200)),
        "Adam7 interlaced palette 8-bit")
    add("adam7_tiny", png(colour_pattern(3, 2), RGB, interlace=1), "Adam7 with empty passes (3x2)")
    for tw, th in ((1, 1), (1, 7), (7, 1), (2, 2), (3, 5), (13, 11)):
        x, y = grid(tw, th)
        px = np.stack([(x * 83 + 40) % 256, (y * 67 + 90) % 256, ((x + y) % 2) * 255], 2)
        add(f"size_{tw}x{th}", png(px, RGB), f"tiny/odd size {tw}x{th}")
    x, y = grid(256, 256)
    add("gradient_256", png(np.stack([x, y, (x + y) // 2], 2), RGB), "smooth gradient")
    x, y = grid(255, 255)
    add("checker_255", png(((x + y) % 2) * 255, GREY), "1-pixel checkerboard (aliasing)")
    add("photo_640x480", png(photo(640, 480), RGB), "photo-like sinusoids + noise (fixed seed)")

    small = colour_pattern(40, 30)
    chrm = struct.pack(">8I", 31270, 32900, 64000, 33000, 30000, 60000, 15000, 6000)
    add("meta_gama_chrm", png(small, RGB, extra=[(b"gAMA", struct.pack(">I", 45455)), (b"cHRM", chrm)]),
        "gAMA + cHRM chunks (to be copied to output)")
    add("meta_iccp", png(small, RGB, extra=[(b"iCCP", b"sRGB\0\0" + zlib.compress(srgb_icc(), 9))]),
        "iCCP chunk, sRGB ICC profile (to be copied to output)")
    add("meta_text", png(small, RGB, extra=[(b"tEXt", b"Comment\0synthetic test image")]),
        "tEXt chunk (dropped by the tool)")

    frames = [Image.new("RGB", (16, 16), c) for c in ((255, 0, 0), (0, 0, 255))]
    buf = io.BytesIO()
    frames[0].save(buf, "PNG", save_all=True, append_images=frames[1:], duration=100, loop=0)
    add("apng", buf.getvalue(), "animated PNG; the tool must REFUSE it")
    return files


def reviewer_files():
    """Edge cases for decoder branches: tRNS keys and data after IEND."""
    files = []
    w, h = 24, 8
    x, y = grid(w, h)

    # 16-bit: the key and its neighbour differ only in the low byte.
    levels = np.array([0x1234, 0x1256, 0x0000, 0x8000, 0xFFFF, 0x3412])
    grey = levels[(x // 2 + y // 2) % len(levels)]
    files.append(("syn_grey16_trns.png", png(grey, GREY, 16, trns=struct.pack(">H", 0x1234)),
                  "16-bit grey tRNS key 0x1234; 0x1256 shares its high byte and must stay opaque"))
    colours = np.array([[0x1234, 0x5678, 0x9ABC], [0x1256, 0x5699, 0x9ADE], [0, 0, 0],
                        [0xFFFF, 0x8000, 0x0100], [0x1234, 0x5678, 0x9ADE]])
    rgb = colours[(x // 2 + y // 2) % len(colours)]
    files.append(("syn_rgb16_trns.png", png(rgb, RGB, 16, trns=struct.pack(">3H", *colours[0])),
                  "16-bit RGB tRNS key 1234/5678/9ABC; other pixels share its high bytes and must stay opaque"))
    for depth, key in ((2, 1), (4, 5)):
        samples = (x // 2 + y // 2) % (1 << depth)
        files.append((f"syn_grey{depth}_trns.png", png(samples, GREY, depth, trns=struct.pack(">H", key)),
                      f"{depth}-bit grey tRNS key {key} (in unscaled sample units)"))
    junk = bytes((i * 89 + 13) % 256 for i in range(100))
    files.append(("syn_trailing_after_iend.png", png(colour_pattern(24, 16), RGB) + junk,
                  "100 junk bytes after IEND; must be accepted"))
    return files


def many_idat():
    """Noise RGB 4096x3072 with its IDAT split into 8 KiB chunks, as libpng does."""
    w, h = 4096, 3072
    pixels = np.random.default_rng(8192).integers(0, 256, (h, w * 3), dtype=np.uint8)
    raw = np.zeros((h, w * 3 + 1), dtype=np.uint8)  # filter type 0 on every row
    raw[:, 1:] = pixels
    stream = zlib.compress(raw.tobytes(), 1)
    out = [SIG, chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, RGB, 0, 0, 0))]
    out += [chunk(b"IDAT", stream[i:i + 8192]) for i in range(0, len(stream), 8192)]
    out.append(chunk(b"IEND", b""))
    return b"".join(out)


def chunk_offsets(data):
    """Yields (offset, kind, length) for each chunk."""
    pos = 8
    while pos + 12 <= len(data):
        n = struct.unpack(">I", data[pos:pos + 4])[0]
        yield pos, data[pos + 4:pos + 8], n
        if data[pos + 4:pos + 8] == b"IEND":
            return
        pos += 12 + n


def invalid_files():
    good = png(colour_pattern(48, 32), RGB)
    idat_pos, idat_len = next((p, n) for p, k, n in chunk_offsets(good) if k == b"IDAT")
    badcrc = bytearray(good)
    badcrc[idat_pos + 8 + idat_len] ^= 0x01
    badsig = bytearray(good)
    badsig[0] ^= 0x01
    jpeg = io.BytesIO()
    Image.fromarray(colour_pattern(48, 32).astype(np.uint8)).save(jpeg, "JPEG")
    garbage = (good[:idat_pos] + chunk(b"IDAT", bytes((i * 151 + 7) % 256 for i in range(idat_len)))
               + chunk(b"IEND", b""))
    return [
        ("empty.png", b"", "zero bytes"),
        ("truncated.png", good[:len(good) // 2], "valid PNG cut in half"),
        ("badcrc.png", bytes(badcrc), "one CRC byte of IDAT flipped"),
        ("badsig.png", bytes(badsig), "first signature byte changed"),
        ("jpeg_named.png", jpeg.getvalue(), "JPEG with a .png name"),
        ("text.png", b"This is plain text, not a PNG.\n", "plain text with a .png name"),
        ("notpng.txt", good, "valid PNG with a .txt name (rejected by name)"),
        ("idat_garbage.png", garbage, "valid chunks and CRCs, corrupt zlib data"),
    ]


def pillow_loads(path):
    try:
        with Image.open(path) as im:
            im.load()
            return True, f"{im.format} {im.mode} {im.size[0]}x{im.size[1]}"
    except Exception as e:  # any decoder failure counts
        return False, type(e).__name__


def crcs_ok(data):
    return all(data[p + 8 + n:p + 12 + n] == struct.pack(">I", zlib.crc32(data[p + 4:p + 8 + n]))
               for p, _, n in chunk_offsets(data))


def main():
    ok = True
    for d in (SYN, BAD):
        d.mkdir(parents=True, exist_ok=True)
    print(f"{'file':40} {'bytes':>8}  result")
    for name, data, _ in valid_files() + reviewer_files():
        path = SYN / name
        path.write_bytes(data)
        loaded, info = pillow_loads(path)
        good = loaded and crcs_ok(data)
        ok &= good
        print(f"synthetic/{name:30} {len(data):8}  {'ok' if good else 'FAIL'}: {info}")
    if "--big" in sys.argv[1:]:
        (SYN / "big").mkdir(exist_ok=True)
        data = many_idat()
        path = SYN / "big" / "syn_many_idat_8k.png"
        path.write_bytes(data)
        loaded, info = pillow_loads(path)
        count = sum(k == b"IDAT" for _, k, _ in chunk_offsets(data))
        good = loaded and crcs_ok(data) and count > 4096
        ok &= good
        print(f"synthetic/big/{path.name} {len(data):9}  {'ok' if good else 'FAIL'}: {info}, {count} IDAT chunks")
    # badcrc: Pillow does not check IDAT CRCs, so it loads; notpng.txt is a valid PNG.
    expect_load = {"badcrc.png", "notpng.txt"}
    for name, data, _ in invalid_files():
        path = BAD / name
        path.write_bytes(data)
        loaded, info = pillow_loads(path)
        good = loaded == (name in expect_load) or (name == "jpeg_named.png" and info.startswith("JPEG"))
        if name == "badcrc.png":
            good = good and not crcs_ok(data)
        ok &= good
        print(f"invalid/{name:32} {len(data):8}  {'as expected' if good else 'UNEXPECTED'}: "
              f"Pillow {'loads' if loaded else 'rejects'} ({info})")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
