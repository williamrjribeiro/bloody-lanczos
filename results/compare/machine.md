# benchmark machine and toolchain

The machine the cross-implementation benchmark ran on, scrubbed of anything that identifies it.

- Generated: 2026-12-25 20:54:45 (local time; host-identifying values scrubbed)
- CPU: Intel(R) Xeon(R) Processor
- Cores/threads: logical CPUs: 8; physical cores: 8 (threads/core: 1.00)
- CPU SIMD flags present: avx, avx2, fma, avx512f, avx512bw, avx512vl, amx_tile
- Caches: L1Data 48K, L1Instruction 32K, L2Unified 2048K, L3Unified 327680K
- RAM: 15.63 GiB (16002 MiB); swap: 0.00 GiB (0 MiB)
- OS: Debian GNU/Linux 13 (trixie); kernel: 6.12.113+; architecture: x86_64; libc: glibc 2.41
- Virtualization/container: virtualized (hypervisor CPU flag); container: none detected
- Work-directory filesystem: `ext4` (mount point /)
- Load average at generation: 0.73 1.05 1.08

## Versions and flags

### Blood

- binary_present: True
- binary_sha256: 44b5204ba749ac032baf141c96e029a911f444d3c3fab9f32d08664d19159ad0
- binary_bytes: 1117840
- cli_version: blood 0.0.21 (#ecd70744, store vintage #84dcf744)
- project_note: prebuilt bin/blood_lanczos (see top-level README/BENCH_METHOD: Blood 0.0.21 release, x86-64-v3 AVX2+FMA; not rebuilt by benchmark)

### Rust

- cargo: cargo 1.101.0 (6b5fa4792 2026-12-16)
- rustc: rustc 1.101.0 (4fe83d837 2026-12-22)
- rustc_details: commit-hash=4fe83d837d4fb63f0c49e9bf5c74ea07cb8ced25, host=x86_64-unknown-linux-gnu, release=1.101.0, LLVM version=23.1.8

### Zig

- zig: 0.17.1
- zignal: 0.9.1 (source supplied through ZIGNAL_SRC; temporary Zig 0.17 compatibility copy made by patch_zignal.py)

### C compiler

- compiler: cc (Debian 14.2.0-19) 14.2.0

### libvips

- version: 8.19.0
- note: used as external library through wrappers/c/vips_resize.c; LGPL, not vendored

### Python / Pillow / zlib / libpng

- python: 3.13.5
- implementation: CPython
- numpy: 2.5.5
- pillow: 13.0.0
- zlib_module: 1.3.1
- zlib_runtime: 1.3.1
- pillow_zlib_features: ZLIB (PNG/ZIP) support ok, loaded 1.3.1, compiled for zlib-ng 2.3.3
- libpng: 1.6.48

## Wrapper build metadata recorded by run_compare.py

```json
{
  "blood": {
    "version": "blood 0.0.21 (#ecd70744, store vintage #84dcf744)",
    "binary_sha256": "44b5204ba749ac032baf141c96e029a911f444d3c3fab9f32d08664d19159ad0",
    "build_flags": "prebuilt bin/blood_lanczos (release, x86-64-v3 AVX2+FMA per README); no rebuild"
  },
  "rust": {
    "cargo": "cargo 1.101.0 (6b5fa4792 2026-12-16)",
    "rustc": "rustc 1.101.0 (4fe83d837 2026-12-22)",
    "crates": {
      "fast_image_resize": "6.2.0 (features: rayon)",
      "image": "0.25.10 (default-features=false, features: png)",
      "pic-scale": "0.7.18 (default features incl. threading/novtb)",
      "png": "0.18.1 (via image)"
    },
    "build_flags": "cargo build --release --locked --bins (opt-level=3, lto=false, codegen-units=16)",
    "offline": true
  },
  "zig": {
    "zig": "0.17.1",
    "zignal": "0.9.1",
    "build_flags": "zig build-exe -O ReleaseFast --dep zignal -Mroot=src/main.zig -Mzignal=<zignal>/src/root.zig",
    "compat_patch": "temporary copy patched by wrappers/zig/patch_zignal.py for Zig 0.17.1 std API changes"
  },
  "c": {
    "compiler": "cc (Debian 14.2.0-19) 14.2.0",
    "libvips_build_flags": "cc -O2 vips_resize.c -L<VIPS>/lib -lvips (minimal ABI prototypes; vips_resize kernel LANCZOS3; vips_pngsave compression 6 filter none)",
    "link_libdir_present": true,
    "libvips_version": "8.19.0"
  },
  "python": {
    "python": "3.13.5",
    "pillow": "13.0.0",
    "numpy": "2.5.5"
  }
}
```

## Notes

- Tool locations were resolved from environment variables or PATH; environment variable values are not recorded. Only version strings and build flags are shown.
- Hostname, usernames, home paths, network addresses, serials and machine IDs are never read or are scrubbed from all strings before writing. The filesystem mount point shown above, if any, is scrubbed by the same filter.
