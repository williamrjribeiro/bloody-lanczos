# baseline Profile (Before Optimization — `master` at `b581f39`)

Where the time went before anyone tried to make it faster.

Measured on `opt-neon` branched from `b581f39`, 24 Dec 2026.
- Machine: Intel Xeon (Sapphire/Emerald Rapids class, family 6 model 207), 8 vCPUs (AVX2+FMA, x86-64-v3), 16 GiB RAM, no swap, Linux 6.12.113+.
- Compiler: Blood 0.0.21 (`#ecd70744`), release build (`blood build`), single-threaded.
- Method: 1 warm-up + 5 timed runs per case on copies under `results/tmp/prof/`, medians reported in ms.
- Baseline column (`base wall` + `base dec / rs / enc / wr`) is the unmodified `b581f39` binary with `BLOOD_LANCZOS_TIMING=1`.
- Sub-stage columns come from a temporary instrumented build replicating the exact `b581f39` code paths (`pngio.read`, `pngio.scan` + `check_output`, `pngio.decode`, `resize_rgba` sub-stages, `image.png.encode` filtering loop vs `image.png.compress_rows` + framing + `insert_after_ihdr`, and `pngio.write`).

## Whole-command and per-stage split (medians, ms)

| image | size | factor | output | base wall | read | scan | decode (incl. unfilter) | alloc+taps | premul | horiz | vert | unpremul | PNG filter | deflate+frame | write | encode path | out bytes |
|---|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|
| `icon_favicon16.png` | 16x16 | 2 | 32x32 | 1.38 | 0.01 | 0.00 | 0.02 | 0.03 | 0.00 | 0.00 | 0.00 | 0.00 | 0.01 | 0.24 | 0.12 | deflate L6 (RGBA) | 2,392 |
| `icon_favicon16.png` | 16x16 | 5 | 80x80 | 1.72 | 0.01 | 0.01 | 0.02 | 0.06 | 0.00 | 0.01 | 0.01 | 0.01 | 0.02 | 0.50 | 0.12 | deflate L6 (RGBA) | 8,804 |
| `icon_favicon16.png` | 16x16 | -2 | 8x8 | 0.94 | 0.01 | 0.01 | 0.02 | 0.01 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.02 | 0.14 | photo/tiny (RGBA) | 332 |
| `ui_tab_picker.png` | 844x390 | 2 | 1688x780 | 41.37 | 0.10 | 0.01 | 1.90 | 0.46 | 0.46 | 3.72 | 2.67 | 4.29 | 3.14 | 18.85 | 1.31 | deflate L6 (RGB) | 467,019 |
| `ui_tab_picker.png` | 844x390 | 4 | 3376x1560 | 142.92 | 0.13 | 0.01 | 1.95 | 0.83 | 0.52 | 7.68 | 9.71 | 17.44 | 14.44 | 83.21 | 3.10 | deflate L6 (RGB) | 1,529,428 |
| `ui_tab_picker.png` | 844x390 | 5 | 4220x1950 | 215.01 | 0.11 | 0.01 | 2.03 | 0.92 | 0.54 | 9.70 | 14.60 | 27.77 | 21.84 | 129.99 | 3.18 | deflate L6 (RGB) | 2,034,060 |
| `ui_tab_picker.png` | 844x390 | -2 | 422x195 | 9.38 | 0.11 | 0.02 | 2.22 | 0.27 | 0.65 | 2.39 | 0.53 | 0.29 | 0.14 | 2.58 | 0.30 | deflate L6 (RGB) | 58,133 |
| `diagram_sequence_dark.png` | 1568x1434 | 2 | 3136x2868 | 222.96 | 0.17 | 0.02 | 10.61 | 0.92 | 3.69 | 29.10 | 21.39 | 32.97 | 24.33 | 89.01 | 2.59 | deflate L6 (RGB) | 1,178,452 |
| `diagram_sequence_dark.png` | 1568x1434 | 4 | 6272x5736 | 613.74 | 0.17 | 0.01 | 10.11 | 1.74 | 3.66 | 51.68 | 64.69 | 117.73 | 95.75 | 242.98 | 5.91 | deflate L5 (RGB) | 3,469,260 |
| `diagram_sequence_dark.png` | 1568x1434 | 5 | 7840x7170 | 971.87 | 0.17 | 0.02 | 10.96 | 2.27 | 4.15 | 67.06 | 111.98 | 187.70 | 146.47 | 370.00 | 2.81 | deflate L5 (RGB) | 4,716,853 |
| `diagram_sequence_dark.png` | 1568x1434 | -2 | 784x717 | 41.79 | 0.17 | 0.01 | 10.75 | 0.48 | 3.21 | 11.84 | 2.42 | 1.90 | 0.97 | 7.25 | 0.42 | deflate L6 (RGB) | 150,259 |
| `oversize_c4_components.png` | 2970x5856 | -2 | 1485x2928 | 280.38 | 0.49 | 0.04 | 75.58 | 1.61 | 26.91 | 92.36 | 16.94 | 14.62 | 11.78 | 33.41 | 0.61 | deflate L5 (RGB) | 437,510 |
| `oversize_c4_components.png` | 2970x5856 | -4 | 743x1464 | 222.86 | 0.48 | 0.05 | 76.84 | 1.54 | 26.74 | 86.34 | 9.18 | 3.52 | 2.88 | 12.14 | 0.49 | deflate L6 (RGB) | 209,905 |
| `oversize_c4_components.png` | 2970x5856 | -5 | 594x1171 | 212.96 | 0.40 | 0.04 | 75.05 | 1.48 | 25.96 | 84.78 | 8.21 | 2.07 | 1.88 | 7.89 | 0.47 | deflate L6 (RGB) | 149,489 |

