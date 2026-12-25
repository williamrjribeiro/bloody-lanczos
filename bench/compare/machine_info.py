#!/usr/bin/env python3
"""Write a scrubbed machine/OS/toolchain description for the comparison benchmark.

usage: machine_info.py [--out PATH] [--work-dir PATH] [--build-info PATH]

Everything reported is discovered from /proc, /sys (non-identifying files),
system commands and discovered tool versions.  Hostname, usernames, home
paths, IP/MAC addresses, serials, machine IDs and environment variable values
are never printed; outputs are passed through a scrubber before writing.
"""

import argparse
import contextlib
import ctypes
import getpass
import io
import json
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import time
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BENCH = Path(__file__).resolve().parent


# ---------------------------------------------------------------------------
# scrubbing
# ---------------------------------------------------------------------------

def make_scrubber():
    home = os.path.expanduser("~")
    user = getpass.getuser()
    host = socket.gethostname()
    literals = []
    if home and home not in ("/", "~"):
        literals.append((home, "<home>"))
    if host:
        literals.append((host, "<hostname>"))
        if "." in host and len(host.split(".")[0]) >= 3:
            literals.append((host.split(".")[0], "<hostname>"))
    literals.sort(key=lambda x: len(x[0]), reverse=True)

    def scrub(text):
        if text is None:
            return ""
        s = str(text)
        for old, new in literals:
            if old:
                s = s.replace(old, new)
        if user and len(user) >= 2:
            s = re.sub(r"(?<![A-Za-z0-9_])" + re.escape(user) + r"(?![A-Za-z0-9_])", "<user>", s)
        s = re.sub(r"/home/[^/\s\"']+", "<home>", s)
        s = re.sub(r"/Users/[^/\s\"']+", "<home>", s)
        if home and home not in ("/", "~"):
            s = s.replace(home, "<home>")
        s = re.sub(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", "<ip>", s)
        s = re.sub(r"\b(?:[0-9a-fA-F]{2}[:-]){5}[0-9a-fA-F]{2}\b", "<mac>", s)
        # IPv6: require at least 3 groups (or a compressed :: form) so times like 20:31:52 are not scrubbed.
        s = re.sub(r"(?<![0-9A-Za-z])(?:[0-9a-fA-F]{1,4}:){3,7}[0-9a-fA-F]{1,4}(?![0-9A-Za-z])", "<ipv6>", s)
        s = re.sub(r"(?<![0-9A-Za-z])(?=[0-9a-fA-F:]*::)(?:[0-9a-fA-F]{1,4}(?::[0-9a-fA-F]{1,4}){0,6})?::(?:[0-9a-fA-F]{1,4}(?::[0-9a-fA-F]{1,4}){0,6})?(?![0-9A-Za-z])", "<ipv6>", s)
        return s

    return scrub


def scrub_obj(scrub, obj):
    if isinstance(obj, dict):
        return {scrub(k): scrub_obj(scrub, v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [scrub_obj(scrub, v) for v in obj]
    if isinstance(obj, str):
        return scrub(obj)
    return obj


# ---------------------------------------------------------------------------
# discovery helpers
# ---------------------------------------------------------------------------

def read_text(path, default=""):
    try:
        return Path(path).read_text(errors="replace")
    except OSError:
        return default


def run_capture(cmd, env=None, timeout=30):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=timeout)
    except Exception as e:
        return None, str(e)
    return r.returncode, (r.stdout + r.stderr).strip()


def first_line(s):
    for line in (s or "").splitlines():
        if line.strip():
            return line.strip()
    return ""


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


def sha256_file(path):
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


# ---------------------------------------------------------------------------
# machine facts
# ---------------------------------------------------------------------------

def cpu_facts():
    text = read_text("/proc/cpuinfo")
    model = "unknown"
    flags = set()
    processors = 0
    phys = set()
    physical_ids = []
    for block in text.strip().split("\n\n"):
        fields = {}
        for line in block.splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                fields[k.strip()] = v.strip()
        if not fields:
            continue
        if "processor" in fields:
            processors += 1
        if model == "unknown" and "model name" in fields:
            model = fields["model name"]
        if "flags" in fields and not flags:
            flags = set(fields["flags"].split())
        if "physical id" in fields and "core id" in fields:
            phys.add((fields["physical id"], fields["core id"]))
        if "siblings" in fields:
            physical_ids.append(fields["siblings"])
    if processors == 0:
        processors = os.cpu_count() or 0
    interesting = ["avx", "avx2", "fma", "avx512f", "avx512bw", "avx512vl", "avx512vnni", "amx_tile"]
    present = [f for f in interesting if f in flags]
    return {
        "model": model,
        "logical": processors,
        "physical": len(phys) if phys else None,
        "flags": present,
    }


def cache_facts():
    base = Path("/sys/devices/system/cpu/cpu0/cache")
    vals = []
    if base.is_dir():
        for d in sorted(base.glob("index*")):
            def r(name):
                try:
                    return (d / name).read_text().strip()
                except OSError:
                    return ""
            lvl, typ, size = r("level"), r("type"), r("size")
            if lvl and size:
                vals.append((int(lvl), typ, size))
    if vals:
        vals.sort()
        return ", ".join(f"L{l}{t} {s}" for l, t, s in vals)
    text = read_text("/proc/cpuinfo")
    m = re.search(r"cache size\s*:\s*(.+)", text)
    return f"cache size {m.group(1).strip()}" if m else "unknown"


def memory_facts():
    text = read_text("/proc/meminfo")
    vals = {}
    for line in text.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            parts = v.split()
            if parts and parts[0].isdigit():
                vals[k.strip()] = int(parts[0])  # kB
    mem = vals.get("MemTotal")
    swap = vals.get("SwapTotal")
    fmt = lambda kb: f"{kb / 1024 / 1024:.2f} GiB ({kb / 1024:.0f} MiB)" if kb is not None else "unknown"
    return fmt(mem), fmt(swap)


def os_facts():
    pretty = "unknown"
    text = read_text("/etc/os-release")
    for line in text.splitlines():
        if line.startswith("PRETTY_NAME="):
            pretty = line.split("=", 1)[1].strip().strip('"')
            break
    return {
        "os": pretty,
        "kernel": platform.release(),
        "arch": platform.machine(),
        "libc": " ".join(platform.libc_ver()) if platform.libc_ver()[0] else "unknown",
    }


def virt_facts():
    container = "none detected"
    markers = []
    if Path("/.dockerenv").exists():
        markers.append("Docker (.dockerenv)")
    if Path("/run/.containerenv").exists():
        markers.append("containerenv")
    try:
        cg = Path("/proc/1/cgroup").read_text(errors="replace")
        for token in ("docker", "kubepods", "containerd", "lxc", "podman"):
            if token in cg:
                markers.append(f"cgroup:{token}")
                break
    except OSError:
        pass
    if markers:
        container = "yes (" + ", ".join(sorted(set(markers))) + ")"
    virt = "none detected"
    cpu = read_text("/proc/cpuinfo")
    hv = "hypervisor" in cpu.split()
    dmi_product = ""
    for p in ("/sys/class/dmi/id/product_name", "/sys/class/dmi/id/sys_vendor"):
        try:
            v = Path(p).read_text(errors="replace").strip()
            if v:
                dmi_product = (dmi_product + " / " + v) if dmi_product else v
        except OSError:
            pass
    if hv or dmi_product:
        bits = []
        if hv:
            bits.append("hypervisor CPU flag")
        if dmi_product:
            bits.append(f"DMI {dmi_product}")
        virt = "virtualized (" + "; ".join(bits) + ")"
    return container, virt


def mount_unescape(s):
    return s.replace("\\040", " ").replace("\\011", "\t").replace("\\012", "\n").replace("\\134", "\\")


def fs_facts(work_dir):
    target = str(Path(work_dir).resolve())
    best = None
    for line in read_text("/proc/mounts").splitlines():
        parts = line.split()
        if len(parts) < 3:
            continue
        mp = mount_unescape(parts[1])
        norm = mp.rstrip("/") or "/"
        if target == mp or target.startswith(norm.rstrip("/") + "/") or norm == "/":
            if best is None or len(mp) > len(best[0]):
                best = (mp, parts[2])
    if not best:
        return "unknown"
    return f"`{best[1]}` (mount point {best[0]})"


# ---------------------------------------------------------------------------
# tool versions
# ---------------------------------------------------------------------------

def version_info(scrub):
    out = {}

    # Blood
    blood_bin = os.environ.get("BLOOD_LANCZOS") or str(ROOT / "bin" / "blood_lanczos")
    blood_bin_p = Path(blood_bin)
    blood = {
        "binary_present": blood_bin_p.is_file(),
    }
    if blood_bin_p.is_file():
        blood["binary_sha256"] = sha256_file(blood_bin_p)
        blood["binary_bytes"] = blood_bin_p.stat().st_size
    blood_cli = find_exe("BLOOD", ["blood"])
    if blood_cli:
        rc, text = run_capture([blood_cli, "--version"])
        blood["cli_version"] = first_line(text)
    else:
        blood["cli_version"] = "not found (BLOOD not set and blood not on PATH)"
    blood["project_note"] = "prebuilt bin/blood_lanczos (see top-level README/BENCH_METHOD: Blood 0.0.21 release, x86-64-v3 AVX2+FMA; not rebuilt by benchmark)"
    out["Blood"] = blood

    # Rust
    cargo = find_exe("CARGO", ["cargo"])
    rustc = os.environ.get("RUSTC")
    if not (rustc and Path(rustc).is_file() and os.access(rustc, os.X_OK)):
        if cargo:
            sib = Path(cargo).resolve().parent / "rustc"
            if sib.is_file() and os.access(sib, os.X_OK):
                rustc = str(sib)
            else:
                rustc = find_exe("RUSTC", ["rustc"])
        else:
            rustc = find_exe("RUSTC", ["rustc"])
    rust = {}
    if cargo:
        rust["cargo"] = first_line(run_capture([cargo, "--version"])[1] or "")
    else:
        rust["cargo"] = "not found"
    if rustc:
        rust["rustc"] = first_line(run_capture([rustc, "--version"])[1] or "")
        rc, vv = run_capture([rustc, "-vV"])
        if rc == 0:
            keep = {}
            for line in vv.splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    if k.strip() in ("host", "release", "LLVM version", "commit-hash"):
                        keep[k.strip()] = v.strip()
            if keep:
                rust["rustc_details"] = keep
    else:
        rust["rustc"] = "not found"
    out["Rust"] = rust

    # Zig
    zig = find_exe("ZIG", ["zig"])
    out["Zig"] = {
        "zig": first_line(run_capture([zig, "version"])[1]) if zig else "not found",
        "zignal": "0.9.1 (source supplied through ZIGNAL_SRC; temporary Zig 0.17 compatibility copy made by patch_zignal.py)",
    }

    # C compiler
    cc = find_exe("CC", ["cc", "gcc", "clang"])
    out["C compiler"] = {
        "compiler": first_line(run_capture([cc, "--version"])[1]) if cc else "not found",
    }

    # libvips
    vips_ver = "unknown"
    vips = os.environ.get("VIPS")
    if vips:
        p = Path(vips)
        prefix = p if (p / "lib").is_dir() else p.parent
        pc = prefix / "lib" / "pkgconfig" / "vips.pc"
        if pc.is_file():
            for line in pc.read_text(errors="replace").splitlines():
                if line.startswith("Version:"):
                    vips_ver = line.split(":", 1)[1].strip()
                    break
        binp = prefix / "bin" / "vips"
        if binp.is_file():
            env = os.environ.copy()
            env["LD_LIBRARY_PATH"] = str(prefix / "lib") + (
                ":" + env["LD_LIBRARY_PATH"] if env.get("LD_LIBRARY_PATH") else ""
            )
            rc, t = run_capture([str(binp), "--version"], env=env)
            if rc == 0 and t:
                vips_ver = first_line(t)
                if vips_ver.startswith("vips-"):
                    vips_ver = vips_ver[len("vips-"):]
    if vips_ver == "unknown":
        pkg = find_exe("PKG_CONFIG", ["pkg-config"])
        if pkg:
            rc, t = run_capture([pkg, "--modversion", "vips"])
            if rc == 0 and t:
                vips_ver = first_line(t)
    out["libvips"] = {
        "version": vips_ver,
        "note": "used as external library through wrappers/c/vips_resize.c; LGPL, not vendored",
    }

    # Python / Pillow / zlib / libpng
    py = {
        "python": platform.python_version(),
        "implementation": platform.python_implementation(),
        "numpy": None,
        "pillow": None,
        "zlib_module": zlib.ZLIB_VERSION,
        "zlib_runtime": zlib.ZLIB_RUNTIME_VERSION,
    }
    try:
        import PIL
        import PIL.features
        py["pillow"] = PIL.__version__
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            PIL.features.pilinfo()
        for line in buf.getvalue().splitlines():
            if "ZLIB (PNG/ZIP)" in line:
                py["pillow_zlib_features"] = line.strip().lstrip("-").strip()
                break
    except Exception as e:
        py["pillow"] = f"unavailable: {e}"
    try:
        import numpy as np
        py["numpy"] = np.__version__
    except Exception:
        pass
    # libpng version from the shared library (ctypes) or pkg-config
    libpng_ver = None
    for libname in ("libpng16.so.16", "libpng16.so", "libpng.so"):
        try:
            lib = ctypes.CDLL(libname)
            v = int(lib.png_access_version_number())
            libpng_ver = f"{v // 10000}.{(v // 100) % 100}.{v % 100}"
            break
        except Exception:
            continue
    if not libpng_ver:
        pkg = find_exe("PKG_CONFIG", ["pkg-config"])
        if pkg:
            rc, t = run_capture([pkg, "--modversion", "libpng"])
            if rc == 0 and t:
                libpng_ver = first_line(t)
    py["libpng"] = libpng_ver or "unknown (libpng shared library not found)"
    out["Python / Pillow / zlib / libpng"] = py

    return out


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=str(ROOT / "results" / "compare" / "machine.md"))
    ap.add_argument("--work-dir", default=str(ROOT), help="directory whose filesystem type is reported")
    ap.add_argument("--build-info", default=str(ROOT / "results" / "compare" / "build_info.json"))
    args = ap.parse_args()

    scrub = make_scrubber()
    cpu = cpu_facts()
    caches = cache_facts()
    mem, swap = memory_facts()
    osi = os_facts()
    container, virt = virt_facts()
    fs = fs_facts(args.work_dir)
    load = os.getloadavg()
    versions = version_info(scrub)

    lines = []
    lines.append("# Benchmark machine and toolchain\n")
    lines.append(f"- Generated: {time.strftime('%Y-%m-%d %H:%M:%S')} (local time; host-identifying values scrubbed)")
    lines.append(f"- CPU: {cpu['model']}")
    cores = f"logical CPUs: {cpu['logical']}"
    if cpu["physical"]:
        cores += f"; physical cores: {cpu['physical']} (threads/core: {cpu['logical'] / cpu['physical']:.2f})"
    lines.append(f"- Cores/threads: {cores}")
    if cpu["flags"]:
        lines.append(f"- CPU SIMD flags present: {', '.join(cpu['flags'])}")
    lines.append(f"- Caches: {caches}")
    lines.append(f"- RAM: {mem}; swap: {swap}")
    lines.append(f"- OS: {osi['os']}; kernel: {osi['kernel']}; architecture: {osi['arch']}; libc: {osi['libc']}")
    lines.append(f"- Virtualization/container: {virt}; container: {container}")
    lines.append(f"- Work-directory filesystem: {fs}")
    lines.append(f"- Load average at generation: {load[0]:.2f} {load[1]:.2f} {load[2]:.2f}\n")
    lines.append("## Versions and flags\n")
    for group, data in versions.items():
        lines.append(f"### {group}\n")
        for k, v in data.items():
            if isinstance(v, dict):
                v = ", ".join(f"{kk}={vv}" for kk, vv in v.items())
            lines.append(f"- {k}: {v}")
        lines.append("")

    bi_path = Path(args.build_info)
    if bi_path.is_file():
        try:
            bi = json.loads(bi_path.read_text())
            bi = {k: v for k, v in bi.items() if k != "run"}
            bi = scrub_obj(scrub, bi)
            lines.append("## Wrapper build metadata recorded by run_compare.py\n")
            lines.append("```json")
            lines.append(json.dumps(bi, indent=2))
            lines.append("```\n")
        except Exception as e:
            lines.append(f"- Could not parse {bi_path.name}: {e}\n")
    else:
        lines.append("## Wrapper build metadata\n")
        lines.append("- build_info.json was not found next to this report; run run_compare.py to build the wrappers and record exact flags.\n")

    lines.append("## Notes\n")
    lines.append("- Tool locations were resolved from environment variables or PATH; environment variable values are not recorded. Only version strings and build flags are shown.")
    lines.append("- Hostname, usernames, home paths, network addresses, serials and machine IDs are never read or are scrubbed from all strings before writing. The filesystem mount point shown above, if any, is scrubbed by the same filter.")
    text = scrub("\n".join(lines) + "\n")
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text)
    print(f"wrote {out}", file=sys.stderr)


if __name__ == "__main__":
    main()
