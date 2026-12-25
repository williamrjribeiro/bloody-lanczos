#!/usr/bin/env python3
"""Cross-implementation benchmark: PNG in -> Lanczos3 resize -> PNG out.

Compares the Blood resizer (Fast default and Balanced modes, 1 and 8 threads)
with Rust (fast_image_resize, image, pic-scale), Zig (zignal), C (libvips via
vips_resize) and Pillow (reference).  Only Python 3 + Pillow + numpy are needed;
the other implementations are located through environment variables or PATH and
their small wrappers are built on demand under a git-ignored build directory.

usage:
  CARGO_HOME=/path/to/cargo ZIGNAL_SRC=/path/to/zignal-src VIPS=/path/to/vips \
    python3 bench/compare/run_compare.py [options]

Environment variables used (all optional; missing tools are skipped with a
message and the benchmark continues):
  BLOOD_LANCZOS   path to the blood_lanczos binary (default: <repo>/bin/blood_lanczos)
  BLOOD           path to the `blood` CLI for recording its version (optional)
  CARGO, RUSTC    cargo/rustc binaries (default: PATH).  The pinned crates require
                  Rust >= 1.89; a newer toolchain can be supplied this way.
  CARGO_HOME      cargo home with fetched crates (passed through to cargo)
  CARGO_OFFLINE   "0" to allow network; by default offline is used when CARGO_HOME is set
  ZIG             zig binary (default: PATH)
  ZIGNAL_SRC      zignal source root containing src/root.zig
  VIPS            libvips install prefix (contains lib/libvips.so*) or lib directory
  CC              C compiler (default: cc, gcc, clang on PATH)
  LD_LIBRARY_PATH preserved (extended with $VIPS/lib when that directory exists)

Outputs (default results/compare/):
  runs.csv       every process run (warm-ups flagged, then measured rounds)
  summary.md     markdown tables: timings 1T/8T, relative speed, sizes,
                 closeness to Pillow, A/A noise, versions/settings/method/notes
  build_info.json build commands, versions and wrapper settings (no absolute paths)
"""

import argparse
import csv
import hashlib
import json
import math
import os
import platform
import random
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
BENCH = Path(__file__).resolve().parent
WRAPPERS = BENCH / "wrappers"
FACTORS = ["2", "3", "4", "5", "-2", "-3", "-4", "-5"]

# Labels in display/run order.  blood_fast_aa is an intentional A/A duplicate of
# blood_fast: same binary, same options, second label, to measure run-to-run noise.
LABELS = [
    "blood_fast",
    "blood_balanced",
    "blood_fast_aa",
    "rust_fast_image_resize",
    "rust_image",
    "rust_pic_scale",
    "zig_zignal",
    "c_vips",
    "python_pillow",
]
SHORT = {
    "blood_fast": "blood_fast",
    "blood_balanced": "blood_bal",
    "blood_fast_aa": "blood_aa",
    "rust_fast_image_resize": "fir",
    "rust_image": "image",
    "rust_pic_scale": "pic-scale",
    "zig_zignal": "zignal",
    "c_vips": "vips",
    "python_pillow": "pillow",
}

# Synthetic images and default factors.  All content is generated here with a
# fixed seed; no testdata/real images are used.
IMAGE_SPECS = [
    {"name": "syn_photo_640x480", "factors": ["2", "4", "-2"]},
    {"name": "syn_photo_1600x1200", "factors": ["2", "-2"]},
    {"name": "syn_ui_800x600", "factors": ["2", "4", "-2"]},
    {"name": "syn_rgba_soft_640x480", "factors": ["2", "-2"]},
]


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------

def out_size(w, h, factor):
    k = int(factor)
    if k > 0:
        return w * k, h * k
    k = -k
    return max(1, (2 * w + k) // (2 * k)), max(1, (2 * h + k) // (2 * k))


def blood_output_path(src, factor):
    src = Path(src)
    k = int(factor)
    tag = f"_x{k}" if k > 0 else f"_div{-k}"
    return src.with_name(f"{src.stem}{tag}.png")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def find_exe(env_name, candidates):
    val = os.environ.get(env_name)
    if val:
        p = Path(val)
        if p.is_file() and os.access(p, os.X_OK):
            return str(p)
        w = shutil.which(val)
        if w and os.access(w, os.X_OK):
            return w
    for c in candidates:
        w = shutil.which(c)
        if w and os.access(w, os.X_OK):
            return w
    return None


def run_cmd_capture(cmd, env=None, timeout=60):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=timeout)
    except Exception as e:
        return None, str(e)
    text = (r.stdout + r.stderr).strip()
    return r.returncode, text


def first_line(text):
    if not text:
        return ""
    for line in text.splitlines():
        line = line.strip()
        if line:
            return line
    return ""


def rel_repo_path(p):
    try:
        return str(Path(p).resolve().relative_to(ROOT.resolve()))
    except Exception:
        return str(p)


def sanitize_path_for_info(p):
    """Avoid writing absolute build/tool paths into committed metadata."""
    if p is None:
        return None
    name = Path(p).name
    return name


def md_table(header, rows):
    def cell(x):
        return str(x).replace("|", "\\|").replace("\n", " ")

    line = lambda cells: "| " + " | ".join(cell(c) for c in cells) + " |"
    return "\n".join(
        [line(header), line(["---"] * len(header))] + [line(r) for r in rows]
    ) + "\n"


def format_vs_fastest(value, fastest):
    """Multiplier versus the fastest time. Keep 1.0x only for the reference itself."""
    if value is None or not fastest:
        return "n/a"
    ratio = value / fastest
    if value == fastest:
        return "1.0x"
    if ratio < 1.0:
        text = f"{ratio:.2f}x"
        if text in ("1.00x", "1.0x"):
            text = f"{ratio:.3f}x"
        return text
    text = f"{ratio:.1f}x"
    if text == "1.0x":
        text = f"{ratio:.2f}x"
    if text in ("1.00x", "1.0x"):
        text = f"{ratio:.3f}x"
    return text


def geometric_mean(values):
    vals = [v for v in values if v is not None and v > 0]
    if not vals:
        return None
    return math.exp(sum(math.log(v) for v in vals) / len(vals))


# A minimal persistent launcher, started once with `python3 -I -S`, forks/execs
# every measured process.  Doing the fork from a small interpreter keeps the
# child's ru_maxrss floor near ~6 MiB instead of inheriting the benchmark
# script's numpy/Pillow footprint, and isolates timing from the main process.
WORKER_SCRIPT = r"""
import json, os, sys, time
for line in sys.stdin:
    req = json.loads(line)
    cmd = req["cmd"]
    env = req["env"]
    cwd = req["cwd"]
    errpath = req["err"]
    devnull = os.open(os.devnull, os.O_WRONLY)
    errfd = os.open(errpath, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    t0 = time.perf_counter_ns()
    pid = os.fork()
    if pid == 0:
        try:
            os.chdir(cwd)
            os.dup2(devnull, 1)
            os.dup2(errfd, 2)
            os.execvpe(cmd[0], cmd, env)
        except BaseException:
            os._exit(127)
    _, status, ru = os.wait4(pid, 0)
    t1 = time.perf_counter_ns()
    os.close(devnull)
    os.close(errfd)
    code = os.waitstatus_to_exitcode(status)
    sys.stdout.write(json.dumps({
        "wall_ms": (t1 - t0) / 1e6,
        "rss_kib": int(ru.ru_maxrss),
        "code": code,
    }) + "\n")
    sys.stdout.flush()
"""


class Measurer:
    def __init__(self):
        self.proc = subprocess.Popen(
            [sys.executable, "-I", "-S", "-c", WORKER_SCRIPT],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            bufsize=1,
        )
        self.errpath = None

    def measure(self, cmd, env, cwd, errpath):
        self.errpath = Path(errpath)
        req = json.dumps({"cmd": cmd, "env": env, "cwd": cwd, "err": str(errpath)})
        try:
            self.proc.stdin.write(req + "\n")
            self.proc.stdin.flush()
            line = self.proc.stdout.readline()
        except Exception as e:
            raise RuntimeError(f"measurement worker failed: {e}")
        if not line:
            raise RuntimeError("measurement worker exited unexpectedly")
        d = json.loads(line)
        err = ""
        if self.errpath.is_file():
            try:
                err = self.errpath.read_text(errors="replace")[-2000:].strip()
            except OSError:
                err = ""
        return {
            "wall_ms": d["wall_ms"],
            "peak_rss_kib": d["rss_kib"],
            "code": d["code"],
            "error": err,
        }

    def close(self):
        try:
            if self.proc and self.proc.poll() is None:
                self.proc.stdin.close()
                self.proc.wait(timeout=5)
        except Exception:
            try:
                self.proc.kill()
            except Exception:
                pass