Note: `base wall` exceeds the sum of sub-stages by ~0.8–2 ms (process spawn/teardown) plus minor measurement overhead from per-row `now_ns()` calls inside the instrumented resampler. The unmodified baseline binary stage medians (`BLOOD_LANCZOS_TIMING=1`) matched closely:
- `ui_tab_picker x2`: decode 1.89, resample 12.23, encode 23.37, write 1.31 ms (wall 41.37 ms).
- `diagram_sequence_dark x4`: decode 9.63, resample 239.17, encode 356.40, write 8.20 ms (wall 613.74 ms).
- `oversize_c4_components /2`: decode 68.92, resample 159.62, encode 46.21, write 0.62 ms (wall 280.38 ms).

## Where the time goes (key findings)

1. **Upscales (`diagram_sequence_dark x4`: 613.7 ms; `ui_tab_picker x2`: 41.4 ms):**
   - **Deflate compression is #1 (40–60% of total):** `243 ms` on `diagram x4` (`deflate L5`), `370 ms` on `diagram x5`, `18.9 ms` on `ui x2` (`deflate L6`), `130 ms` on `ui x5` (`deflate L6`). Runs completely single-threaded in `image.png.encode` (`std.compress.deflate.deflate_zlib` / `deflate_zlib_level(..., 5)`).
   - **Unpremultiply is #2 (19–20% of total, ~50% of resample!):** `117.7 ms` on `diagram x4`, `187.7 ms` on `diagram x5`, `4.29 ms` on `ui x2`. Even on **100% opaque** RGB images, `unpremultiply_row` still extracts alpha lanes, divides `255.0 / a`, constructs vectors from scalar arrays, and faults in a huge RGBA output buffer (`144 MB` on `diagram x4`, `225 MB` on `diagram x5`).
   - **PNG row filtering is #3 (15–16% of total):** `95.8 ms` on `diagram x4`, `146.5 ms` on `diagram x5`. Allocates and zero-fills a `108 MB` (`x4`) / `169 MB` (`x5`) filtered raster buffer and scores all 5 PNG filters per row on 1 thread.
   - **Vertical + Horizontal passes (19% of total):** `64.7 + 51.7 ms` on `diagram x4`, single-threaded `f32x4` / `f32x8` with bounds checks in inner loops.

2. **Large downscales (`oversize_c4_components /2`: 280.4 ms; `/4`: 222.9 ms; `/5`: 213.0 ms):**
   - **Horizontal pass is #1 (33–40% of total):** `92.4 ms` on `/2`, `84.8 ms` on `/5` — 5,856 source rows filtered single-threaded with 13–31 taps per output pixel and unchecked-elision-blocking index math.
   - **PNG decode is #2 (27–35% of total):** `68.9–75.6 ms` on the 17.4 MP RGB8 input (`52.2 MB` raw scanlines, alternating Paeth/Up rows, expanded in-place to `69.6 MB` RGBA8). Once resample and encode are parallelized across 8 cores, decode becomes the dominant bottleneck on `/2`..`/5` unless also optimized.
   - **Premultiply is #3 (~10–12% of total):** `26.9 ms` — scalar per-pixel byte-to-float loop on 17.4 MP of an **opaque** image (`ct=2` RGB8, no `tRNS`).
   - **Encode (`filter` + `deflate`) is 16% on `/2` (`45.2 ms`)**, dropping to 5% on `/5` (`9.8 ms`).

3. **Tiny images (`icon_favicon16.png` 16×16):**
   - `0.94–1.72 ms` whole-process wall time, dominated by OS process startup (~0.8 ms) and tiny `deflate` (`0.02–0.50 ms`) + `write` (`0.12 ms`). Any threading must stay strictly bypassed below a work threshold so small images pay zero pool/synchronization overhead.

4. **File read, scan, and write:**
   - `read` (`0.01–0.49 ms`), `scan` (`0.00–0.05 ms`), and `write` (`0.12–8.2 ms`) are minor (<1.5% of total), though `scan` + `decode` currently checks CRCs twice on critical chunks.
