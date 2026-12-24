#!/usr/bin/env python3
"""Reference models of Lanczos3 RGBA resizing (numpy), used by explain_mismatch.py.

One parameterised pipeline, straight RGBA8 in -> straight RGBA8 out, with each of Pillow's
rounding steps switchable:

  premul8   source premultiplied to 8 bits with Pillow's MULDIV255 (Convert.c rgbA2rgba)
            instead of c*a/255 in float64.
  fixed     22-bit fixed-point coefficients (Resample.c normalize_coeffs_8bpc, PRECISION_BITS=22)
            instead of float64 ones.
  round_mid intermediate (output of the first pass) rounded+clipped to uint8 with clip8
            instead of only clamped to [0, 255].
  final8    last pass rounded+clipped to uint8 (clip8), then Pillow's unpremultiply
            (Convert.c rgba2rgbA: alpha 0/255 kept as is, else CLIP8(255*c // a)); otherwise the
            float result goes through OUR unpremultiply (src/resample.blood unpremultiply_row:
            alpha clamped, alpha < 0.5 -> 0,0,0,0, else colour clamp(trunc(c*255/a + 0.5)),
            alpha trunc(a + 0.5)).
  pillow_order  Pillow's pass order (vertical first when height shrinks more than twice as
            much as width, Resample.c ImagingResampleInner) instead of always horizontal first.

EXACT      = all switches off (the maths of src/resample.blood, but float64 throughout).
OURS_F32   = EXACT computed the way src/resample.blood does it: f32 samples and weights, f32 fused
             multiply-add per tap (see _pass), f32 unpremultiply. Used to show that the binary's
             output differs from EXACT only by f32 arithmetic.
PILLOW_EMU = all switches on; meant to be byte-identical to Pillow 13.0.0
             Image.convert("RGBA").resize(size, LANCZOS) (which goes RGBA -> RGBa -> resize -> RGBA).

Fixed-point sums are done in float64: every term is uint8 * int32-coefficient, an integer below
2^31, so the sums are exact and floor((s + 2^21) / 2^22) equals Pillow's (ss >> 22).
Coefficient tables use math.sin (libm), as Pillow does, not numpy's sin.

usage (self-check on one file):  exact_model.py PNG FACTOR
"""
import math
import sys

import numpy as np

SUPPORT = 3.0
PRECISION_BITS = 22
ONE = float(1 << PRECISION_BITS)
HALF = float(1 << (PRECISION_BITS - 1))
BAND = 256  # output rows per band (bounds memory on big outputs)

EXACT = dict(premul8=False, fixed=False, round_mid=False, final8=False, pillow_order=False)
PILLOW_EMU = dict(premul8=True, fixed=True, round_mid=True, final8=True, pillow_order=True)
OURS_F32 = dict(EXACT, f32=True)


def _lanczos(x):
    if -3.0 <= x < 3.0:
        a = 1.0 if x == 0.0 else math.sin(x * math.pi) / (x * math.pi)
        y = x / 3
        b = 1.0 if y == 0.0 else math.sin(y * math.pi) / (y * math.pi)
        return a * b
    return 0.0


def taps(in_size, out_size, fixed):
    """Resample.c precompute_coeffs (+ normalize_coeffs_8bpc when fixed).
    Returns (first[out], weights[out, ksize]) with zero-padded weights; fixed weights are the
    integer coefficients (not divided by 2^22)."""
    scale = float(in_size) / out_size
    filterscale = max(scale, 1.0)
    support = SUPPORT * filterscale
    ksize = int(math.ceil(support)) * 2 + 1
    inv = 1.0 / filterscale
    first = np.zeros(out_size, np.int64)
    kk = np.zeros((out_size, ksize), np.float64)
    for xx in range(out_size):
        center = 0.0 + (xx + 0.5) * scale
        xmin = max(0, int(center - support + 0.5))
        xmax = min(in_size, int(center + support + 0.5)) - xmin
        w = [_lanczos((x + xmin - center + 0.5) * inv) for x in range(xmax)]
        ww = sum(w)  # same left-to-right order as the C loop
        if ww != 0.0:
            w = [v / ww for v in w]
        kk[xx, :xmax] = w
        first[xx] = xmin
    if fixed:
        kk = np.trunc(np.where(kk < 0, -0.5 + kk * ONE, 0.5 + kk * ONE))
    return first, kk