# ---------------------------------------------------------------------------
# synthetic images
# ---------------------------------------------------------------------------

def make_photo(w, h, seed=20261224):
    """Photo-like RGB: slow sinusoids plus small fixed-seed noise."""
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:h, 0:w]
    planes = []
    for c in range(3):
        v = (
            128
            + 60 * np.sin(x / (37 + 11 * c) + y / 91)
            + 40 * np.sin(y / (23 + 5 * c) - x / 67 + c)
            + 20 * np.sin((x + y) / (7 + c))
        )
        planes.append(v + rng.normal(0, 0.8, v.shape))
    return np.clip(np.rint(np.stack(planes, axis=2)), 0, 255).astype(np.uint8)


def make_ui(w, h):
    """UI/diagram-like RGB: flat panels, sharp edges, thin lines, text-like bars."""
    arr = np.full((h, w, 3), (242, 244, 248), dtype=np.uint8)
    # top bar
    arr[0:48, :, :] = (32, 48, 80)
    arr[16:32, 24:150, :] = (235, 240, 250)
    arr[16:32, w - 210:w - 30, :] = (90, 140, 230)
    # left sidebar
    arr[48:h, 0:200, :] = (228, 232, 240)
    arr[48:49, :200, :] = (180, 188, 202)
    arr[120:160, 16:184, :] = (70, 120, 220)
    for i in range(5):
        y0 = 210 + i * 44
        arr[y0:y0 + 12, 24:170, :] = (150, 158, 174)
    # main white panels with borders
    for (x0, y0, x1, y1) in ((240, 80, 760, 300), (240, 340, 760, 550)):
        arr[y0:y1, x0:x1, :] = (255, 255, 255)
        arr[y0:y0 + 3, x0:x1, :] = (160, 170, 190)
        arr[y1 - 3:y1, x0:x1, :] = (160, 170, 190)
        arr[y0:y1, x0:x0 + 3, :] = (160, 170, 190)
        arr[y0:y1, x1 - 3:x1, :] = (160, 170, 190)
    # colored swatches
    swatches = [(220, 60, 50), (40, 170, 90), (245, 190, 40), (60, 110, 220), (150, 70, 190)]
    for i, c in enumerate(swatches):
        x0 = 270 + i * 92
        arr[112:188, x0:x0 + 64, :] = c
    # chart-like bars and grid lines in second panel
    for i in range(16):
        x0 = 270 + i * 28
        bh = 20 + ((i * 37) % 110)
        arr[520 - bh:520, x0:x0 + 14, :] = (70, 130, 210)
    for i in range(5):
        yy = 360 + i * 35
        arr[yy:yy + 2, 250:750, :] = (220, 224, 232)
    # sharp diagonal line and checker icon
    for i in range(180):
        yy = 80 + int(i * 220 / 180)
        xx = 250 + i
        if 0 <= yy < h and 0 <= xx < w:
            arr[yy:yy + 2, xx:xx + 2, :] = (200, 40, 40)
    yy, xx = np.mgrid[0:64, 0:64]
    chk = (((xx // 8) + (yy // 8)) % 2 * 255).astype(np.uint8)
    arr[360:424, 660:724, :] = chk[..., None]
    return arr


def make_rgba_soft(w, h):
    """RGBA with coloured content and soft alpha; hidden RGB is bright green."""
    y, x = np.mgrid[0:h, 0:w]
    u = x / max(1, w - 1)
    v = y / max(1, h - 1)
    r = np.clip(60 + 160 * u + 30 * np.sin(v * 9.0), 0, 255)
    g = np.clip(90 + 120 * v + 25 * np.sin(u * 11.0), 0, 255)
    b = np.clip(190 - 100 * u + 50 * np.cos((u + v) * 8.0), 0, 255)
    # soft rounded shape: 1 inside, smoothly falling to 0 at the border
    dx = (u - 0.5) / 0.38
    dy = (v - 0.5) / 0.42
    d = np.sqrt(dx * dx + dy * dy)
    alpha = np.clip((1.0 - d) / 0.45, 0.0, 1.0)
    # an extra soft linear feather in the lower band
    alpha = np.maximum(alpha, np.clip((v - 0.72) / 0.18, 0.0, 1.0) * 0.55)
    out = np.zeros((h, w, 4), dtype=np.uint8)
    inside = alpha > 0.0
    out[..., 0] = np.where(inside, r, 0)
    out[..., 1] = np.where(inside, g, 255)  # hidden bright green where transparent
    out[..., 2] = np.where(inside, b, 0)
    out[..., 3] = np.rint(alpha * 255.0).astype(np.uint8)
    return out


def generate_images(img_dir):
    img_dir.mkdir(parents=True, exist_ok=True)
    specs = {
        "syn_photo_640x480": (make_photo(640, 480), "RGB"),
        "syn_photo_1600x1200": (make_photo(1600, 1200), "RGB"),
        "syn_ui_800x600": (make_ui(800, 600), "RGB"),
        "syn_rgba_soft_640x480": (make_rgba_soft(640, 480), "RGBA"),
    }
    paths = {}
    for name, (arr, mode) in specs.items():
        p = img_dir / f"{name}.png"
        Image.fromarray(arr, mode).save(p, "PNG", compress_level=6)
        paths[name] = p
    return paths


# ---------------------------------------------------------------------------
# building wrappers
# ---------------------------------------------------------------------------

def build_rust(build_dir, skipped, info):
    cargo = find_exe("CARGO", ["cargo"])
    if not cargo:
        skipped.append(("Rust wrappers (fast_image_resize, image, pic-scale)", "cargo not found in CARGO/PATH"))
        return None
    rustc = os.environ.get("RUSTC")
    if rustc and Path(rustc).is_file() and os.access(rustc, os.X_OK):
        rustc_path = rustc
    else:
        sibling = Path(cargo).resolve().parent / "rustc"
        if sibling.is_file() and os.access(sibling, os.X_OK):
            rustc_path = str(sibling)
        else:
            rustc_path = find_exe("RUSTC", ["rustc"])
    env = os.environ.copy()
    if rustc_path:
        env["RUSTC"] = rustc_path
    target_dir = build_dir / "rust-target"
    env["CARGO_TARGET_DIR"] = str(target_dir)
    offline = os.environ.get("CARGO_OFFLINE") == "1" or (
        os.environ.get("CARGO_HOME") and os.environ.get("CARGO_OFFLINE", "1") != "0"
    ) or os.environ.get("CARGO_NET_OFFLINE") in ("1", "true")
    cmd = [cargo, "build", "--release", "--locked", "--bins"]
    if offline:
        cmd.append("--offline")
    print("building Rust wrappers:", " ".join(cmd), file=sys.stderr)
    r = subprocess.run(cmd, cwd=str(WRAPPERS / "rust"), env=env, capture_output=True, text=True)
    cargo_ver = first_line(run_cmd_capture([cargo, "--version"], env=env)[1])
    rustc_ver = first_line(run_cmd_capture([rustc_path, "--version"], env=env)[1]) if rustc_path else ""
    info["rust"] = {
        "cargo": cargo_ver,
        "rustc": rustc_ver,
        "crates": {
            "fast_image_resize": "6.2.0 (features: rayon)",
            "image": "0.25.10 (default-features=false, features: png)",
            "pic-scale": "0.7.18 (default features incl. threading/novtb)",
            "png": "0.18.1 (via image)",
        },
        "build_flags": "cargo build --release --locked --bins (opt-level=3, lto=false, codegen-units=16)",
        "offline": bool(offline),
    }
    if r.returncode != 0:
        tail = (r.stderr or r.stdout).strip().splitlines()[-8:]
        msg = "cargo build failed (pinned crates require Rust >= 1.89); " + " / ".join(tail)
        print("skip Rust wrappers: " + msg, file=sys.stderr)
        skipped.append(("Rust wrappers (fast_image_resize, image, pic-scale)", msg))
        # still record anything found
        if rustc_ver:
            info["rust"]["rustc"] = rustc_ver
        return None
    bins = {
        "rust_fast_image_resize": target_dir / "release" / "fir_resize",
        "rust_image": target_dir / "release" / "image_resize",
        "rust_pic_scale": target_dir / "release" / "picscale_resize",
    }
    if not all(p.is_file() and os.access(p, os.X_OK) for p in bins.values()):
        msg = "cargo build succeeded but wrapper binaries are missing"
        skipped.append(("Rust wrappers (fast_image_resize, image, pic-scale)", msg))
        return None
    return bins


def build_zig(build_dir, skipped, info):
    zig = find_exe("ZIG", ["zig"])
    if not zig:
        skipped.append(("Zig zignal", "zig not found in ZIG/PATH"))
        return None
    zignal_src = os.environ.get("ZIGNAL_SRC")
    if not zignal_src:
        skipped.append(("Zig zignal", "ZIGNAL_SRC not set"))
        return None
    zignal_src = Path(zignal_src).resolve()
    if not (zignal_src / "src" / "root.zig").is_file():
        skipped.append(("Zig zignal", f"ZIGNAL_SRC does not contain src/root.zig: {zignal_src}"))
        return None
    zig_ver = first_line(run_cmd_capture([zig, "version"])[1])
    info["zig"] = {
        "zig": zig_ver,
        "zignal": "0.9.1",
        "build_flags": "zig build-exe -O ReleaseFast --dep zignal -Mroot=src/main.zig -Mzignal=<zignal>/src/root.zig",
        "compat_patch": "temporary copy patched by wrappers/zig/patch_zignal.py for Zig 0.17.1 std API changes",
    }
    zbuild = build_dir / "zig"
    zbuild.mkdir(parents=True, exist_ok=True)
    patched = zbuild / "zignal-patched"
    patch_script = WRAPPERS / "zig" / "patch_zignal.py"
    r = subprocess.run(
        [sys.executable, str(patch_script), str(zignal_src), str(patched)],
        capture_output=True,
        text=True,
    )
    if r.returncode != 0:
        msg = "patch_zignal.py failed: " + (r.stderr or r.stdout).strip()[-500:]
        print("skip Zig zignal: " + msg, file=sys.stderr)
        skipped.append(("Zig zignal", msg))
        return None
    out_bin = zbuild / "zignal_resize"
    cmd = [
        zig,
        "build-exe",
        "-O", "ReleaseFast",
        "-femit-bin=" + str(out_bin),
        "--cache-dir", str(build_dir / "zig-cache"),
        "--global-cache-dir", str(build_dir / "zig-global-cache"),
        "--dep", "zignal",
        "-Mroot=" + str(WRAPPERS / "zig" / "src" / "main.zig"),
        "-O", "ReleaseFast",
        "-Mzignal=" + str(patched / "src" / "root.zig"),
    ]
    print("building Zig wrapper: zig build-exe -O ReleaseFast ...", file=sys.stderr)
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0 or not out_bin.is_file():
        tail = (r.stderr or r.stdout).strip().splitlines()[-8:]
        msg = "zig build-exe failed: " + " / ".join(tail)
        print("skip Zig zignal: " + msg, file=sys.stderr)
        skipped.append(("Zig zignal", msg))
        return None
    return {"zig_zignal": out_bin}


def vips_flags_from_env():
    """Returns (libdir, extra_link_flags, runtime_env_additions)."""
    vips = os.environ.get("VIPS")
    libdir = None
    if vips:
        p = Path(vips)
        if (p / "lib").is_dir():
            libdir = p / "lib"
        elif any(p.glob("libvips.so*")):
            libdir = p
        else:
            return None, None, "VIPS is set but no lib/libvips.so* was found"
    else:
        # Try pkg-config when VIPS is not set (system libvips dev install).
        pkg = find_exe("PKG_CONFIG", ["pkg-config"])
        if pkg:
            rc, out = run_cmd_capture([pkg, "--libs", "vips"])
            if rc == 0 and out:
                return None, out.split(), None
        return None, None, "VIPS not set (and pkg-config vips unavailable)"
    return str(libdir), ["-L" + str(libdir), "-lvips"], None


def build_vips(build_dir, skipped, info):
    cc = find_exe("CC", ["cc", "gcc", "clang"])
    if not cc:
        skipped.append(("C libvips", "no C compiler found in CC/PATH"))
        return None
    libdir, link_flags, err = vips_flags_from_env()
    if err:
        skipped.append(("C libvips", err))
        return None
    cbuild = build_dir / "c"
    cbuild.mkdir(parents=True, exist_ok=True)
    out_bin = cbuild / "vips_resize"
    src = WRAPPERS / "c" / "vips_resize.c"
    cmd = [cc, "-O2", "-o", str(out_bin), str(src)] + (link_flags or [])
    print("building C wrapper:", " ".join([cc, "-O2", "-o", "vips_resize", "vips_resize.c"] + (link_flags or [])), file=sys.stderr)
    r = subprocess.run(cmd, capture_output=True, text=True)
    cc_ver = first_line(run_cmd_capture([cc, "--version"])[1])
    link_display = "-L<VIPS>/lib -lvips" if libdir else " ".join(
        f.replace("-L" + str(libdir), "-L<VIPS>/lib") if libdir else f for f in (link_flags or [])
    )
    info["c"] = {
        "compiler": cc_ver,
        "libvips_build_flags": "cc -O2 vips_resize.c " + link_display + " (minimal ABI prototypes; vips_resize kernel LANCZOS3; vips_pngsave compression 6 filter none)",
        "link_libdir_present": bool(libdir),
    }
    if r.returncode != 0 or not out_bin.is_file():
        msg = "C wrapper compile failed: " + (r.stderr or r.stdout).strip()[-500:]
        print("skip C libvips: " + msg, file=sys.stderr)
        skipped.append(("C libvips", msg))
        return None
    return {"c_vips": out_bin, "_vips_libdir": libdir}


def vips_version_info():
    ver = None
    vips = os.environ.get("VIPS")
    if vips:
        p = Path(vips)
        prefix = p if (p / "lib").is_dir() else p.parent
        pc = prefix / "lib" / "pkgconfig" / "vips.pc"
        if pc.is_file():
            for line in pc.read_text(errors="replace").splitlines():
                if line.startswith("Version:"):
                    ver = line.split(":", 1)[1].strip()
                    break
        binp = prefix / "bin" / "vips"
        if binp.is_file():
            env = os.environ.copy()
            env["LD_LIBRARY_PATH"] = str(prefix / "lib") + (
                ":" + env["LD_LIBRARY_PATH"] if env.get("LD_LIBRARY_PATH") else ""
            )
            rc, out = run_cmd_capture([str(binp), "--version"], env=env)
            if rc == 0 and out:
                ver = first_line(out)
                if ver.startswith("vips-"):
                    ver = ver[len("vips-"):]
    if not ver:
        pkg = find_exe("PKG_CONFIG", ["pkg-config"])
        if pkg:
            rc, out = run_cmd_capture([pkg, "--modversion", "vips"])
            if rc == 0 and out:
                ver = first_line(out)
    return ver or "unknown"


def build_all(args, build_dir):
    skipped = []
    info = {}
    impls = []
    bins = {}

    # Blood native binary (no build; prebuilt, must not be changed).
    blood_bin = os.environ.get("BLOOD_LANCZOS") or str(ROOT / "bin" / "blood_lanczos")
    if Path(blood_bin).is_file() and os.access(blood_bin, os.X_OK):
        blood_cli = find_exe("BLOOD", ["blood"])
        blood_ver = first_line(run_cmd_capture([blood_cli, "--version"])[1]) if blood_cli else ""
        info["blood"] = {
            "version": blood_ver or "prebuilt binary (repo README: Blood 0.0.21, release, x86-64-v3)",
            "binary_sha256": sha256_file(blood_bin),
            "build_flags": "prebuilt bin/blood_lanczos (release, x86-64-v3 AVX2+FMA per README); no rebuild",
        }
        bins["blood"] = blood_bin
    else:
        skipped.append(("Blood", f"binary not executable: {blood_bin}"))
        info["blood"] = {"version": "not available", "binary_sha256": None}

    # Rust
    rbins = build_rust(build_dir, skipped, info)
    if rbins:
        # keep only available binaries
        for k, v in rbins.items():
            bins[k] = v

    # Zig
    zbins = build_zig(build_dir, skipped, info)
    if zbins:
        bins.update(zbins)

    # C libvips
    vbins = build_vips(build_dir, skipped, info)
    vips_libdir = None
    if vbins:
        vips_libdir = vbins.get("_vips_libdir")
        for k, v in vbins.items():
            if not k.startswith("_"):
                bins[k] = v
    info.setdefault("c", {})["libvips_version"] = vips_version_info()

    # Python/Pillow (reference)
    try:
        import PIL
        info["python"] = {
            "python": platform.python_version(),
            "pillow": PIL.__version__,
            "numpy": np.__version__,
        }
        bins["python_pillow"] = "pillow"
    except Exception as e:
        skipped.append(("Python Pillow", f"Pillow unavailable: {e}"))

    for label in LABELS:
        if label.startswith("blood_"):
            if "blood" in bins:
                impls.append({"label": label, "kind": "blood", "bin": bins["blood"]})
        elif label == "python_pillow":
            if label in bins:
                impls.append({"label": label, "kind": "pillow"})
        elif label in bins:
            kind = "vips" if label == "c_vips" else ("zig" if label == "zig_zignal" else "rust")
            impls.append({"label": label, "kind": kind, "bin": str(bins[label])})
    extra = {"vips_libdir": vips_libdir}
    return impls, skipped, info, extra


# ---------------------------------------------------------------------------
# running
# ---------------------------------------------------------------------------

class ImplRun:
    def __init__(self, impl, threads, input_path, factor, output_path, extra):
        self.impl = impl
        self.label = impl["label"]
        self.kind = impl["kind"]
        self.env = os.environ.copy()
        for var in (
            "BLOOD_THREADS",
            "BLOOD_LANCZOS_COMPRESS",
            "BLOOD_LANCZOS_TIMING",
            "RAYON_NUM_THREADS",
            "BENCH_THREADS",
            "VIPS_CONCURRENCY",
        ):
            self.env.pop(var, None)
        self.output_path = Path(output_path)
        self.threads = threads
        if self.kind == "blood":
            self.env["BLOOD_THREADS"] = str(threads)
            if self.label == "blood_balanced":
                self.env["BLOOD_LANCZOS_COMPRESS"] = "balanced"
            else:
                self.env.pop("BLOOD_LANCZOS_COMPRESS", None)
            self.cmd = [impl["bin"], str(Path(input_path).resolve()), factor]
            self.output_path = blood_output_path(Path(input_path), factor)
        elif self.kind == "pillow":
            if threads != 1:
                # Pillow is single-threaded; still one fresh process per run.
                pass
            self.cmd = [sys.executable, str(WRAPPERS / "pillow_resize.py"), str(input_path), factor, str(output_path)]
        else:
            if self.kind == "rust":
                self.env["BENCH_THREADS"] = str(threads)
                if self.label == "rust_fast_image_resize":
                    self.env["RAYON_NUM_THREADS"] = str(threads)
            elif self.kind == "vips":
                self.env["VIPS_CONCURRENCY"] = str(threads)
                libdir = extra.get("vips_libdir")
                if libdir:
                    old = self.env.get("LD_LIBRARY_PATH", "")
                    self.env["LD_LIBRARY_PATH"] = libdir + (":" + old if old else "")
            self.cmd = [impl["bin"], str(input_path), factor, str(output_path)]
        if self.kind == "vips" and extra.get("vips_libdir"):
            old = self.env.get("LD_LIBRARY_PATH", "")
            if old and str(extra["vips_libdir"]) not in old.split(":"):
                self.env["LD_LIBRARY_PATH"] = str(extra["vips_libdir"]) + ":" + old

    def run(self, measurer, cwd, errpath):
        if self.output_path.exists():
            try:
                self.output_path.unlink()
            except OSError:
                pass
        res = measurer.measure(self.cmd, self.env, cwd, errpath)
        code = res["code"]
        ok = code == 0 and self.output_path.is_file()
        out_bytes = self.output_path.stat().st_size if ok else None
        error = "" if ok else (
            res["error"] or f"exit {code}" + ("" if self.output_path.is_file() else "; output missing")
        )
        return {
            "wall_ms": res["wall_ms"],
            "peak_rss_kib": res["peak_rss_kib"],
            "output_bytes": out_bytes,
            "status": "ok" if ok else "error",
            "error": error,
        }


def compare_to_pillow(ref_path, got_path):
    """Compare two PNGs as 8-bit premultiplied RGBA (same metric as compare_pillow.py)."""
    ref = np.asarray(Image.open(ref_path).convert("RGBA"), dtype=np.int32)
    got = np.asarray(Image.open(got_path).convert("RGBA"), dtype=np.int32)
    if ref.shape != got.shape:
        return None
    h, w = ref.shape[:2]
    a = ref.copy()
    b = got.copy()
    a[..., :3] = (a[..., :3] * a[..., 3:] * 2 + 255) // 510
    b[..., :3] = (b[..., :3] * b[..., 3:] * 2 + 255) // 510
    d = np.abs(a - b)
    n = h * w * 4
    return int(d.max()), float(d.sum(dtype=np.int64) / n), float(100.0 * (d > 1).sum(dtype=np.int64) / n)


# ---------------------------------------------------------------------------
# summary tables and text
# ---------------------------------------------------------------------------

def impl_detail_text(label, info):
    blood_ver = info.get("blood", {}).get("version", "unknown")
    rust = info.get("rust", {})
    zig = info.get("zig", {})
    c = info.get("c", {})
    py = info.get("python", {})
    if label == "blood_fast":
        return [
            f"Version: {blood_ver} (binary sha256 {info.get('blood', {}).get('binary_sha256', '?')[:16]}...)",
            "Build flags: prebuilt release `bin/blood_lanczos`, x86-64-v3 (AVX2+FMA), not rebuilt for this benchmark.",
            "Lanczos variant: Lanczos3, support 3, f64 weights stored as f32, widened kernel when downscaling, f32 premultiplied samples.",
            "Alpha: YES — premultiplies colour before filtering and unpremultiplies once at the end; alpha<0.5 becomes (0,0,0,0).",
            "Colour: stored 8-bit sRGB values, no colour-space conversion; gAMA/iCCP/sRGB chunks copied.",
            "PNG encoder: RGB8 when output is opaque else RGBA8; per-row heuristic filter; Fast parallel DEFLATE (default mode); writes atomically.",
            "Threads: `BLOOD_THREADS=1` or `8` (`std.tasks.PoolTasks`); 8T parallelises unfilter/encode/resample stripes; LZ77/Huffman stream remains striped with sync flushes. 1T is fully single-threaded.",
        ]
    if label == "blood_balanced":
        return [
            f"Version: {blood_ver} (same binary as blood_fast)",
            "Build flags: same prebuilt release binary.",
            "Lanczos variant: same as blood_fast.",
            "Alpha: YES (same as blood_fast).",
            "Colour: same as blood_fast.",
            "PNG encoder: same format/filter choices, but `BLOOD_LANCZOS_COMPRESS=balanced` selects the smaller-file hash-chain DEFLATE matcher (depth 6, lazy 8).",
            "Threads: `BLOOD_THREADS=1` or `8`; same threading as blood_fast. Balanced encoding is slower than Fast.",
        ]
    if label == "blood_fast_aa":
        return [
            "A/A duplicate of blood_fast: the same binary with the same options under a second label, used only to measure run-to-run noise.",
        ]
    if label == "rust_fast_image_resize":
        return [
            f"Version: fast_image_resize 6.2.0; {rust.get('cargo', '')}; {rust.get('rustc', '')}",
            "Build flags: " + rust.get("build_flags", "cargo --release") + "; `fast_image_resize = \"=6.2.0\"` with `rayon` feature.",
            "Lanczos variant: `ResizeAlg::Convolution(FilterType::Lanczos3)` — separable f64 weight precomputation, widened kernel when downscaling, SIMD convolution.",
            "Alpha: YES — `ResizeOptions::default()` has `mul_div_alpha=true`, premultiplies and unpremultiplies RGBA.",
            "Colour: stored 8-bit values, no colour conversion.",
            "PNG encoder: shared `image` 0.25.10 `PngEncoder` (flate2/miniz_oxide DEFLATE level 6, adaptive row filtering), RGB8 if source had no alpha.",
            "Threads: resizer uses rayon (`RAYON_NUM_THREADS=1`/`8`); PNG decode/encode single-threaded.",
        ]
    if label == "rust_image":
        return [
            f"Version: image 0.25.10; {rust.get('cargo', '')}; {rust.get('rustc', '')}",
            "Build flags: " + rust.get("build_flags", "cargo --release") + "; `image = \"=0.25.10\"`, default-features=false, features=[\"png\"].",
            "Lanczos variant: `imageops::resize(..., FilterType::Lanczos3)` — separable f32 weights, vertical then horizontal pass, f32 intermediate.",
            "Alpha: NO — filters straight RGBA channels independently (crate docs say the caller must premultiply).",
            "Colour: stored 8-bit values, no colour conversion.",
            "PNG encoder: shared `image` 0.25.10 `PngEncoder` (flate2/miniz_oxide DEFLATE level 6, adaptive row filtering), RGB8 if source had no alpha.",
            "Threads: all steps single-threaded (resize loops use no rayon; build has no rayon feature).",
        ]
    if label == "rust_pic_scale":
        return [
            f"Version: pic-scale 0.7.18; {rust.get('cargo', '')}; {rust.get('rustc', '')}",
            "Build flags: " + rust.get("build_flags", "cargo --release") + "; `pic-scale = \"=0.7.18\"` default features (includes novtb threading).",
            "Lanczos variant: `ResamplingFunction::Lanczos3` via `Scaler::plan_rgba_resampling`.",
            "Alpha: YES — `plan_rgba_resampling(..., premultiply_alpha=true)` premultiplies and unpremultiplies.",
            "Colour: stored 8-bit values, no colour conversion.",
            "PNG encoder: shared `image` 0.25.10 `PngEncoder` (flate2/miniz_oxide DEFLATE level 6, adaptive row filtering), RGB8 if source had no alpha.",
            "Threads: resizer uses pic-scale's novtb thread pool; wrapper sets `ThreadingPolicy::Single` or `Fixed(n)` from `BENCH_THREADS=1`/`8`; PNG decode/encode single-threaded.",
        ]
    if label == "zig_zignal":
        return [
            f"Version: zignal 0.9.1; Zig {zig.get('zig', 'unknown')}",
            "Build flags: " + zig.get("build_flags", "zig build-exe -O ReleaseFast ...") + f". {zig.get('compat_patch', '')}.",
            "Lanczos variant: `Interpolation.lanczos` (a=3) — 2D 6x6 kernel per output pixel with f32 weights (not separable); border pixels whose 6x6 window crosses the image edge are left unset by zignal and zero-filled by the wrapper.",
            "Alpha: NO — filters straight RGBA channels independently; no premultiplication.",
            "Colour: stored 8-bit values, no colour conversion.",
            "PNG decoder/encoder: zignal's pure-Zig codec; adaptive row filtering (sampled every 8 rows for height>512), its own DEFLATE level 6 default strategy; RGB8 if source had no alpha.",
            "Threads: all steps single-threaded (zignal has no thread pool).",
        ]
    if label == "c_vips":
        return [
            f"Version: libvips {c.get('libvips_version', 'unknown')}; compiler: {c.get('compiler', 'unknown')}",
            "Build flags: " + c.get("libvips_build_flags", "cc -O2 ... -lvips"),
            "Lanczos variant: libvips `VIPS_KERNEL_LANCZOS3` for downscaling (`vips_reduceh`/`reducev`); NOTE: in libvips 8.19 `vips_resize` upsizes with `vips_affine` using its `bicubic` interpolator (see resize.c), not Lanczos3. Downscales use Lanczos3.",
            "Alpha: NO — libvips resize/reduce do not premultiply alpha (straight RGBA channels filtered independently).",
            "Colour: stored 8-bit values, no colour-space conversion; PNG metadata may pass through.",
            "PNG encoder: `vips_pngsave` defaults — compression 6, filter none; preserves RGB/RGBA band count.",
            "Threads: `VIPS_CONCURRENCY=1` or `8`; libvips pipeline/workers may run concurrently; PNG load/save are sequential.",
        ]
    if label == "python_pillow":
        return [
            f"Version: Pillow {py.get('pillow', 'unknown')}, Python {py.get('python', 'unknown')}, numpy {py.get('numpy', 'unknown')}",
            "Build flags: system/installed Pillow package (no rebuild).",
            "Lanczos variant: `Image.Resampling.LANCZOS` (Pillow `ImagingResample`; 22-bit fixed-point weights, widened when downscaling, 8-bit intermediate).",
            "Alpha: YES — Pillow premultiplies RGBA to RGBa internally before resampling and unpremultiplies afterwards.",
            "Colour: stored 8-bit values, no colour conversion; RGB output when result is fully opaque.",
            "PNG encoder: Pillow `save(..., \"PNG\")` defaults — zlib level 6, adaptive filtering.",
            "Threads: decode, resize and encode are single-threaded. Whole-process time includes Python interpreter start-up and imports (~45-55 ms), unlike native wrappers.",
        ]
    return []


def write_summary(out_path, rows, impls, skipped, info, extra, args, cases, thread_settings, load_start, load_end, start_time, end_time):
    labels = [im["label"] for im in impls]
    measured = [r for r in rows if r["phase"] == "measured" and r["status"] == "ok"]

    def med_wall(image, factor, threads, label):
        vals = [
            r["wall_ms"]
            for r in measured
            if r["image"] == image and r["factor"] == factor
            and r["threads"] == threads and r["label"] == label
        ]
        return statistics.median(vals) if vals else None

    def med_size(image, factor, label):
        vals = [
            r["output_bytes"]
            for r in measured
            if r["image"] == image and r["factor"] == factor
            and r["threads"] == 1 and r["label"] == label and r["output_bytes"] is not None
        ]
        if not vals:
            vals = [
                r["output_bytes"]
                for r in measured
                if r["image"] == image and r["factor"] == factor
                and r["label"] == label and r["output_bytes"] is not None
            ]
        return statistics.median(vals) if vals else None

    closeness = {}
    for r in rows:
        if r.get("max_abs_diff") is not None:
            closeness.setdefault((r["label"], r["image"], r["factor"]), r["max_abs_diff"])
    # richer closeness mapping from columns
    close_full = {}
    for r in rows:
        if r.get("mean_abs_diff") is not None and r.get("pct_gt1") is not None and r.get("max_abs_diff") is not None:
            key = (r["label"], r["image"], r["factor"])
            if key not in close_full:
                close_full[key] = (r["max_abs_diff"], r["mean_abs_diff"], r["pct_gt1"])

    case_labels = [(im["name"], f) for im in cases for f in im["factors"]]
    case_str = lambda im, f: f"{im} {f}"

    full_cases = {(s["name"], f) for s in IMAGE_SPECS for f in s["factors"]}
    partial = set(case_labels) != full_cases or set(thread_settings) != {1, 8}
    lines = []
    lines.append("# Cross-implementation Lanczos3 PNG resize benchmark\n")
    if partial:
        lines.append(f"> **PARTIAL / SMOKE RUN** — this run covered {len(case_labels)} case(s) and thread setting(s) {thread_settings}, not the full default matrix ({len(full_cases)} cases, 1 and 8 threads). Do not use these numbers as the final benchmark.\n")
    lines.append(f"- Generated: {start_time} to {end_time} (local time)")
    lines.append(f"- Load average at start: {load_start[0]:.2f} {load_start[1]:.2f} {load_start[2]:.2f}")
    lines.append(f"- Load average at end: {load_end[0]:.2f} {load_end[1]:.2f} {load_end[2]:.2f}")
    lines.append(f"- Measured rounds per case/setting: {args.rounds} (plus 1 discarded warm-up per implementation); order reshuffled each round (seed {args.seed}); fresh process per run; median wall time.")
    lines.append(f"- Thread settings: {', '.join(str(t) for t in thread_settings)} (`BLOOD_THREADS`, `RAYON_NUM_THREADS`, `BENCH_THREADS`, `VIPS_CONCURRENCY` as applicable).")
    lines.append(f"- Images: deterministic synthetic images generated by the script (no real/testdata images). Factors: {', '.join(sorted({f for _, f in case_labels}, key=lambda x: (int(x) > 0, abs(int(x)))))}.")
    lines.append("- Whole-process wall time includes process startup, PNG decode, resize, PNG encode and file write. Output size rule matches `blood_lanczos` (`n*k` up; `max(1, floor((2n+k)/(2k)))` down).")
    lines.append("- Pixel closeness: 8-bit premultiplied RGBA vs Pillow LANCZOS (same metric as `scripts/compare_pillow.py`): max abs diff, mean abs diff, % of all RGBA samples with |diff| > 1. Computed once per implementation/image/factor from the thread-1 output.")
    lines.append("- Machine/OS details and tool versions are in `machine.md`; exact build metadata is in `build_info.json`.\n")

    if skipped:
        lines.append("## Skipped implementations\n")
        for who, why in skipped:
            lines.append(f"- **{who}**: {why}")
        lines.append("")

    # timing tables: one block per case, implementations as rows, fastest first.
    # Each case/thread setting has its own 1.0x reference: the fastest median there.
    lines.append(
        "Timing tables list implementations as rows, fastest first. "
        "Each cell shows the absolute median and a multiplier: `1.0x` is the fastest "
        "implementation in that case and thread setting, and every other multiplier is "
        "that implementation's median divided by the fastest median. "
        "`blood_fast_aa` is the A/A duplicate of `blood_fast`, not a separate tool.\n"
    )
    for threads in thread_settings:
        lines.append(f"## Wall time, {threads} thread{'s' if threads != 1 else ''} (median ms and vs fastest)\n")
        for im, f in case_labels:
            lines.append(f"### {im}, factor {f}\n")
            entries = []
            for l in labels:
                v = med_wall(im, f, threads, l)
                entries.append((l, v))
            present = [v for l, v in entries if v is not None and l != "blood_fast_aa"]
            if not present:
                present = [v for _, v in entries if v is not None]
            fastest = min(present) if present else None
            entries.sort(key=lambda item: (item[1] is None, item[1] if item[1] is not None else 0.0, labels.index(item[0])))
            trows = []
            for l, v in entries:
                if v is None or not fastest:
                    trows.append([f"{l} ({SHORT.get(l, l)})", "n/a", "n/a"])
                else:
                    trows.append([f"{l} ({SHORT.get(l, l)})", f"{v:.1f} ms", format_vs_fastest(v, fastest)])
            lines.append(md_table(["implementation", "median", "vs fastest"], trows))
            lines.append("")

    # geometric-mean comparison: absolute geomean of per-case medians, plus
    # multiplier against the fastest geomean in that thread column.
    lines.append("## Comparison (geometric mean of per-case median ms, fastest first)\n")
    geo = {}
    for l in labels:
        for t in thread_settings:
            vals = []
            for im, f in case_labels:
                v = med_wall(im, f, t, l)
                if v:
                    vals.append(v)
            geo[(l, t)] = geometric_mean(vals)
    sort_thread = 8 if 8 in thread_settings else thread_settings[-1]
    ordered = sorted(
        labels,
        key=lambda l: (
            geo[(l, sort_thread)] is None,
            geo[(l, sort_thread)] if geo[(l, sort_thread)] is not None else 0.0,
            labels.index(l),
        ),
    )
    fastest_geo = {}
    for t in thread_settings:
        vals = [geo[(l, t)] for l in labels if geo[(l, t)] is not None and l != "blood_fast_aa"]
        if not vals:
            vals = [geo[(l, t)] for l in labels if geo[(l, t)] is not None]
        fastest_geo[t] = min(vals) if vals else None
    header = ["implementation"]
    for t in thread_settings:
        header += [f"{t}T geomean", f"{t}T vs fastest"]
    rrows = []
    for l in ordered:
        row = [f"{l} ({SHORT.get(l, l)})"]
        for t in thread_settings:
            v = geo[(l, t)]
            base = fastest_geo[t]
            if v is None or not base:
                row += ["n/a", "n/a"]
            else:
                row += [f"{v:.1f} ms", format_vs_fastest(v, base)]
        rrows.append(row)
    lines.append(md_table(header, rrows))
    sort_note = f"{sort_thread}T"
    lines.append(
        f"\nSorted by {sort_note} geometric-mean time, fastest first. "
        "The geomean is taken over the per-case median wall times. "
        "`1.0x` is the fastest geomean in that thread column (the A/A duplicate is not used as the reference); every other multiplier is "
        "that column's geomean divided by the fastest geomean in the same column. "
        "1T and 8T each have their own `1.0x`. Pillow includes Python start-up.\n"
    )

    # sizes
    lines.append("## Output file sizes (KiB)\n")
    header = ["image", "factor"] + [SHORT.get(l, l) for l in labels]
    srows = []
    for im, f in case_labels:
        row = [im, f]
        for l in labels:
            v = med_size(im, f, l)
            row.append("n/a" if v is None else f"{v / 1024.0:.1f}")
        srows.append(row)
    lines.append(md_table(header, srows))
    lines.append("")
    lines.append("Output size ratio (geometric mean vs Pillow): " + ", ".join(
        f"{SHORT.get(l, l)} {gm:.2f}x"
        for l in labels
        for gm in [geometric_mean([
            (med_size(im, f, l) / med_size(im, f, "python_pillow"))
            for im, f in case_labels
            if med_size(im, f, l) and med_size(im, f, "python_pillow")
        ])]
        if gm is not None
    ) + ".\n")

    # peak RSS
    def med_rss(image, factor, label):
        vals = [
            r["peak_rss_kib"]
            for r in measured
            if r["image"] == image and r["factor"] == factor
            and r["threads"] == 1 and r["label"] == label
            and r["peak_rss_kib"] is not None
        ]
        if not vals:
            vals = [
                r["peak_rss_kib"]
                for r in measured
                if r["image"] == image and r["factor"] == factor
                and r["label"] == label and r["peak_rss_kib"] is not None
            ]
        return statistics.median(vals) if vals else None

    lines.append("## Peak RSS (median MiB, thread-1 runs; measured with a minimal fork launcher)\n")
    header = ["image", "factor"] + [SHORT.get(l, l) for l in labels]
    rrows = []
    for im, f in case_labels:
        row = [im, f]
        for l in labels:
            v = med_rss(im, f, l)
            row.append("n/a" if v is None else f"{v / 1024.0:.1f}")
        rrows.append(row)
    lines.append(md_table(header, rrows))
    lines.append("\nRSS values include each process's image buffers and, for Pillow, the Python interpreter baseline. The minimal fork launcher has a ~6 MiB floor.\n")

    # closeness
    lines.append("## Pixel closeness to Pillow LANCZOS (max abs / mean abs / % samples >1)\n")
    lines.append("Premultiplied 8-bit RGBA; values are `max / mean / %>1`. `0 / 0 / 0%` for Pillow itself.\n")
    header = ["image", "factor"] + [SHORT.get(l, l) for l in labels]
    crows = []
    for im, f in case_labels:
        row = [im, f]
        for l in labels:
            v = close_full.get((l, im, f))
            if v is None:
                row.append("n/a")
            else:
                row.append(f"{v[0]} / {v[1]:.3f} / {v[2]:.3f}%")
        crows.append(row)
    lines.append(md_table(header, crows))
    lines.append("")

    # A/A noise
    lines.append("## Noise check: A/A pair (blood_fast vs blood_fast_aa, same binary)\n")
    header = ["image", "factor"]
    for t in thread_settings:
        header += [f"{t}T fast ms", f"{t}T aa ms", f"{t}T |diff|%"]
    nrows = []
    noise_vals = []
    for im, f in case_labels:
        row = [im, f]
        for t in thread_settings:
            a = med_wall(im, f, t, "blood_fast")
            b = med_wall(im, f, t, "blood_fast_aa")
            if a is None or b is None:
                row += ["n/a", "n/a", "n/a"]
            else:
                pct = abs(b - a) / a * 100.0
                row += [f"{a:.1f}", f"{b:.1f}", f"{pct:.2f}%"]
                noise_vals.append(pct)
        nrows.append(row)
    lines.append(md_table(header, nrows))
    if noise_vals:
        lines.append(f"\nA/A median |difference|: {statistics.median(noise_vals):.2f}%; max: {max(noise_vals):.2f}% (across cases and thread settings).\n")

    # implementation details
    lines.append("## Versions, build flags and settings\n")
    for im in impls:
        l = im["label"]
        lines.append(f"### {l} ({SHORT.get(l, l)})\n")
        for s in impl_detail_text(l, info):
            lines.append(f"- {s}")
        lines.append("")

    # method / notes / exclusions
    lines.append("## Method and notes\n")
    lines.append("- The benchmark script located the repository from its own path; tool locations came from environment variables or PATH. It generated four deterministic synthetic PNGs (photo-like 640x480, photo-like 1600x1200, UI/diagram-like 800x600 with flat areas and sharp edges, and 640x480 RGBA with soft alpha) and ran each case on copies in a temporary working directory.")
    lines.append("- For every case and thread setting, each available implementation was run once as a discarded warm-up, then in alternating rounds with the implementation order rotated and shuffled each round. A fresh process was used for every run; medians are reported. Wall time is parent-observed fork-to-exit time; peak RSS is the child's `ru_maxrss` (KiB).")
    lines.append("- Wrapper overhead vs native CLI: all non-Pillow wrappers are compiled native binaries doing decode+resize+encode in one process, so wrapper startup is small (~1 ms process exec). Pillow is a Python process and includes interpreter start-up and Pillow import time (~45-55 ms) in its whole-process number, which makes its comparison conservative. PNG codecs differ between implementations (Blood own DEFLATE, libpng/zlib in Pillow and libvips, pure-Rust miniz_oxide in the Rust wrappers, pure-Zig DEFLATE in zignal), and those differences are part of the whole job measured here.")
    lines.append("- Rust crate MSRVs: fast_image_resize 6.2.0 requires Rust >= 1.87, image 0.25.10 >= 1.88, pic-scale 0.7.18 >= 1.89 and edition 2024. If only the system Rust 1.85.1 is installed, the script reports the cargo failure and skips Rust; point `CARGO`/`RUSTC` at a newer toolchain (e.g. the supplied Rust 1.101 tarball).")
    lines.append("- zignal 0.9.1 notes: its `.lanczos` resize path computes a 2D 6x6 kernel per pixel with straight alpha and leaves border pixels unset (the wrapper zero-fills them before the call). Its PNG file I/O APIs use pre-0.17 Zig std; `wrappers/zig/patch_zignal.py` makes a temporary compatibility copy for Zig 0.17.1 without changing the resize algorithm, and the benchmark builds against that copy.")
    lines.append("- libvips note: `vips_resize` applies the requested LANCZOS3 kernel when downscaling (`vips_reduceh`/`reducev`), but its upscaling path in 8.19 calls `vips_affine` with libvips' `bicubic` interpolator (see `libvips/resample/resize.c`). It also does not premultiply alpha. Results for vips on upscales should therefore be read with that in mind.")
    lines.append("- Exclusions: `stb_image_resize2` was excluded because it has no Lanczos filter (its filters include Mitchell, Catmull-Rom, cubic, triangle, point/sampling variants, but not Lanczos3). No real/testdata images are used. Factors 2, 4 and -2 are the default matrix (factor 5 is supported via `--factors 2,4,5,-2` but was left out of the default set to keep the large-image/zignal runs bounded; the 1600x1200 image's x4 case is also omitted because zignal's 2D kernel would make a 30.7 MP output dominate the run).")
    lines.append("- `blood_fast_aa` is intentionally a second label for the same `blood_fast` binary/settings; it is included in the tables and in the A/A noise section, not as a distinct implementation.")
    lines.append("- SHA-256 of the Blood binary used: `" + str(info.get("blood", {}).get("binary_sha256")) + "`.\n")

    out_path.write_text("\n".join(lines) + "\n")



def _csv_num(value, cast):
    if value is None or value == "":
        return None
    return cast(value)


def render_existing(args):
    """Regenerate summary.md from committed runs.csv without rerunning the benchmark."""
    out_dir = Path(args.out_dir).resolve()
    csv_path = out_dir / "runs.csv"
    info_path = out_dir / "build_info.json"
    summary_path = out_dir / "summary.md"
    if not csv_path.is_file():
        sys.exit(f"runs.csv not found: {csv_path}")
    if not info_path.is_file():
        sys.exit(f"build_info.json not found: {info_path}")
    binfo = json.loads(info_path.read_text())
    run = binfo.get("run", {})
    info = {k: v for k, v in binfo.items() if k != "run"}
    rows = []
    with open(csv_path, newline="") as f:
        for raw in csv.DictReader(f):
            row = dict(raw)
            row["threads"] = int(row["threads"])
            row["round"] = int(row["round"]) if row.get("round") not in (None, "") else 0
            row["wall_ms"] = _csv_num(row.get("wall_ms"), float)
            row["peak_rss_kib"] = _csv_num(row.get("peak_rss_kib"), float)
            row["output_bytes"] = _csv_num(row.get("output_bytes"), float)
            row["max_abs_diff"] = _csv_num(row.get("max_abs_diff"), float)
            row["mean_abs_diff"] = _csv_num(row.get("mean_abs_diff"), float)
            row["pct_gt1"] = _csv_num(row.get("pct_gt1"), float)
            if row["max_abs_diff"] is not None and float(row["max_abs_diff"]).is_integer():
                row["max_abs_diff"] = int(row["max_abs_diff"])
            rows.append(row)
    labels_present = []
    for label in LABELS:
        if any(r["label"] == label for r in rows):
            labels_present.append(label)
    for r in rows:
        if r["label"] not in labels_present:
            labels_present.append(r["label"])
    impls = [{"label": label} for label in labels_present]
    thread_settings = list(run.get("threads") or sorted({r["threads"] for r in rows}))
    cases = run.get("images")
    if not cases:
        cases = []
        seen = {}
        for r in rows:
            seen.setdefault(r["image"], [])
            if r["factor"] not in seen[r["image"]]:
                seen[r["image"]].append(r["factor"])
        cases = [{"name": name, "factors": factors} for name, factors in seen.items()]
    class Args:
        pass
    render_args = Args()
    render_args.rounds = int(run.get("rounds", args.rounds))
    render_args.seed = run.get("seed", args.seed)
    load_start = run.get("load_start", [0, 0, 0])
    load_end = run.get("load_end", [0, 0, 0])
    start_time = run.get("start", "unknown")
    end_time = run.get("end", "unknown")
    preserved = ""
    if summary_path.is_file():
        old = summary_path.read_text()
        marker = "## Supervisor review notes"
        if marker in old:
            preserved = old[old.index(marker):]
    write_summary(
        summary_path, rows, impls, [], info, {}, render_args,
        cases, thread_settings, load_start, load_end, start_time, end_time,
    )
    if preserved:
        text = summary_path.read_text().rstrip() + "\n\n" + preserved.lstrip()
        if not text.endswith("\n"):
            text += "\n"
        summary_path.write_text(text)
    print(f"rewrote {summary_path} from {csv_path}", file=sys.stderr)


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out-dir", default=str(ROOT / "results" / "compare"))
    ap.add_argument("--build-dir", default=str(ROOT / "results" / "tmp" / "compare-build"))
    ap.add_argument("--rounds", type=int, default=7)
    ap.add_argument("--threads", default="1,8")
    ap.add_argument("--images", default="", help="comma-separated image name filter (default: all)")
    ap.add_argument("--factors", default="", help="comma-separated factor override for all selected images")
    ap.add_argument("--seed", type=int, default=20261225)
    ap.add_argument("--no-build", action="store_true", help="skip building wrappers (reuse --build-dir)")
    ap.add_argument("--work-dir", default="", help="keep temporary work dir at this path")
    ap.add_argument("--keep-work", action="store_true")
    ap.add_argument(
        "--render-only",
        action="store_true",
        help="rewrite summary.md from an existing runs.csv and build_info.json; do not rerun timings",
    )
    args = ap.parse_args()

    if args.render_only:
        render_existing(args)
        return

    if args.rounds < 7:
        ap.error("--rounds must be at least 7 (the benchmark requires at least 7 measured rounds)")
    try:
        thread_settings = [int(x) for x in args.threads.split(",") if x.strip()]
    except ValueError:
        ap.error("--threads must be comma-separated integers")
    if not thread_settings or any(t < 1 for t in thread_settings):
        ap.error("bad --threads")

    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    build_dir = Path(args.build_dir).resolve()
    build_dir.mkdir(parents=True, exist_ok=True)

    # Select images/factors
    wanted_images = {x.strip() for x in args.images.split(",") if x.strip()}
    cases = []
    for spec in IMAGE_SPECS:
        if wanted_images and spec["name"] not in wanted_images:
            continue
        factors = spec["factors"]
        if args.factors:
            factors = [f.strip() for f in args.factors.split(",") if f.strip()]
        bad = [f for f in factors if f not in FACTORS]
        if bad:
            ap.error(f"bad factor(s): {bad}")
        cases.append({"name": spec["name"], "factors": factors})
    if not cases:
        ap.error("no images selected")

    load_start = os.getloadavg()
    start_time = time.strftime("%Y-%m-%d %H:%M:%S")
    t_start = time.time()

    if args.no_build:
        # Best-effort discovery of existing binaries (no compile).
        skipped = []
        info = {}
        impls = []
        bins = {}
        blood_bin = os.environ.get("BLOOD_LANCZOS") or str(ROOT / "bin" / "blood_lanczos")
        if Path(blood_bin).is_file() and os.access(blood_bin, os.X_OK):
            bins["blood"] = blood_bin
            blood_cli = find_exe("BLOOD", ["blood"])
            bv = first_line(run_cmd_capture([blood_cli, "--version"])[1]) if blood_cli else ""
            info["blood"] = {"version": bv or "prebuilt binary", "binary_sha256": sha256_file(blood_bin), "build_flags": "prebuilt (no rebuild)"}
        else:
            skipped.append(("Blood", f"binary not executable: {blood_bin}"))
        rdir = build_dir / "rust-target" / "release"
        for label, name in (("rust_fast_image_resize", "fir_resize"), ("rust_image", "image_resize"), ("rust_pic_scale", "picscale_resize")):
            if (rdir / name).is_file():
                bins[label] = rdir / name
            else:
                skipped.append((label, "binary missing (--no-build)"))
        zv = build_dir / "zig" / "zignal_resize"
        if zv.is_file():
            bins["zig_zignal"] = zv
        else:
            skipped.append(("Zig zignal", "binary missing (--no-build)"))
        cv = build_dir / "c" / "vips_resize"
        if cv.is_file():
            bins["c_vips"] = cv
            vlib = os.environ.get("VIPS")
            extra_vips = None
            if vlib:
                p = Path(vlib)
                extra_vips = str(p / "lib" if (p / "lib").is_dir() else p)
            if not extra_vips:
                skipped.append(("C libvips", "VIPS not set for runtime LD_LIBRARY_PATH"))
        else:
            skipped.append(("C libvips", "binary missing (--no-build)"))
        extra = {"vips_libdir": extra_vips if cv.is_file() else None}
        bins["python_pillow"] = "pillow"
        import PIL
        info["python"] = {"python": platform.python_version(), "pillow": PIL.__version__, "numpy": np.__version__}
        for label in LABELS:
            if label.startswith("blood_"):
                if "blood" in bins:
                    impls.append({"label": label, "kind": "blood", "bin": bins["blood"]})
            elif label == "python_pillow":
                impls.append({"label": label, "kind": "pillow"})
            elif label in bins:
                kind = "vips" if label == "c_vips" else ("zig" if label == "zig_zignal" else "rust")
                impls.append({"label": label, "kind": kind, "bin": str(bins[label])})
    else:
        impls, skipped, info, extra = build_all(args, build_dir)

    if not impls:
        sys.exit("no implementations available to benchmark")
    for who, why in skipped:
        print(f"skip {who}: {why}", file=sys.stderr)

    # Work directory (generated inputs and per-run copies)
    if args.work_dir:
        work = Path(args.work_dir).resolve()
        work.mkdir(parents=True, exist_ok=True)
    else:
        work = Path(tempfile.mkdtemp(prefix="lanczos-compare-"))

    measurer = Measurer()
    try:
        image_paths = generate_images(work / "inputs")
        # Copy each generated input per implementation label and thread setting
        # (so Blood's write-next-to-input convention cannot collide across labels).
        copies = {}
        for im in impls:
            for t in thread_settings:
                d = work / "inputs" / im["label"] / f"t{t}"
                d.mkdir(parents=True, exist_ok=True)
                for c in cases:
                    src = image_paths[c["name"]]
                    dst = d / src.name
                    shutil.copyfile(src, dst)
                    copies[(im["label"], t, c["name"])] = dst
        out_base = work / "outputs"
        out_base.mkdir(parents=True, exist_ok=True)
        for im in impls:
            (out_base / im["label"]).mkdir(parents=True, exist_ok=True)

        rows = []
        last_output = {}  # (label, image, factor, threads) -> Path
        impl_by_label = {im["label"]: im for im in impls}
        case_index = 0
        for t in thread_settings:
            for c in cases:
                img = c["name"]
                for factor in c["factors"]:
                    case_index += 1
                    rng = random.Random(args.seed + case_index * 1009 + t * 9176)
                    labels_avail = [im["label"] for im in impls]
                    tag = f"_x{factor}" if int(factor) > 0 else f"_div{-int(factor)}"
                    # Warm-up (discarded) for each implementation, in a stable order.
                    warm_order = list(labels_avail)
                    warm_rng = random.Random(args.seed + case_index * 77 + t)
                    warm_rng.shuffle(warm_order)
                    prev_order = None
                    for phase, round_no, order in [("warmup", 0, warm_order)] + [
                        ("measured", r, None) for r in range(1, args.rounds + 1)
                    ]:
                        if order is None:
                            order = list(labels_avail)
                            rot = rng.randrange(len(order)) if len(order) > 1 else 0
                            order = order[rot:] + order[:rot]
                            rng.shuffle(order)
                            if prev_order is not None and len(order) > 1 and order == prev_order:
                                order = order[1:] + order[:1]
                        prev_order = list(order)
                        for label in order:
                            im = impl_by_label[label]
                            src_copy = copies[(label, t, img)]
                            out_path = out_base / label / f"{img}{tag}_t{t}.png"
                            runner = ImplRun(im, t, src_copy, factor, out_path, extra)
                            res = runner.run(measurer, str(work), work / ".stderr")
                            actual_out = runner.output_path
                            if res["status"] == "ok":
                                last_output[(label, img, factor, t)] = actual_out
                            row = {
                                "label": label,
                                "implementation": label,
                                "image": img,
                                "width": None,
                                "height": None,
                                "factor": factor,
                                "out_width": None,
                                "out_height": None,
                                "threads": t,
                                "phase": phase,
                                "round": round_no,
                                "wall_ms": round(res["wall_ms"], 4),
                                "peak_rss_kib": res["peak_rss_kib"],
                                "output_bytes": res["output_bytes"],
                                "max_abs_diff": None,
                                "mean_abs_diff": None,
                                "pct_gt1": None,
                                "status": res["status"],
                                "error": res["error"],
                            }
                            rows.append(row)
                            if res["status"] != "ok":
                                print(f"ERROR {label} {img} {factor} t{t} r{round_no}: {res['error']}", file=sys.stderr)
                    # progress line
                    def m(label):
                        v = [r["wall_ms"] for r in rows if r["image"] == img and r["factor"] == factor and r["threads"] == t and r["label"] == label and r["phase"] == "measured" and r["status"] == "ok"]
                        return f"{statistics.median(v):.1f}" if v else "n/a"
                    print(f"done {img} {factor} t{t}: blood_fast {m('blood_fast')} ms, blood_balanced {m('blood_balanced')} ms, pillow {m('python_pillow')} ms", file=sys.stderr)

        # Closeness against Pillow LANCZOS output (thread 1 if possible)
        closeness = {}
        for c in cases:
            img = c["name"]
            for factor in c["factors"]:
                ref = last_output.get(("python_pillow", img, factor, 1)) or last_output.get(("python_pillow", img, factor, thread_settings[0]))
                if ref is None:
                    continue
                closeness[("python_pillow", img, factor)] = (0, 0.0, 0.0)
                for im in impls:
                    label = im["label"]
                    if label == "python_pillow":
                        continue
                    got = last_output.get((label, img, factor, 1)) or last_output.get((label, img, factor, thread_settings[0]))
                    if got is None or not Path(got).is_file():
                        continue
                    try:
                        val = compare_to_pillow(ref, got)
                    except Exception as e:
                        print(f"compare failed for {label} {img} {factor}: {e}", file=sys.stderr)
                        val = None
                    if val is not None:
                        closeness[(label, img, factor)] = val
        for r in rows:
            key = (r["label"], r["image"], r["factor"])
            if key in closeness and r["status"] == "ok":
                mx, mean, pct = closeness[key]
                r["max_abs_diff"] = mx
                r["mean_abs_diff"] = round(mean, 6)
                r["pct_gt1"] = round(pct, 6)

        # fill input/output dimensions for completeness
        image_info = {}
        for c in cases:
            with Image.open(image_paths[c["name"]]) as im:
                image_info[c["name"]] = im.size
        for r in rows:
            w, h = image_info[r["image"]]
            ow, oh = out_size(w, h, r["factor"])
            r["width"], r["height"], r["out_width"], r["out_height"] = w, h, ow, oh

        # Write raw CSV
        header = [
            "label", "implementation", "image", "width", "height", "factor",
            "out_width", "out_height", "threads", "phase", "round", "wall_ms",
            "peak_rss_kib", "output_bytes", "max_abs_diff", "mean_abs_diff",
            "pct_gt1", "status", "error",
        ]
        with open(out_dir / "runs.csv", "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=header, lineterminator="\n")
            w.writeheader()
            for r in rows:
                out = {k: ("" if r.get(k) is None else r.get(k)) for k in header}
                w.writerow(out)

        end_time = time.strftime("%Y-%m-%d %H:%M:%S")
        load_end = os.getloadavg()

        # build_info.json (no absolute paths)
        binfo = dict(info)
        binfo["run"] = {
            "start": start_time,
            "end": end_time,
            "load_start": [round(x, 2) for x in load_start],
            "load_end": [round(x, 2) for x in load_end],
            "rounds": args.rounds,
            "threads": thread_settings,
            "images": cases,
            "seed": args.seed,
            "pillow_randomly": False,
        }
        (out_dir / "build_info.json").write_text(json.dumps(binfo, indent=2) + "\n")

        write_summary(
            out_dir / "summary.md", rows, impls, skipped, info, extra, args,
            cases, thread_settings, load_start, load_end, start_time, end_time,
        )
        print(f"wrote {out_dir / 'runs.csv'}, {out_dir / 'summary.md'}, {out_dir / 'build_info.json'}", file=sys.stderr)
    finally:
        measurer.close()
        if not args.keep_work:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