def _clip8(s):
    """Pillow's clip8 on a fixed-point sum WITHOUT the 2^21 bias already added."""
    return np.clip(np.floor((s + HALF) / ONE), 0, 255)


def _finish(s, fixed, round8):
    """Value after a pass: s is the weighted sum (integer-scaled when fixed)."""
    if round8:
        return _clip8(s) if fixed else np.clip(np.floor(s + 0.5), 0, 255)
    return np.clip(s / ONE if fixed else s, 0, 255)


def _pass(img, first, kk, axis, rows=None, f32=False):
    """Weighted sum along axis (0 = vertical, 1 = horizontal) of img (H, W, 4).
    For axis 0, `rows` limits the output rows computed (slice). With f32, weights are rounded
    to f32 and each tap is an f32 fused multiply-add (emulated: the f32*f32 product is exact in
    f64, the f64 sum is rounded to f32), in tap order, as src/resample.blood does."""
    if rows is not None:
        first, kk = first[rows], kk[rows]
    if f32:
        kk = kk.astype(np.float32).astype(np.float64)
    n = img.shape[axis]
    acc = None
    for j in range(kk.shape[1]):
        idx = np.minimum(first + j, n - 1)  # padded taps have weight 0
        if axis == 1:
            t = img[:, idx, :] * kk[None, :, j, None]
        else:
            t = img[idx, :, :] * kk[:, j, None, None]
        if f32:
            acc = (t if acc is None else t + acc).astype(np.float32)
        else:
            acc = t if acc is None else acc + t
    return acc


def premultiply(src, premul8, f32=False):
    if f32:  # resample.blood premultiply_row: c * (a * (1/255)) in f32
        s = src.astype(np.float32)
        s[..., :3] = s[..., :3] * (s[..., 3:] * (np.float32(1.0) / np.float32(255.0)))
        return s
    s = src.astype(np.float64)
    if premul8:
        c = src[..., :3].astype(np.int64)
        a = src[..., 3:].astype(np.int64)
        tmp = c * a + 128
        s[..., :3] = ((tmp >> 8) + tmp) >> 8  # MULDIV255
    else:
        s[..., :3] = s[..., :3] * s[..., 3:] / 255.0
    return s


def unpremultiply(p, final8):
    """p: last-pass value (already clip8-ed if final8, else float clamped only for alpha)."""
    out = np.zeros(p.shape, np.uint8)
    if final8:
        q = p.astype(np.int64)
        a = q[..., 3:]
        keep = (a == 255) | (a == 0)
        div = (255 * q[..., :3]) // np.maximum(a, 1)
        out[..., :3] = np.where(keep, q[..., :3], np.clip(div, 0, 255))
        out[..., 3] = q[..., 3]
        return out
    if p.dtype == np.float32:  # resample.blood unpremultiply_row, f32 throughout
        f = np.float32
        a = np.clip(p[..., 3:], f(0), f(255))
        vis = a >= f(0.5)
        c = np.clip(p[..., :3] * (f(255) / np.where(vis, a, f(1))), f(0), f(255))
        out[..., :3] = np.where(vis, np.trunc(c + f(0.5)), 0)
        out[..., 3:] = np.where(vis, np.trunc(a + f(0.5)), 0)
        return out
    a = np.clip(p[..., 3:], 0.0, 255.0)
    vis = a >= 0.5
    c = np.clip(p[..., :3] * (255.0 / np.where(vis, a, 1.0)), 0.0, 255.0)
    out[..., :3] = np.where(vis, np.trunc(c + 0.5), 0)
    out[..., 3:] = np.where(vis, np.trunc(a + 0.5), 0)
    return out


def resize_bands(src, out_w, out_h, cfg, raw=False):
    """Yields (y0, y1, straight RGBA8 band) for rows y0..y1 of the out_w x out_h result.
    src: (H, W, 4) uint8 straight RGBA. With raw=True yields (y0, y1, band, pre) where pre is
    the float64 premultiplied last-pass value before any final rounding/unpremultiply."""
    h, w = src.shape[:2]
    if (w, h) == (out_w, out_h):  # Image.resize returns a copy; our tool copies too
        for y in range(0, h, BAND):
            band = src[y:y + BAND].copy()
            yield (y, min(h, y + BAND), band, premultiply(band, False)) if raw else (y, min(h, y + BAND), band)
        return
    fixed = cfg["fixed"]
    need_h, need_v = w != out_w, h != out_h
    hfirst = True
    if cfg["pillow_order"]:
        hfirst = not ((h - out_h) > 0 and (h - out_h) > (w - out_w) * 2)
    f32 = cfg.get("f32", False)
    p = premultiply(src, cfg["premul8"], f32)
    passes = [a for a, need in ((1, need_h), (0, need_v)) if need]
    if not hfirst:
        passes.reverse()
    tap = {1: taps(w, out_w, fixed) if need_h else None, 0: taps(h, out_h, fixed) if need_v else None}
    last = passes[-1]
    if len(passes) == 2:
        a0 = passes[0]
        f0, k0 = tap[a0]
        if a0 == 1:
            # only source rows the vertical pass reads (ybox_first..ybox_last); banded
            fv, _ = tap[0]
            r0, r1 = int(fv[0]), int(fv[-1] + tap[0][1].shape[1])
            r1 = min(r1, h)
            mid = np.empty((r1 - r0, out_w, 4), np.float32 if f32 else np.float64)
            for y in range(r0, r1, BAND):
                ye = min(r1, y + BAND)
                mid[y - r0:ye - r0] = _finish(_pass(p[y:ye], f0, k0, 1, f32=f32), fixed, cfg["round_mid"])
            p, shift = mid, r0
        else:
            p = _finish(_pass(p, f0, k0, 0, f32=f32), fixed, cfg["round_mid"])
            shift = 0
    else:
        shift = 0
    del src
    fl, kl = tap[last]
    if last == 0:
        fl = fl - shift
    for y in range(0, out_h, BAND):
        ye = min(out_h, y + BAND)
        if last == 0:
            s = _pass(p, fl, kl, 0, slice(y, ye), f32)
        else:
            s = _pass(p[y:ye], fl, kl, 1, f32=f32)
        if fixed:
            s = s / ONE
        if cfg["final8"]:
            band = unpremultiply(np.clip(np.floor(s + 0.5), 0, 255), True)
        else:
            band = unpremultiply(s, False)
        yield (y, ye, band, s) if raw else (y, ye, band)


def resize(src, out_w, out_h, cfg):
    out = np.empty((out_h, out_w, 4), np.uint8)
    for y0, y1, band in resize_bands(src, out_w, out_h, cfg):
        out[y0:y1] = band
    return out


def main():
    from PIL import Image
    from harness_common import load_reference, out_size
    Image.MAX_IMAGE_PIXELS = None
    path, factor = sys.argv[1], sys.argv[2]
    ref = load_reference(path)
    size = out_size(*ref.size, factor)
    emu = resize(np.asarray(ref), *size, PILLOW_EMU)
    real = np.asarray(ref.resize(size, Image.Resampling.LANCZOS))
    n = int((emu != real).sum())
    print(f"{path} {factor} -> {size}: PILLOW_EMU vs Pillow: {n} differing bytes of {real.size}")
    sys.exit(1 if n else 0)


if __name__ == "__main__":
    main()
