# Round 3 Scaling Optimization Ledger (`opt-scale` vs `master` `9efd16e`)

## Methodology & Measurement Notes

- **Goal:** Faster scaling step (`resample_ms`) first, whole-command wall time (`wall_ms`) second. File size is recorded but does not decide keep/revert.
- **Protocol:** Every candidate idea is committed individually (never bundled), built with the default release build (`blood build`, `--opt 3`, `--lto off`, `x86-64-v3`, zero `unsafe`), and measured against its **direct parent** in alternating order (`A, B, B, A, ...`, 7 or 9 timed rounds after 1 untimed warm-up per binary) on copies of all 13 benchmark cases, on both `BLOOD_THREADS=1` (1T) and `BLOOD_THREADS=8` (8T).
- **How `resample_ms` is computed (`BLOOD_LANCZOS_TIMING=1`):**
  - **Non-fused path** (translucent `logo_eof_softalpha.png` and `< 32 KiB` `icon_favicon16.png`, `src/pngenc.blood:1564-1570`): exact wall time `t1 - t0` of `resize_rgba_par`.
  - **Fused opaque path** (`ui_tab_picker.png`, `diagram_sequence_dark.png`, `oversize_c4_components.png`, `src/pngenc.blood:1538-1553`): each stripe measures total stripe wall time `t1 - t0` and filter+Adler+DEFLATE time `enc_ns` around each `on_row` callback and final flush, computing `s.rs_ns = (t1 - t0) - s.enc_ns`; across all stripes `resample_ns = (par_wall * sum(s.rs_ns)) / sum(s.rs_ns + s.enc_ns)` is an attributed share of parallel fused stripe time, so full process `wall_ms` is tracked alongside it.
- **Whole-command time & Peak RSS:** Full process wall time and `ru_maxrss` (MiB, launcher floor ~`5.5 MiB`) measured via a minimal `python3 -I -S` `fork/execv/wait4` launcher (`scripts/bench_opt2.py`).
- **Compiler settings (measured by supervisor, not committed):** Default build = release, `--opt 3`, `--lto off`, `x86-64-v3`. `--opt 1/2/s` and `--lto thin/full`: no measurable effect beyond noise; `--opt z`: ~+5% slower whole command; `BLOOD_CPU=generic`/`x86-64-v2`: ~17–25× slower scaling (no AVX2); `BLOOD_CPU=x86-64-v4`/`native`: ~3–6% faster scaling via AVX-512 (not portable to x86-64-v3 default); PGO unavailable (`libclang_rt.profile.a` missing). Default build settings were not changed.
- **A/A noise baseline (`9efd16e` vs `9efd16e`, 9 alternating rounds):** Non-tiny 11-case sum `1T rs: +1.93%`, `1T wall: +1.48%`, `8T rs: -1.62%`, `8T wall: -0.60%`. Individual large cases (`>= 5 ms`) show `±1–5%` noise (up to `±12%` on `< 2 ms` 8T cases and `±25%` on `< 0.1 ms` icons). Changes within noise are classified as **no measurable effect** and reverted.

## Summary Ledger (One Row Per Change, Measured Against Direct Parent)

| Commit | Parent | Revert | Category | Idea | Source | 1T rs sum (ms) | 1T wall sum (ms) | 8T rs sum (ms) | 8T wall sum (ms) | Pixel diffs | Status |
|---|---|---|---|---|---|---:|---:|---:|---:|---:|---|
| `9efd16e (A/A)` | `9efd16e` | — | A/A noise baseline | A/A baseline noise measurement (same 9efd16e binary twice, 9 alternating rounds) | baseline 9efd16e | 307.24→313.16 (+1.9%) | 1204.0→1221.8 (+1.5%) | 64.18→63.14 (-1.6%) | 414.3→411.8 (-0.6%) | 0 | **baseline (A/A noise)** |
| `1d7eca9` | `9efd16e` | — | prep (harness) | Add alternating A/B benchmark harness scripts/bench_opt2.py (no expected speed effect) | own idea (adapted from scripts/bench_blood.py) | n/a | n/a | n/a | n/a | 0 | **kept (prep, no expected speed effect)** |
| `b18728d` | `1d7eca9` | — | scaling (vertical) | Vertical pass: pre-sliced 6-tap/4-tap/1-tap L1-tiled accumulation for n != 6 | stb_image_resize2.h (https://github.com/nothings/stb/blob/master/deprecated/stb_image_resize2.h) & zimg (https://github.com/sekrit-twc/zimg/blob/master/src/zimg/resize/x86/resize_impl_avx2.cpp) | 291.70→293.60 (+0.7%) | 1142.2→1156.0 (+1.2%) | 59.41→59.58 (+0.3%) | 389.6→392.4 (+0.7%) | 0 | **kept** |
| `ad0fee8` | `b18728d` | `fe3af9b` | scaling (vertical) | Vertical pass: hoist opaque check out of vert_emit_6 inner loop | own idea (from vert_emit_6 assembly) | 288.93→325.95 (+12.8%) | 1150.9→1206.7 (+4.8%) | 59.03→62.91 (+6.6%) | 398.0→393.5 (-1.1%) | 0 | **reverted** |
| `32315d3` | `fe3af9b` | `5a799f2` | scaling (vertical) | Vertical pass: separate vert_emit_6_opaque kernel | own idea (from vert_emit_6 assembly) | 320.89→333.13 (+3.8%) | 1257.3→1254.9 (-0.2%) | 60.31→63.98 (+6.1%) | 406.1→411.0 (+1.2%) | 0 | **reverted** |
| `9af7f3c` | `5a799f2` | — | scaling (horizontal) | Horizontal pass: specialize np == 6, put np == 3 first, hoist count/po bounds checks in filter_4rows_f32x8 | stb_image_resize2.h (https://github.com/nothings/stb/blob/master/deprecated/stb_image_resize2.h) & pillow-simd (https://github.com/uploadcare/pillow-simd/blob/simd/master/src/libImaging/ResampleSIMDHorizontalConv.c) | 290.47→288.89 (-0.5%) | 1155.9→1157.9 (+0.2%) | 58.27→57.80 (-0.8%) | 389.7→391.1 (+0.4%) | 0 | **kept** |
| `173160d` | `9af7f3c` | `79a4bea` | scaling (vertical) | Vertical pass: 2-row fused vert_emit_6_2rows_opaque for shared 6-tap windows | own idea (L2 ring reuse across consecutive upscale rows) | 282.90→300.75 (+6.3%) | 1144.3→1170.8 (+2.3%) | 56.88→60.24 (+5.9%) | 387.9→390.5 (+0.7%) | 0 | **reverted** |
| `c973c0d` | `79a4bea` | `b9bdc29` | scaling (horizontal) | Horizontal pass: 8-row batched filter_8rows_f32x8 (all scales) | zimg (https://github.com/sekrit-twc/zimg/blob/master/src/zimg/resize/x86/resize_impl_avx2.cpp) & Blood pkg/image/resample/h8.blood | 277.71→281.30 (+1.3%) | 1130.9→1138.6 (+0.7%) | 55.40→55.69 (+0.5%) | 379.6→377.2 (-0.6%) | 0 | **reverted** |
| `2d8476d` | `b9bdc29` | — | scaling (horizontal) | Horizontal pass: 8-row batched filter_8rows_f32x8 gated to downscales (ow < iw) + stripe max_sy cap | zimg (https://github.com/sekrit-twc/zimg/blob/master/src/zimg/resize/x86/resize_impl_avx2.cpp) & Blood pkg/image/resample/h8.blood | 289.99→276.01 (-4.8%) | 1162.4→1131.6 (-2.6%) | 53.68→52.86 (-1.5%) | 379.8→379.5 (-0.1%) | 0 | **kept** |
| `dd5ee03` | `2d8476d` | `cdd637d` | scaling (ring layout) | Ring buffer: pad ring row pitch by 192 B when stride is a multiple of 1024 B | stb_image_resize2.h (https://github.com/nothings/stb/blob/master/deprecated/stb_image_resize2.h) | 266.58→282.13 (+5.8%) | 1111.0→1149.4 (+3.5%) | 57.64→55.31 (-4.0%) | 387.9→390.0 (+0.5%) | 0 | **reverted** |
| `dba3b43` | `cdd637d` | `d933656` | scaling (taps) | Taps: trim exact-zero leading and trailing weights in lanczos3_taps | fast_image_resize (https://github.com/Cykooz/fast_image_resize/blob/main/src/convolution/mod.rs) & stb_image_resize2.h | 275.59→271.18 (-1.6%) | 1122.2→1096.9 (-2.2%) | 56.10→57.09 (+1.8%) | 388.0→389.3 (+0.3%) | 0 | **no measurable effect (reverted)** |
| `84060d8` | `d933656` | `fd06ec3` | scaling (vertical) | Vertical pass: dual independent accumulators in vert_emit_6 and vert_acc6_tile | zimg (https://github.com/sekrit-twc/zimg/blob/master/src/zimg/resize/x86/resize_impl_avx2.cpp) | 269.34→273.92 (+1.7%) | 1113.0→1124.2 (+1.0%) | 56.58→55.33 (-2.2%) | 389.4→384.9 (-1.2%) | 2276 | **no measurable effect (reverted)** |
| `e9f781d` | `fd06ec3` | — | scaling (vertical/emit) | Vertical/emit pass: round-to-nearest-even (clamp(v, 0, 255) + BIAS) on opaque SIMD emit | own idea (from vert_emit_6 assembly) | 265.06→240.35 (-9.3%) | 1088.3→1066.7 (-2.0%) | 52.07→49.75 (-4.5%) | 367.7→360.6 (-1.9%) | 7637 | **kept** |
| `47cbd09` | `e9f781d` | `7dea8a3` | scaling (emit) | Vertical/emit pass: pack 8 pixels in one 32-byte store_low_bytes32 (u8x32.swizzle + vpermd) | own idea (from vert_emit_6 assembly) | 244.53→240.95 (-1.5%) | 1074.0→1063.5 (-1.0%) | 47.60→47.23 (-0.8%) | 358.2→356.6 (-0.5%) | 0 | **no measurable effect (reverted)** |
| `9035f11` | `7dea8a3` | `1dc7ed2` | scaling (staging) | Staging: 2x-unrolled pre-sliced widen_rgb_row_simd without alpha_ff OR | own idea (from widen_rgb_row_simd assembly) | 238.29→242.20 (+1.6%) | 1047.3→1052.2 (+0.5%) | 46.64→47.57 (+2.0%) | 353.4→352.7 (-0.2%) | 0 | **reverted** |
| `9def5cd` | `1dc7ed2` | `83b45f0` | scaling (emit) | Emit pass: drop redundant & 255 masks in store_low_bytes | own idea (from store_low_bytes assembly) | 234.20→232.24 (-0.8%) | 1038.4→1043.5 (+0.5%) | 47.63→47.75 (+0.2%) | 344.8→349.9 (+1.5%) | 0 | **no measurable effect (reverted)** |
| `4671ee9` | `83b45f0` | `c3d7db4` | scaling + PNG stripe parallelism | Parallelism: size fused stripes in run_fused_plan by max(output_rgb, input_rgb) bytes | avir/lancir (https://github.com/avaneev/avir/blob/master/lancir.h, ~L600-830) | 235.59→237.66 (+0.9%) | 1049.6→1042.1 (-0.7%) | 44.63→45.30 (+1.5%) | 338.6→339.8 (+0.4%) | 0 | **reverted** |
| `db2661c` | `c3d7db4` | `72bf102` | scaling (vertical) | Vertical pass: fuse final 6-tap tile block into emit_8px_f32 (vert_acc6_emit_tile) | own idea (fusing last vertical tile pass with emit) | 233.68→230.99 (-1.1%) | 1029.0→1027.8 (-0.1%) | 48.39→48.08 (-0.6%) | 359.5→364.3 (+1.3%) | 0 | **no measurable effect (reverted)** |
| `72bf102 vs 9efd16e` | `9efd16e` | — | cumulative summary | Cumulative end-to-end: Final HEAD (72bf102) vs Baseline (9efd16e), 9 alternating rounds | 4 kept scaling commits (b18728d, 9af7f3c, 2d8476d, e9f781d) | 270.86→236.70 (-12.6%) | 1092.9→1038.7 (-5.0%) | 49.55→44.68 (-9.8%) | 353.9→347.5 (-1.8%) | 7637 | **cumulative final** |

## Per-Image Measurements

Full machine-readable per-image columns for every change are in `results/opt2/changes.csv`. Key per-image tables (A/A noise, each kept change vs direct parent, and final HEAD vs baseline `9efd16e`) follow below.

### 9efd16e (A/A): A/A baseline noise measurement (same 9efd16e binary twice, 9 alternating rounds)
- **Commit:** `9efd16e (A/A)` (parent `9efd16e`) | **Status:** baseline (A/A noise) | **Rounds:** 9 alternating | **1T==8T identical:** True | **Total pixel diffs:** 0
- **Notes:** Sets noise floor: non-tiny sum +1.93% 1T rs / +1.48% 1T wall / -1.62% 8T rs / -0.60% 8T wall; individual large cases typically +-1-5% (up to +-12% on <2 ms 8T cases, +-25% on <0.1 ms icons).

| Image & Factor | 1T rs before→after (ms) | 1T wall before→after (ms) | 8T rs before→after (ms) | 8T wall before→after (ms) | Peak RSS 1T/8T (MiB) | File size before→after (B) | Pixel diffs |
|---|---:|---:|---:|---:|---:|---:|---:|
| `icon_favicon16.png 2` | 0.05→0.05 (-8.0%) | 2.5→2.5 (+1.0%) | 0.04→0.04 (-7.0%) | 2.2→2.1 (-0.2%) | 5.5 / 5.5 | 2,392→2,392 | 0 |
| `icon_favicon16.png 5` | 0.08→0.10 (+25.6%) | 2.5→2.8 (+11.5%) | 0.07→0.08 (+5.3%) | 2.5→2.5 (+1.4%) | 5.6 / 5.5 | 8,804→8,804 | 0 |
| `ui_tab_picker.png 2` | 3.37→3.30 (-2.0%) | 32.8→32.4 (-1.1%) | 1.32→1.19 (-9.9%) | 13.4→13.7 (+1.8%) | 5.6 / 11.9 | 486,544→486,544 | 0 |
| `ui_tab_picker.png 4` | 10.02→9.98 (-0.3%) | 110.2→110.6 (+0.3%) | 2.17→2.05 (-5.5%) | 27.4→26.9 (-2.0%) | 9.0 / 19.5 | 1,604,669→1,604,669 | 0 |
| `ui_tab_picker.png 5` | 14.14→14.28 (+0.9%) | 144.3→144.9 (+0.5%) | 2.95→3.10 (+4.8%) | 35.6→34.9 (-2.2%) | 10.5 / 22.4 | 2,167,530→2,167,530 | 0 |
| `ui_tab_picker.png -2` | 0.95→0.92 (-2.7%) | 7.8→7.4 (-4.5%) | 0.92→0.96 (+4.3%) | 7.8→7.8 (-0.1%) | 5.5 / 5.5 | 57,723→57,723 | 0 |
| `diagram_sequence_dark.png 2` | 19.81→23.47 (+18.4%) | 72.9→82.0 (+12.5%) | 4.95→5.09 (+2.8%) | 29.6→29.6 (+0.2%) | 13.6 / 25.7 | 1,183,177→1,183,177 | 0 |
| `diagram_sequence_dark.png 4` | 68.07→69.52 (+2.1%) | 239.0→240.1 (+0.5%) | 11.92→12.43 (+4.2%) | 59.6→59.9 (+0.5%) | 21.4 / 37.4 | 3,439,400→3,439,400 | 0 |
| `diagram_sequence_dark.png 5` | 99.70→101.35 (+1.6%) | 352.0→358.4 (+1.8%) | 17.84→17.08 (-4.3%) | 82.3→80.7 (-2.0%) | 26.5 / 43.6 | 4,704,069→4,704,069 | 0 |
| `diagram_sequence_dark.png -2` | 6.22→5.92 (-4.9%) | 20.7→19.5 (-5.8%) | 2.11→1.86 (-12.1%) | 15.0→14.3 (-4.6%) | 10.7 / 15.8 | 150,264→150,264 | 0 |
| `logo_eof_softalpha.png 2` | 1.79→1.67 (-6.4%) | 13.9→13.6 (-2.1%) | 1.93→1.70 (-11.9%) | 9.3→8.9 (-4.6%) | 5.6 / 8.6 | 220,744→220,744 | 0 |
| `oversize_c4_components.png -2` | 46.39→47.23 (+1.8%) | 114.7→117.5 (+2.5%) | 11.00→10.96 (-0.4%) | 69.1→71.9 (+4.1%) | 56.0 / 65.8 | 451,697→451,697 | 0 |
| `oversize_c4_components.png -5` | 36.78→35.52 (-3.4%) | 95.9→95.5 (-0.4%) | 7.05→6.73 (-4.5%) | 65.0→63.2 (-2.7%) | 55.0 / 62.1 | 151,400→151,400 | 0 |
| **Non-tiny sum (11 cases)** | **307.24→313.16 (+1.9%)** | **1204.0→1221.8 (+1.5%)** | **64.18→63.14 (-1.6%)** | **414.3→411.8 (-0.6%)** | — | — | **0** |

### b18728d: Vertical pass: pre-sliced 6-tap/4-tap/1-tap L1-tiled accumulation for n != 6
- **Commit:** `b18728d` (parent `1d7eca9`) | **Status:** kept | **Rounds:** 7 alternating | **1T==8T identical:** True | **Total pixel diffs:** 0
- **Notes:** Eliminated 5 bounds/overflow checks per tap in generic vertical loop; all 4 downscales improved on both 1T and 8T (8/8 negative; 8T downscale sum 20.45->19.18 ms -6.2%, 1T downscale sum 84.84->83.34 ms -1.8%); 0 pixel diffs.

| Image & Factor | 1T rs before→after (ms) | 1T wall before→after (ms) | 8T rs before→after (ms) | 8T wall before→after (ms) | Peak RSS 1T/8T (MiB) | File size before→after (B) | Pixel diffs |
|---|---:|---:|---:|---:|---:|---:|---:|
| `icon_favicon16.png 2` | 0.04→0.04 (+18.4%) | 2.1→2.2 (+7.3%) | 0.04→0.04 (-2.4%) | 2.3→2.3 (-0.5%) | 5.5 / 5.6 | 2,392→2,392 | 0 |
| `icon_favicon16.png 5` | 0.09→0.08 (-3.5%) | 2.6→2.4 (-8.4%) | 0.08→0.09 (+11.4%) | 2.4→2.7 (+14.1%) | 5.6 / 5.6 | 8,804→8,804 | 0 |
| `ui_tab_picker.png 2` | 3.07→3.06 (-0.3%) | 31.0→30.8 (-0.8%) | 1.06→1.17 (+10.0%) | 12.8→12.4 (-2.9%) | 5.6 / 12.1 | 486,544→486,544 | 0 |
| `ui_tab_picker.png 4` | 9.40→9.68 (+3.0%) | 105.6→108.3 (+2.6%) | 2.42→2.42 (+0.2%) | 29.5→29.1 (-1.1%) | 9.0 / 19.6 | 1,604,669→1,604,669 | 0 |
| `ui_tab_picker.png 5` | 13.87→13.64 (-1.7%) | 142.5→141.2 (-0.9%) | 2.77→2.92 (+5.3%) | 33.6→35.0 (+4.0%) | 10.5 / 22.2 | 2,167,530→2,167,530 | 0 |
| `ui_tab_picker.png -2` | 0.86→0.83 (-3.4%) | 7.3→7.4 (+1.4%) | 0.86→0.76 (-11.8%) | 7.3→7.0 (-3.4%) | 5.5 / 5.6 | 57,723→57,723 | 0 |
| `diagram_sequence_dark.png 2` | 19.67→21.80 (+10.8%) | 70.1→77.2 (+10.2%) | 4.86→5.12 (+5.5%) | 28.5→28.0 (-1.9%) | 13.6 / 25.5 | 1,183,177→1,183,177 | 0 |
| `diagram_sequence_dark.png 4` | 64.15→63.13 (-1.6%) | 226.5→223.8 (-1.2%) | 10.36→10.55 (+1.8%) | 53.6→53.6 (-0.1%) | 21.4 / 37.4 | 3,439,400→3,439,400 | 0 |
| `diagram_sequence_dark.png 5` | 94.97→97.10 (+2.2%) | 332.1→338.3 (+1.9%) | 15.90→16.76 (+5.4%) | 75.7→78.9 (+4.2%) | 26.5 / 43.6 | 4,704,069→4,704,069 | 0 |
| `diagram_sequence_dark.png -2` | 5.72→5.42 (-5.3%) | 19.0→19.0 (+0.3%) | 2.27→2.03 (-10.3%) | 15.6→14.4 (-7.5%) | 10.7 / 15.8 | 150,264→150,264 | 0 |
| `logo_eof_softalpha.png 2` | 1.72→1.83 (+6.4%) | 13.6→13.7 (+1.1%) | 1.61→1.46 (-9.1%) | 7.9→8.4 (+6.3%) | 5.6 / 8.6 | 220,744→220,744 | 0 |
| `oversize_c4_components.png -2` | 44.61→44.48 (-0.3%) | 108.4→109.4 (+0.9%) | 8.80→8.59 (-2.4%) | 63.7→65.3 (+2.6%) | 55.9 / 65.7 | 451,697→451,697 | 0 |
| `oversize_c4_components.png -5` | 33.65→32.61 (-3.1%) | 86.2→87.0 (+0.9%) | 8.52→7.80 (-8.4%) | 61.5→60.3 (-2.0%) | 55.1 / 62.2 | 151,400→151,400 | 0 |
| **Non-tiny sum (11 cases)** | **291.70→293.60 (+0.7%)** | **1142.2→1156.0 (+1.2%)** | **59.41→59.58 (+0.3%)** | **389.6→392.4 (+0.7%)** | — | — | **0** |

### ad0fee8: Vertical pass: hoist opaque check out of vert_emit_6 inner loop
- **Commit:** `ad0fee8` (parent `b18728d`) | **Status:** reverted | **Rounds:** 7 alternating | **1T==8T identical:** True | **Total pixel diffs:** 0
- **Notes:** Regressed opaque upscales (diagram x5 1T +29.0%, ui x5 +17.6%, non-tiny sum 1T +12.8% / 8T +6.6%) due to larger function body / register pressure; reverted in fe3af9b.

| Image & Factor | 1T rs before→after (ms) | 1T wall before→after (ms) | 8T rs before→after (ms) | 8T wall before→after (ms) | Peak RSS 1T/8T (MiB) | File size before→after (B) | Pixel diffs |
|---|---:|---:|---:|---:|---:|---:|---:|
| `icon_favicon16.png 2` | 0.05→0.04 (-4.3%) | 2.5→2.4 (-0.6%) | 0.04→0.05 (+11.4%) | 2.3→2.3 (+1.6%) | 5.5 / 5.5 | 2,392→2,392 | 0 |
| `icon_favicon16.png 5` | 0.08→0.08 (+2.5%) | 2.6→2.6 (-0.6%) | 0.08→0.10 (+17.3%) | 2.5→2.6 (+6.1%) | 5.6 / 5.6 | 8,804→8,804 | 0 |
| `ui_tab_picker.png 2` | 3.03→3.30 (+8.7%) | 30.4→30.8 (+1.5%) | 1.07→1.27 (+19.5%) | 12.5→12.7 (+1.4%) | 5.6 / 12.0 | 486,544→486,544 | 0 |
| `ui_tab_picker.png 4` | 9.83→10.15 (+3.3%) | 106.3→106.3 (+0.1%) | 2.03→2.22 (+9.0%) | 26.8→27.2 (+1.3%) | 9.0 / 19.7 | 1,604,669→1,604,669 | 0 |
| `ui_tab_picker.png 5` | 13.86→16.30 (+17.6%) | 141.9→147.5 (+4.0%) | 2.79→3.02 (+8.0%) | 34.4→34.8 (+1.2%) | 10.5 / 22.4 | 2,167,530→2,167,530 | 0 |
| `ui_tab_picker.png -2` | 0.78→0.76 (-3.1%) | 7.2→7.0 (-2.0%) | 0.79→0.80 (+0.2%) | 7.0→7.2 (+2.9%) | 5.5 / 5.5 | 57,723→57,723 | 0 |
| `diagram_sequence_dark.png 2` | 19.98→21.07 (+5.4%) | 71.3→71.9 (+0.8%) | 4.38→4.09 (-6.6%) | 27.4→25.2 (-8.2%) | 13.6 / 25.6 | 1,183,177→1,183,177 | 0 |
| `diagram_sequence_dark.png 4` | 63.11→68.60 (+8.7%) | 225.9→231.4 (+2.5%) | 10.81→11.62 (+7.5%) | 56.4→55.8 (-1.0%) | 21.3 / 37.4 | 3,439,400→3,439,400 | 0 |
| `diagram_sequence_dark.png 5` | 94.60→122.06 (+29.0%) | 333.6→381.1 (+14.2%) | 19.09→21.08 (+10.4%) | 87.9→86.1 (-2.1%) | 26.5 / 43.6 | 4,704,069→4,704,069 | 0 |
| `diagram_sequence_dark.png -2` | 6.01→5.69 (-5.3%) | 20.4→19.9 (-2.5%) | 2.22→2.01 (-9.4%) | 17.1→16.4 (-3.8%) | 10.7 / 15.8 | 150,264→150,264 | 0 |
| `logo_eof_softalpha.png 2` | 2.01→1.76 (-12.4%) | 15.2→13.8 (-8.8%) | 1.73→1.59 (-7.9%) | 8.3→8.4 (+1.4%) | 5.6 / 8.3 | 220,744→220,744 | 0 |
| `oversize_c4_components.png -2` | 45.18→45.15 (-0.1%) | 112.9→112.7 (-0.1%) | 8.44→9.09 (+7.6%) | 66.1→65.4 (-1.1%) | 55.9 / 65.8 | 451,697→451,697 | 0 |
| `oversize_c4_components.png -5` | 30.54→31.12 (+1.9%) | 85.9→84.0 (-2.2%) | 5.68→6.13 (+7.9%) | 54.0→54.3 (+0.4%) | 55.1 / 62.2 | 151,400→151,400 | 0 |
| **Non-tiny sum (11 cases)** | **288.93→325.95 (+12.8%)** | **1150.9→1206.7 (+4.8%)** | **59.03→62.91 (+6.6%)** | **398.0→393.5 (-1.1%)** | — | — | **0** |

### 32315d3: Vertical pass: separate vert_emit_6_opaque kernel
- **Commit:** `32315d3` (parent `fe3af9b`) | **Status:** reverted | **Rounds:** 7 alternating | **1T==8T identical:** True | **Total pixel diffs:** 0
- **Notes:** Removing the opaque branch let LLVM serialize a0..a3 sequentially instead of interleaving 4 independent FMA chains (non-tiny sum 1T +3.8% / 8T +6.1%); reverted in 5a799f2.

| Image & Factor | 1T rs before→after (ms) | 1T wall before→after (ms) | 8T rs before→after (ms) | 8T wall before→after (ms) | Peak RSS 1T/8T (MiB) | File size before→after (B) | Pixel diffs |
|---|---:|---:|---:|---:|---:|---:|---:|
| `icon_favicon16.png 2` | 0.06→0.04 (-23.2%) | 2.4→2.2 (-8.9%) | 0.04→0.04 (-7.0%) | 2.1→2.0 (-3.9%) | 5.5 / 5.6 | 2,392→2,392 | 0 |
| `icon_favicon16.png 5` | 0.08→0.09 (+8.9%) | 2.4→2.4 (-2.7%) | 0.09→0.10 (+14.1%) | 2.7→2.7 (+2.8%) | 5.5 / 5.6 | 8,804→8,804 | 0 |
| `ui_tab_picker.png 2` | 3.44→3.40 (-1.4%) | 32.6→30.8 (-5.7%) | 1.33→1.26 (-5.2%) | 13.9→13.0 (-6.2%) | 5.6 / 12.0 | 486,544→486,544 | 0 |
| `ui_tab_picker.png 4` | 11.57→13.69 (+18.4%) | 119.2→124.9 (+4.7%) | 2.62→2.55 (-2.8%) | 30.8→28.9 (-6.3%) | 9.0 / 19.7 | 1,604,669→1,604,669 | 0 |
| `ui_tab_picker.png 5` | 16.01→16.09 (+0.5%) | 158.2→148.7 (-6.0%) | 3.05→3.41 (+11.9%) | 35.1→38.9 (+10.8%) | 10.5 / 22.3 | 2,167,530→2,167,530 | 0 |
| `ui_tab_picker.png -2` | 0.88→0.90 (+2.0%) | 7.6→8.0 (+4.9%) | 0.90→1.13 (+25.7%) | 7.7→9.2 (+19.3%) | 5.5 / 5.6 | 57,723→57,723 | 0 |
| `diagram_sequence_dark.png 2` | 23.50→24.14 (+2.7%) | 81.6→82.9 (+1.6%) | 5.71→5.24 (-8.3%) | 30.8→30.6 (-0.7%) | 13.6 / 25.4 | 1,183,177→1,183,177 | 0 |
| `diagram_sequence_dark.png 4` | 75.58→77.79 (+2.9%) | 261.1→260.0 (-0.4%) | 13.24→14.22 (+7.3%) | 63.9→67.8 (+6.2%) | 21.4 / 37.4 | 3,439,400→3,439,400 | 0 |
| `diagram_sequence_dark.png 5` | 103.46→111.51 (+7.8%) | 357.4→370.0 (+3.5%) | 16.19→18.96 (+17.2%) | 79.1→84.5 (+6.8%) | 26.5 / 43.6 | 4,704,069→4,704,069 | 0 |
| `diagram_sequence_dark.png -2` | 5.22→5.26 (+0.8%) | 17.8→17.5 (-1.5%) | 2.05→1.83 (-10.6%) | 16.1→14.5 (-9.6%) | 10.8 / 15.9 | 150,264→150,264 | 0 |
| `logo_eof_softalpha.png 2` | 1.89→1.55 (-17.9%) | 14.3→12.8 (-10.5%) | 1.60→1.57 (-1.7%) | 8.4→7.9 (-6.4%) | 5.7 / 8.7 | 220,744→220,744 | 0 |
| `oversize_c4_components.png -2` | 49.51→47.36 (-4.3%) | 123.7→117.4 (-5.1%) | 7.33→7.46 (+1.9%) | 61.9→59.9 (-3.2%) | 55.9 / 65.8 | 451,697→451,697 | 0 |
| `oversize_c4_components.png -5` | 29.83→31.43 (+5.4%) | 83.7→82.0 (-2.1%) | 6.29→6.34 (+0.8%) | 58.5→55.8 (-4.5%) | 55.1 / 62.2 | 151,400→151,400 | 0 |
| **Non-tiny sum (11 cases)** | **320.89→333.13 (+3.8%)** | **1257.3→1254.9 (-0.2%)** | **60.31→63.98 (+6.1%)** | **406.1→411.0 (+1.2%)** | — | — | **0** |

### 9af7f3c: Horizontal pass: specialize np == 6, put np == 3 first, hoist count/po bounds checks in filter_4rows_f32x8
- **Commit:** `9af7f3c` (parent `5a799f2`) | **Status:** kept | **Rounds:** 7 alternating | **1T==8T identical:** True | **Total pixel diffs:** 0
- **Notes:** All 3 -2 downscales faster on 1T & 8T (6/6 negative; -2 sum 1T -3.9%, 8T -6.6%; oversize -2 1T -4.0% / 8T -7.5%); 0 pixel diffs.

| Image & Factor | 1T rs before→after (ms) | 1T wall before→after (ms) | 8T rs before→after (ms) | 8T wall before→after (ms) | Peak RSS 1T/8T (MiB) | File size before→after (B) | Pixel diffs |
|---|---:|---:|---:|---:|---:|---:|---:|
| `icon_favicon16.png 2` | 0.05→0.04 (-2.2%) | 2.5→2.3 (-8.4%) | 0.05→0.05 (+15.2%) | 2.3→2.4 (+3.4%) | 5.6 / 5.5 | 2,392→2,392 | 0 |
| `icon_favicon16.png 5` | 0.10→0.09 (-6.0%) | 2.8→2.5 (-10.8%) | 0.08→0.09 (+16.1%) | 2.6→2.4 (-9.8%) | 5.5 / 5.5 | 8,804→8,804 | 0 |
| `ui_tab_picker.png 2` | 3.23→3.10 (-4.0%) | 31.0→31.0 (-0.1%) | 1.23→1.17 (-4.8%) | 12.9→12.3 (-4.8%) | 5.6 / 12.0 | 486,544→486,544 | 0 |
| `ui_tab_picker.png 4` | 9.21→8.97 (-2.6%) | 103.8→103.6 (-0.2%) | 2.37→2.34 (-1.3%) | 30.4→29.1 (-4.0%) | 9.0 / 19.7 | 1,604,669→1,604,669 | 0 |
| `ui_tab_picker.png 5` | 13.86→14.91 (+7.5%) | 140.8→148.1 (+5.2%) | 3.39→2.99 (-11.7%) | 37.8→37.8 (-0.1%) | 10.5 / 22.3 | 2,167,530→2,167,530 | 0 |
| `ui_tab_picker.png -2` | 0.79→0.73 (-7.9%) | 6.8→7.1 (+3.5%) | 0.83→0.80 (-4.2%) | 7.4→7.5 (+1.1%) | 5.6 / 5.5 | 57,723→57,723 | 0 |
| `diagram_sequence_dark.png 2` | 19.92→19.45 (-2.4%) | 71.5→71.2 (-0.4%) | 4.81→4.73 (-1.6%) | 27.7→27.5 (-0.6%) | 13.6 / 25.5 | 1,183,177→1,183,177 | 0 |
| `diagram_sequence_dark.png 4` | 68.48→69.33 (+1.2%) | 239.2→240.6 (+0.6%) | 11.24→11.74 (+4.5%) | 57.1→59.2 (+3.7%) | 21.2 / 37.4 | 3,439,400→3,439,400 | 0 |
| `diagram_sequence_dark.png 5` | 100.23→98.85 (-1.4%) | 350.9→343.1 (-2.2%) | 16.58→17.11 (+3.2%) | 79.1→79.5 (+0.6%) | 26.4 / 43.6 | 4,704,069→4,704,069 | 0 |
| `diagram_sequence_dark.png -2` | 4.94→4.82 (-2.3%) | 17.4→17.1 (-2.0%) | 1.84→1.77 (-3.9%) | 13.2→13.3 (+0.7%) | 10.7 / 15.8 | 150,264→150,264 | 0 |
| `logo_eof_softalpha.png 2` | 1.56→1.54 (-1.3%) | 12.6→12.6 (+0.1%) | 1.54→1.65 (+6.9%) | 7.7→7.7 (+0.8%) | 5.6 / 8.4 | 220,744→220,744 | 0 |
| `oversize_c4_components.png -2` | 40.00→38.39 (-4.0%) | 103.7→103.5 (-0.3%) | 8.27→7.65 (-7.5%) | 60.9→62.2 (+2.1%) | 55.9 / 65.7 | 451,697→451,697 | 0 |
| `oversize_c4_components.png -5` | 28.25→28.81 (+2.0%) | 78.2→80.0 (+2.4%) | 6.17→5.86 (-5.1%) | 55.7→54.9 (-1.3%) | 55.1 / 62.2 | 151,400→151,400 | 0 |
| **Non-tiny sum (11 cases)** | **290.47→288.89 (-0.5%)** | **1155.9→1157.9 (+0.2%)** | **58.27→57.80 (-0.8%)** | **389.7→391.1 (+0.4%)** | — | — | **0** |

### 173160d: Vertical pass: 2-row fused vert_emit_6_2rows_opaque for shared 6-tap windows
- **Commit:** `173160d` (parent `9af7f3c`) | **Status:** reverted | **Rounds:** 7 alternating | **1T==8T identical:** True | **Total pixel diffs:** 0
- **Notes:** Regressed upscales (non-tiny sum 1T +6.3%, 8T +5.9%) due to 12 in-loop broadcasts, 4 px/iter, and extra L1 pressure before fused PNG row filter; reverted in 79a4bea.

| Image & Factor | 1T rs before→after (ms) | 1T wall before→after (ms) | 8T rs before→after (ms) | 8T wall before→after (ms) | Peak RSS 1T/8T (MiB) | File size before→after (B) | Pixel diffs |
|---|---:|---:|---:|---:|---:|---:|---:|
| `icon_favicon16.png 2` | 0.05→0.04 (-8.3%) | 2.3→2.2 (-3.2%) | 0.05→0.05 (+2.1%) | 2.2→2.2 (+2.4%) | 5.5 / 5.5 | 2,392→2,392 | 0 |
| `icon_favicon16.png 5` | 0.09→0.08 (-8.8%) | 2.3→2.5 (+5.6%) | 0.08→0.08 (+6.3%) | 2.5→2.5 (-3.2%) | 5.6 / 5.6 | 8,804→8,804 | 0 |
| `ui_tab_picker.png 2` | 2.96→3.33 (+12.6%) | 30.1→31.3 (+4.0%) | 1.06→1.06 (+0.0%) | 11.8→12.1 (+2.7%) | 5.6 / 12.0 | 486,544→486,544 | 0 |
| `ui_tab_picker.png 4` | 10.25→10.72 (+4.6%) | 111.3→107.7 (-3.3%) | 2.30→2.70 (+17.3%) | 29.2→27.7 (-5.2%) | 9.1 / 18.7 | 1,604,669→1,604,669 | 0 |
| `ui_tab_picker.png 5` | 14.51→16.83 (+16.0%) | 146.9→154.1 (+4.9%) | 2.97→3.34 (+12.5%) | 35.7→36.8 (+2.8%) | 10.5 / 22.4 | 2,167,530→2,167,530 | 0 |
| `ui_tab_picker.png -2` | 0.85→0.88 (+3.5%) | 7.3→7.2 (-1.3%) | 0.84→0.96 (+13.6%) | 7.4→7.7 (+4.6%) | 5.6 / 5.5 | 57,723→57,723 | 0 |
| `diagram_sequence_dark.png 2` | 19.49→22.17 (+13.7%) | 70.0→74.7 (+6.7%) | 4.23→4.67 (+10.3%) | 26.7→26.2 (-1.8%) | 13.6 / 25.7 | 1,183,177→1,183,177 | 0 |
| `diagram_sequence_dark.png 4` | 66.07→72.79 (+10.2%) | 231.7→241.9 (+4.4%) | 10.75→11.71 (+8.9%) | 56.2→57.6 (+2.6%) | 21.3 / 37.7 | 3,439,400→3,439,400 | 0 |
| `diagram_sequence_dark.png 5` | 94.25→98.45 (+4.5%) | 333.8→335.4 (+0.5%) | 17.33→18.67 (+7.7%) | 80.1→79.9 (-0.2%) | 26.5 / 43.8 | 4,704,069→4,704,069 | 0 |
| `diagram_sequence_dark.png -2` | 6.09→5.95 (-2.3%) | 20.5→21.0 (+2.5%) | 2.02→1.92 (-5.0%) | 14.7→14.9 (+1.6%) | 10.7 / 15.9 | 150,264→150,264 | 0 |
| `logo_eof_softalpha.png 2` | 1.89→1.86 (-1.9%) | 14.3→14.1 (-1.7%) | 1.57→1.75 (+11.3%) | 8.2→8.6 (+4.7%) | 5.6 / 8.5 | 220,744→220,744 | 0 |
| `oversize_c4_components.png -2` | 37.90→38.90 (+2.6%) | 101.9→104.2 (+2.3%) | 7.41→7.51 (+1.4%) | 61.1→60.2 (-1.5%) | 56.0 / 65.8 | 451,697→451,697 | 0 |
| `oversize_c4_components.png -5` | 28.64→28.87 (+0.8%) | 76.4→79.1 (+3.5%) | 6.40→5.97 (-6.7%) | 56.9→58.8 (+3.5%) | 55.0 / 62.2 | 151,400→151,400 | 0 |
| **Non-tiny sum (11 cases)** | **282.90→300.75 (+6.3%)** | **1144.3→1170.8 (+2.3%)** | **56.88→60.24 (+5.9%)** | **387.9→390.5 (+0.7%)** | — | — | **0** |

### c973c0d: Horizontal pass: 8-row batched filter_8rows_f32x8 (all scales)
- **Commit:** `c973c0d` (parent `79a4bea`) | **Status:** reverted | **Rounds:** 7 alternating | **1T==8T identical:** True | **Total pixel diffs:** 0
- **Notes:** Sped up downscales ~6%, but +4 wide ring rows overflowed 2 MiB L2 on wide upscales (diagram x4 +7.8%, non-tiny sum 1T +1.3%); reverted in b9bdc29.

| Image & Factor | 1T rs before→after (ms) | 1T wall before→after (ms) | 8T rs before→after (ms) | 8T wall before→after (ms) | Peak RSS 1T/8T (MiB) | File size before→after (B) | Pixel diffs |
|---|---:|---:|---:|---:|---:|---:|---:|
| `icon_favicon16.png 2` | 0.05→0.05 (+4.3%) | 2.2→2.3 (+3.0%) | 0.04→0.04 (-2.4%) | 2.3→2.2 (-2.5%) | 5.5 / 5.5 | 2,392→2,392 | 0 |
| `icon_favicon16.png 5` | 0.08→0.09 (+2.4%) | 2.5→2.6 (+3.5%) | 0.09→0.09 (-1.1%) | 2.4→2.5 (+4.6%) | 5.6 / 5.6 | 8,804→8,804 | 0 |
| `ui_tab_picker.png 2` | 3.07→3.21 (+4.6%) | 30.3→30.3 (+0.2%) | 0.98→1.44 (+47.4%) | 12.0→11.9 (-0.3%) | 6.3 / 13.3 | 486,544→486,544 | 0 |
| `ui_tab_picker.png 4` | 9.04→8.94 (-1.1%) | 102.2→102.2 (+0.0%) | 1.71→1.95 (+13.6%) | 24.4→24.4 (-0.0%) | 9.2 / 21.5 | 1,604,669→1,604,669 | 0 |
| `ui_tab_picker.png 5` | 13.47→13.23 (-1.8%) | 139.3→138.6 (-0.5%) | 2.64→2.74 (+3.8%) | 31.9→32.7 (+2.7%) | 10.8 / 24.6 | 2,167,530→2,167,530 | 0 |
| `ui_tab_picker.png -2` | 0.73→0.69 (-6.1%) | 6.9→6.8 (-1.0%) | 0.73→0.70 (-3.6%) | 7.0→6.9 (-1.7%) | 5.5 / 5.6 | 57,723→57,723 | 0 |
| `diagram_sequence_dark.png 2` | 18.93→19.00 (+0.4%) | 69.1→69.5 (+0.6%) | 4.25→3.91 (-8.2%) | 26.5→25.6 (-3.4%) | 13.6 / 26.3 | 1,183,177→1,183,177 | 0 |
| `diagram_sequence_dark.png 4` | 60.41→65.09 (+7.8%) | 223.7→231.9 (+3.7%) | 12.23→12.08 (-1.2%) | 61.7→61.4 (-0.5%) | 21.4 / 42.2 | 3,439,400→3,439,400 | 0 |
| `diagram_sequence_dark.png 5` | 97.64→101.26 (+3.7%) | 343.0→353.1 (+2.9%) | 16.04→15.86 (-1.2%) | 75.8→75.7 (-0.1%) | 26.5 / 50.9 | 4,704,069→4,704,069 | 0 |
| `diagram_sequence_dark.png -2` | 5.11→4.81 (-5.8%) | 17.7→17.6 (-0.5%) | 1.84→1.98 (+7.5%) | 14.2→14.0 (-1.4%) | 11.0 / 16.7 | 150,264→150,264 | 0 |
| `logo_eof_softalpha.png 2` | 1.66→1.64 (-1.3%) | 13.1→13.3 (+1.2%) | 1.59→2.03 (+27.5%) | 8.2→8.7 (+5.3%) | 5.7 / 8.1 | 220,744→220,744 | 0 |
| `oversize_c4_components.png -2` | 38.13→35.84 (-6.0%) | 103.6→97.6 (-5.8%) | 7.23→7.25 (+0.2%) | 63.1→59.7 (-5.4%) | 56.2 / 69.3 | 451,697→451,697 | 0 |
| `oversize_c4_components.png -5` | 29.51→27.59 (-6.5%) | 82.1→77.6 (-5.4%) | 6.15→5.76 (-6.4%) | 54.9→56.2 (+2.4%) | 55.5 / 63.8 | 151,400→151,400 | 0 |
| **Non-tiny sum (11 cases)** | **277.71→281.30 (+1.3%)** | **1130.9→1138.6 (+0.7%)** | **55.40→55.69 (+0.5%)** | **379.6→377.2 (-0.6%)** | — | — | **0** |

### 2d8476d: Horizontal pass: 8-row batched filter_8rows_f32x8 gated to downscales (ow < iw) + stripe max_sy cap
- **Commit:** `2d8476d` (parent `b9bdc29`) | **Status:** kept | **Rounds:** 7 alternating | **1T==8T identical:** True | **Total pixel diffs:** 0
- **Notes:** Captures 8-row downscale gain without upscale L2 overflow: oversize -2 1T rs -7.3% / 8T -9.6% / 1T wall -6.3%; non-tiny sum 1T rs -4.8%, 1T wall -2.7%, 8T rs -1.5%; 0 pixel diffs.

| Image & Factor | 1T rs before→after (ms) | 1T wall before→after (ms) | 8T rs before→after (ms) | 8T wall before→after (ms) | Peak RSS 1T/8T (MiB) | File size before→after (B) | Pixel diffs |
|---|---:|---:|---:|---:|---:|---:|---:|
| `icon_favicon16.png 2` | 0.04→0.04 (-9.3%) | 1.9→1.9 (+0.0%) | 0.04→0.03 (-17.1%) | 1.9→1.9 (-1.0%) | 5.5 / 5.5 | 2,392→2,392 | 0 |
| `icon_favicon16.png 5` | 0.08→0.08 (+2.6%) | 2.1→2.1 (+1.4%) | 0.07→0.08 (+2.7%) | 2.2→2.2 (+2.4%) | 5.5 / 5.6 | 8,804→8,804 | 0 |
| `ui_tab_picker.png 2` | 2.93→3.15 (+7.5%) | 29.1→29.7 (+2.2%) | 0.82→0.83 (+2.1%) | 11.0→10.6 (-3.8%) | 5.6 / 12.1 | 486,544→486,544 | 0 |
| `ui_tab_picker.png 4` | 8.89→9.18 (+3.2%) | 102.5→102.5 (+0.1%) | 2.08→2.02 (-2.6%) | 26.8→26.1 (-2.7%) | 9.0 / 19.6 | 1,604,669→1,604,669 | 0 |
| `ui_tab_picker.png 5` | 13.98→14.64 (+4.8%) | 144.5→147.0 (+1.7%) | 2.87→2.96 (+3.4%) | 33.9→34.4 (+1.5%) | 10.6 / 22.3 | 2,167,530→2,167,530 | 0 |
| `ui_tab_picker.png -2` | 0.71→0.94 (+33.1%) | 7.3→7.9 (+7.7%) | 0.72→0.74 (+2.4%) | 7.4→7.0 (-4.9%) | 5.5 / 5.6 | 57,723→57,723 | 0 |
| `diagram_sequence_dark.png 2` | 19.70→19.16 (-2.7%) | 71.1→68.9 (-3.2%) | 3.93→3.99 (+1.4%) | 25.0→25.7 (+2.7%) | 13.7 / 25.5 | 1,183,177→1,183,177 | 0 |
| `diagram_sequence_dark.png 4` | 61.91→62.45 (+0.9%) | 222.2→226.3 (+1.9%) | 10.68→10.35 (-3.1%) | 57.2→56.2 (-1.7%) | 21.3 / 37.5 | 3,439,400→3,439,400 | 0 |
| `diagram_sequence_dark.png 5` | 106.48→95.04 (-10.7%) | 365.7→334.5 (-8.5%) | 16.04→16.00 (-0.2%) | 78.4→78.4 (+0.1%) | 26.5 / 43.7 | 4,704,069→4,704,069 | 0 |
| `diagram_sequence_dark.png -2` | 5.35→5.12 (-4.4%) | 19.3→19.4 (+0.6%) | 1.82→1.97 (+7.8%) | 15.4→15.0 (-2.7%) | 11.0 / 16.7 | 150,264→150,264 | 0 |
| `logo_eof_softalpha.png 2` | 1.80→1.83 (+2.1%) | 13.7→13.4 (-2.3%) | 1.80→1.71 (-5.1%) | 8.3→8.3 (+0.4%) | 5.6 / 8.5 | 220,744→220,744 | 0 |
| `oversize_c4_components.png -2` | 38.80→35.99 (-7.2%) | 105.7→99.1 (-6.3%) | 7.44→6.72 (-9.6%) | 62.1→63.3 (+1.9%) | 56.2 / 69.3 | 451,697→451,697 | 0 |
| `oversize_c4_components.png -5` | 29.45→28.50 (-3.2%) | 81.4→83.0 (+2.0%) | 5.50→5.57 (+1.4%) | 54.2→54.4 (+0.3%) | 55.5 / 63.8 | 151,400→151,400 | 0 |
| **Non-tiny sum (11 cases)** | **289.99→276.01 (-4.8%)** | **1162.4→1131.6 (-2.6%)** | **53.68→52.86 (-1.5%)** | **379.8→379.5 (-0.1%)** | — | — | **0** |

### dd5ee03: Ring buffer: pad ring row pitch by 192 B when stride is a multiple of 1024 B
- **Commit:** `dd5ee03` (parent `2d8476d`) | **Status:** reverted | **Rounds:** 7 alternating | **1T==8T identical:** True | **Total pixel diffs:** 0
- **Notes:** Regressed 1T sum +5.8% and diagram x4 +12.0% 1T rs / +9.6% wall; Sapphire Rapids 12-way L1d / 16-way L2 does not suffer 6-row 4K aliasing; reverted in cdd637d.

| Image & Factor | 1T rs before→after (ms) | 1T wall before→after (ms) | 8T rs before→after (ms) | 8T wall before→after (ms) | Peak RSS 1T/8T (MiB) | File size before→after (B) | Pixel diffs |
|---|---:|---:|---:|---:|---:|---:|---:|
| `icon_favicon16.png 2` | 0.04→0.05 (+23.7%) | 2.2→2.2 (-3.8%) | 0.04→0.04 (-4.7%) | 2.0→2.0 (+1.0%) | 5.6 / 5.6 | 2,392→2,392 | 0 |
| `icon_favicon16.png 5` | 0.08→0.09 (+4.9%) | 2.6→2.4 (-8.1%) | 0.08→0.09 (+11.4%) | 2.4→2.6 (+6.9%) | 5.5 / 5.5 | 8,804→8,804 | 0 |
| `ui_tab_picker.png 2` | 3.08→3.22 (+4.4%) | 30.1→31.0 (+3.1%) | 1.04→1.31 (+26.7%) | 12.2→12.6 (+3.6%) | 5.6 / 12.2 | 486,544→486,544 | 0 |
| `ui_tab_picker.png 4` | 9.69→10.01 (+3.2%) | 106.2→106.8 (+0.6%) | 2.48→2.61 (+5.2%) | 30.3→30.2 (-0.1%) | 9.0 / 19.8 | 1,604,669→1,604,669 | 0 |
| `ui_tab_picker.png 5` | 16.16→17.19 (+6.4%) | 159.9→163.6 (+2.3%) | 3.08→3.15 (+2.4%) | 35.2→37.6 (+6.6%) | 10.5 / 22.3 | 2,167,530→2,167,530 | 0 |
| `ui_tab_picker.png -2` | 0.71→0.73 (+2.2%) | 7.0→7.3 (+3.9%) | 0.69→0.71 (+2.9%) | 6.9→7.2 (+4.8%) | 5.5 / 5.6 | 57,723→57,723 | 0 |
| `diagram_sequence_dark.png 2` | 18.78→18.81 (+0.2%) | 68.8→67.9 (-1.2%) | 4.83→4.53 (-6.3%) | 27.8→26.8 (-3.7%) | 13.6 / 25.2 | 1,183,177→1,183,177 | 0 |
| `diagram_sequence_dark.png 4` | 60.52→67.76 (+12.0%) | 216.9→237.8 (+9.6%) | 11.16→11.09 (-0.7%) | 56.9→57.0 (+0.2%) | 21.3 / 37.5 | 3,439,400→3,439,400 | 0 |
| `diagram_sequence_dark.png 5` | 90.62→96.55 (+6.5%) | 323.6→333.6 (+3.1%) | 17.54→15.58 (-11.2%) | 81.7→76.6 (-6.2%) | 26.5 / 43.6 | 4,704,069→4,704,069 | 0 |
| `diagram_sequence_dark.png -2` | 4.59→4.62 (+0.6%) | 16.9→16.8 (-1.0%) | 1.87→1.99 (+6.9%) | 14.6→14.3 (-2.0%) | 11.0 / 16.7 | 150,264→150,264 | 0 |
| `logo_eof_softalpha.png 2` | 1.75→1.76 (+1.0%) | 13.6→13.8 (+1.5%) | 1.81→2.00 (+10.4%) | 8.1→8.8 (+9.3%) | 5.6 / 8.4 | 220,744→220,744 | 0 |
| `oversize_c4_components.png -2` | 34.66→35.19 (+1.5%) | 95.7→96.2 (+0.5%) | 7.19→7.04 (-2.1%) | 61.3→64.8 (+5.7%) | 56.2 / 69.3 | 451,697→451,697 | 0 |
| `oversize_c4_components.png -5` | 26.02→26.29 (+1.0%) | 72.3→74.7 (+3.2%) | 5.94→5.29 (-10.9%) | 53.0→54.1 (+2.0%) | 55.5 / 63.8 | 151,400→151,400 | 0 |
| **Non-tiny sum (11 cases)** | **266.58→282.13 (+5.8%)** | **1111.0→1149.4 (+3.5%)** | **57.64→55.31 (-4.0%)** | **387.9→390.0 (+0.5%)** | — | — | **0** |

### dba3b43: Taps: trim exact-zero leading and trailing weights in lanczos3_taps
- **Commit:** `dba3b43` (parent `cdd637d`) | **Status:** no measurable effect (reverted) | **Rounds:** 7 alternating | **1T==8T identical:** True | **Total pixel diffs:** 0
- **Notes:** Within A/A noise (1T rs -1.6%, 8T rs +1.8%, 8T wall +0.3%); IEEE-754 sin(k*pi) is ~1e-16 not 0.0; reverted in d933656.

| Image & Factor | 1T rs before→after (ms) | 1T wall before→after (ms) | 8T rs before→after (ms) | 8T wall before→after (ms) | Peak RSS 1T/8T (MiB) | File size before→after (B) | Pixel diffs |
|---|---:|---:|---:|---:|---:|---:|---:|
| `icon_favicon16.png 2` | 0.04→0.05 (+17.9%) | 2.1→2.3 (+8.0%) | 0.04→0.04 (+13.5%) | 2.2→2.2 (+2.8%) | 5.6 / 5.5 | 2,392→2,392 | 0 |
| `icon_favicon16.png 5` | 0.08→0.08 (+1.2%) | 2.3→2.4 (+2.0%) | 0.08→0.09 (+10.3%) | 2.5→2.5 (+1.0%) | 5.6 / 5.5 | 8,804→8,804 | 0 |
| `ui_tab_picker.png 2` | 3.04→2.99 (-1.4%) | 29.6→29.5 (-0.3%) | 0.91→0.92 (+0.3%) | 11.2→10.9 (-2.8%) | 5.6 / 12.1 | 486,544→486,544 | 0 |
| `ui_tab_picker.png 4` | 9.09→9.21 (+1.4%) | 102.8→103.4 (+0.6%) | 1.88→1.90 (+1.3%) | 25.3→25.4 (+0.1%) | 8.9 / 19.7 | 1,604,669→1,604,669 | 0 |
| `ui_tab_picker.png 5` | 13.74→14.04 (+2.1%) | 139.3→138.4 (-0.7%) | 2.89→3.05 (+5.6%) | 33.3→34.1 (+2.4%) | 10.5 / 22.3 | 2,167,530→2,167,530 | 0 |
| `ui_tab_picker.png -2` | 0.70→0.69 (-1.6%) | 7.1→6.9 (-2.6%) | 0.74→0.69 (-6.5%) | 7.4→7.0 (-5.9%) | 5.6 / 5.6 | 57,723→57,723 | 0 |
| `diagram_sequence_dark.png 2` | 18.93→19.41 (+2.5%) | 69.1→69.9 (+1.1%) | 4.58→4.35 (-4.9%) | 26.7→27.0 (+1.2%) | 13.6 / 25.6 | 1,183,177→1,183,177 | 0 |
| `diagram_sequence_dark.png 4` | 61.44→63.71 (+3.7%) | 221.0→223.6 (+1.2%) | 10.80→10.57 (-2.1%) | 56.1→55.3 (-1.5%) | 21.4 / 37.4 | 3,439,400→3,439,400 | 0 |
| `diagram_sequence_dark.png 5` | 103.94→95.89 (-7.8%) | 361.9→333.6 (-7.8%) | 17.64→18.10 (+2.6%) | 84.7→85.4 (+0.9%) | 26.5 / 43.6 | 4,704,069→4,704,069 | 0 |
| `diagram_sequence_dark.png -2` | 5.58→5.48 (-1.8%) | 20.2→19.5 (-3.1%) | 1.89→1.93 (+2.1%) | 15.4→14.8 (-3.4%) | 11.0 / 16.7 | 150,264→150,264 | 0 |
| `logo_eof_softalpha.png 2` | 1.74→1.58 (-9.3%) | 13.8→12.7 (-7.7%) | 1.70→1.70 (-0.4%) | 8.2→8.9 (+8.2%) | 5.6 / 8.5 | 220,744→220,744 | 0 |
| `oversize_c4_components.png -2` | 33.44→34.06 (+1.8%) | 92.8→94.8 (+2.1%) | 7.42→7.95 (+7.1%) | 64.5→69.8 (+8.3%) | 56.2 / 69.2 | 451,697→451,697 | 0 |
| `oversize_c4_components.png -5` | 23.93→24.12 (+0.8%) | 64.6→64.6 (+0.0%) | 5.66→5.93 (+4.9%) | 55.2→50.7 (-8.2%) | 55.5 / 63.7 | 151,400→151,400 | 0 |
| **Non-tiny sum (11 cases)** | **275.59→271.18 (-1.6%)** | **1122.2→1096.9 (-2.2%)** | **56.10→57.09 (+1.8%)** | **388.0→389.3 (+0.3%)** | — | — | **0** |

### 84060d8: Vertical pass: dual independent accumulators in vert_emit_6 and vert_acc6_tile
- **Commit:** `84060d8` (parent `d933656`) | **Status:** no measurable effect (reverted) | **Rounds:** 7 alternating | **1T==8T identical:** True | **Total pixel diffs:** 2276
- **Notes:** Within A/A noise (1T rs +1.7%, 1T wall +1.0%, 8T rs -2.2%, 8T wall -1.2%) while changing 2,276 pixels; reverted in fd06ec3.

| Image & Factor | 1T rs before→after (ms) | 1T wall before→after (ms) | 8T rs before→after (ms) | 8T wall before→after (ms) | Peak RSS 1T/8T (MiB) | File size before→after (B) | Pixel diffs |
|---|---:|---:|---:|---:|---:|---:|---:|
| `icon_favicon16.png 2` | 0.04→0.04 (-2.3%) | 2.1→2.1 (-0.3%) | 0.04→0.04 (-7.3%) | 2.2→2.1 (-2.4%) | 5.5 / 5.6 | 2,392→2,392 | 0 |
| `icon_favicon16.png 5` | 0.08→0.08 (-2.5%) | 2.3→2.3 (-0.9%) | 0.09→0.08 (-2.4%) | 2.7→2.5 (-4.4%) | 5.5 / 5.6 | 8,804→8,804 | 0 |
| `ui_tab_picker.png 2` | 3.42→3.23 (-5.8%) | 32.5→31.2 (-4.0%) | 0.94→0.98 (+4.1%) | 12.0→11.7 (-2.4%) | 5.6 / 12.1 | 486,544→486,549 | 5 |
| `ui_tab_picker.png 4` | 9.41→9.85 (+4.7%) | 105.6→107.7 (+2.0%) | 2.66→2.65 (-0.4%) | 30.3→30.3 (-0.0%) | 9.0 / 19.5 | 1,604,669→1,604,652 | 13 |
| `ui_tab_picker.png 5` | 15.07→13.86 (-8.0%) | 149.4→140.6 (-6.0%) | 2.92→2.77 (-5.2%) | 34.4→33.5 (-2.7%) | 10.5 / 22.4 | 2,167,530→2,167,551 | 47 |
| `ui_tab_picker.png -2` | 0.79→0.75 (-4.7%) | 7.2→7.2 (+0.9%) | 0.74→0.79 (+7.1%) | 6.9→7.5 (+8.2%) | 5.6 / 5.5 | 57,723→57,723 | 0 |
| `diagram_sequence_dark.png 2` | 19.20→20.66 (+7.6%) | 68.7→73.8 (+7.3%) | 4.70→4.48 (-4.7%) | 27.9→27.0 (-3.1%) | 13.6 / 25.6 | 1,183,177→1,183,176 | 2 |
| `diagram_sequence_dark.png 4` | 61.56→64.60 (+4.9%) | 221.5→233.2 (+5.3%) | 11.25→11.29 (+0.4%) | 57.6→59.8 (+3.9%) | 21.4 / 37.5 | 3,439,400→3,439,429 | 33 |
| `diagram_sequence_dark.png 5` | 91.68→94.00 (+2.5%) | 323.3→332.1 (+2.7%) | 17.23→16.41 (-4.8%) | 81.6→79.3 (-2.8%) | 26.5 / 43.6 | 4,704,069→4,704,161 | 32 |
| `diagram_sequence_dark.png -2` | 4.55→4.63 (+1.8%) | 17.0→16.5 (-3.1%) | 1.77→1.68 (-5.0%) | 13.2→13.5 (+2.6%) | 11.1 / 16.7 | 150,264→150,266 | 7 |
| `logo_eof_softalpha.png 2` | 1.53→1.53 (+0.5%) | 12.7→12.7 (+0.7%) | 1.40→1.30 (-7.1%) | 7.7→7.4 (-4.1%) | 5.7 / 8.4 | 220,744→220,744 | 2 |
| `oversize_c4_components.png -2` | 35.40→35.04 (-1.0%) | 99.3→96.0 (-3.3%) | 7.01→7.05 (+0.6%) | 62.1→59.5 (-4.1%) | 56.2 / 69.2 | 451,697→451,689 | 2134 |
| `oversize_c4_components.png -5` | 26.73→25.77 (-3.6%) | 75.8→73.3 (-3.3%) | 5.96→5.93 (-0.5%) | 55.7→55.3 (-0.8%) | 55.4 / 63.8 | 151,400→151,400 | 1 |
| **Non-tiny sum (11 cases)** | **269.34→273.92 (+1.7%)** | **1113.0→1124.2 (+1.0%)** | **56.58→55.33 (-2.2%)** | **389.4→384.9 (-1.2%)** | — | — | **2276** |

### e9f781d: Vertical/emit pass: round-to-nearest-even (clamp(v, 0, 255) + BIAS) on opaque SIMD emit
- **Commit:** `e9f781d` (parent `fd06ec3`) | **Status:** kept | **Rounds:** 7 alternating | **1T==8T identical:** True | **Total pixel diffs:** 7637
- **Notes:** Replaces 6-insn floor_biased(v+0.5) with 1-insn vaddps BIAS: non-tiny sum 1T rs -9.3%, 1T wall -2.0%, 8T rs -4.5%, 8T wall -1.9%; diagram x5 1T -12.7%, diagram x4 -12.2%/-12.6%; 7,637 pixels changed out of ~122M (max diff 1 on exact even .5 ties, Pillow max=1 pct_gt1=0.0000).

| Image & Factor | 1T rs before→after (ms) | 1T wall before→after (ms) | 8T rs before→after (ms) | 8T wall before→after (ms) | Peak RSS 1T/8T (MiB) | File size before→after (B) | Pixel diffs |
|---|---:|---:|---:|---:|---:|---:|---:|
| `icon_favicon16.png 2` | 0.04→0.04 (+13.9%) | 2.0→2.0 (+0.2%) | 0.04→0.04 (+5.4%) | 2.0→2.1 (+6.2%) | 5.5 / 5.5 | 2,392→2,392 | 0 |
| `icon_favicon16.png 5` | 0.09→0.07 (-15.3%) | 2.5→2.2 (-12.3%) | 0.08→0.07 (-8.5%) | 2.4→2.4 (-2.2%) | 5.6 / 5.5 | 8,804→8,804 | 0 |
| `ui_tab_picker.png 2` | 3.08→2.71 (-11.9%) | 29.4→28.7 (-2.4%) | 1.05→1.14 (+8.4%) | 11.7→11.9 (+1.2%) | 5.6 / 12.1 | 486,544→486,547 | 4 |
| `ui_tab_picker.png 4` | 9.09→8.35 (-8.2%) | 102.1→101.1 (-0.9%) | 2.21→2.09 (-5.2%) | 27.1→26.6 (-2.0%) | 9.0 / 19.4 | 1,604,669→1,604,666 | 7 |
| `ui_tab_picker.png 5` | 13.34→12.17 (-8.8%) | 136.4→135.7 (-0.5%) | 2.66→2.27 (-14.7%) | 31.8→32.1 (+0.9%) | 10.5 / 22.1 | 2,167,530→2,167,528 | 9 |
| `ui_tab_picker.png -2` | 0.71→0.67 (-5.5%) | 7.0→6.4 (-7.7%) | 0.81→0.76 (-6.0%) | 7.5→7.2 (-3.9%) | 5.5 / 5.6 | 57,723→57,718 | 125 |
| `diagram_sequence_dark.png 2` | 18.48→16.74 (-9.4%) | 66.8→64.6 (-3.3%) | 4.36→3.70 (-15.1%) | 25.4→24.4 (-4.2%) | 13.6 / 25.2 | 1,183,177→1,183,176 | 4 |
| `diagram_sequence_dark.png 4` | 60.30→52.93 (-12.2%) | 218.5→210.9 (-3.5%) | 10.55→9.23 (-12.6%) | 54.5→51.8 (-4.9%) | 21.3 / 37.4 | 3,439,400→3,439,424 | 29 |
| `diagram_sequence_dark.png 5` | 92.16→80.43 (-12.7%) | 324.9→318.2 (-2.1%) | 14.13→14.49 (+2.5%) | 72.5→72.6 (+0.2%) | 26.5 / 43.5 | 4,704,069→4,704,094 | 25 |
| `diagram_sequence_dark.png -2` | 4.61→4.76 (+3.1%) | 18.0→18.9 (+5.4%) | 1.80→1.73 (-4.0%) | 14.1→13.5 (-3.8%) | 11.0 / 16.7 | 150,264→150,264 | 2 |
| `logo_eof_softalpha.png 2` | 1.53→1.53 (+0.1%) | 12.7→12.8 (+0.9%) | 1.52→1.68 (+10.3%) | 7.5→7.8 (+3.6%) | 5.6 / 8.4 | 220,744→220,744 | 0 |
| `oversize_c4_components.png -2` | 35.22→33.95 (-3.6%) | 96.3→96.0 (-0.2%) | 7.01→6.36 (-9.2%) | 60.2→57.2 (-5.0%) | 56.1 / 69.3 | 451,697→451,681 | 7428 |
| `oversize_c4_components.png -5` | 26.53→26.11 (-1.6%) | 76.3→73.2 (-4.0%) | 5.96→6.30 (+5.7%) | 55.3→55.5 (+0.3%) | 55.4 / 63.8 | 151,400→151,400 | 4 |
| **Non-tiny sum (11 cases)** | **265.06→240.35 (-9.3%)** | **1088.3→1066.7 (-2.0%)** | **52.07→49.75 (-4.5%)** | **367.7→360.6 (-1.9%)** | — | — | **7637** |

### 47cbd09: Vertical/emit pass: pack 8 pixels in one 32-byte store_low_bytes32 (u8x32.swizzle + vpermd)
- **Commit:** `47cbd09` (parent `e9f781d`) | **Status:** no measurable effect (reverted) | **Rounds:** 7 alternating | **1T==8T identical:** True | **Total pixel diffs:** 0
- **Notes:** Within A/A noise (1T rs -1.5%, 8T rs -0.8%) and regressed translucent logo x2 (+12.5% 1T / +9.5% 8T); reverted in 7dea8a3.

| Image & Factor | 1T rs before→after (ms) | 1T wall before→after (ms) | 8T rs before→after (ms) | 8T wall before→after (ms) | Peak RSS 1T/8T (MiB) | File size before→after (B) | Pixel diffs |
|---|---:|---:|---:|---:|---:|---:|---:|
| `icon_favicon16.png 2` | 0.04→0.04 (+0.0%) | 2.2→2.1 (-4.6%) | 0.04→0.04 (+0.0%) | 2.0→1.9 (-6.3%) | 5.5 / 5.5 | 2,392→2,392 | 0 |
| `icon_favicon16.png 5` | 0.08→0.07 (-11.9%) | 2.4→2.3 (-4.1%) | 0.08→0.08 (+6.6%) | 2.3→2.3 (-2.4%) | 5.5 / 5.6 | 8,804→8,804 | 0 |
| `ui_tab_picker.png 2` | 2.80→2.72 (-2.7%) | 29.4→29.2 (-0.9%) | 1.00→0.94 (-6.1%) | 11.3→11.6 (+2.0%) | 5.6 / 12.0 | 486,547→486,547 | 0 |
| `ui_tab_picker.png 4` | 8.26→8.24 (-0.2%) | 101.3→100.8 (-0.5%) | 1.87→1.82 (-2.6%) | 25.2→25.2 (-0.3%) | 9.0 / 19.7 | 1,604,666→1,604,666 | 0 |
| `ui_tab_picker.png 5` | 12.18→12.02 (-1.4%) | 136.2→136.0 (-0.2%) | 2.24→2.27 (+1.4%) | 30.8→30.4 (-1.4%) | 10.5 / 22.4 | 2,167,528→2,167,528 | 0 |
| `ui_tab_picker.png -2` | 0.68→0.74 (+7.9%) | 7.0→7.3 (+3.3%) | 0.67→0.66 (-2.5%) | 6.5→6.6 (+1.0%) | 5.5 / 5.6 | 57,718→57,718 | 0 |
| `diagram_sequence_dark.png 2` | 16.33→16.19 (-0.9%) | 64.1→64.1 (-0.0%) | 3.73→3.74 (+0.1%) | 24.9→25.1 (+0.5%) | 13.6 / 25.3 | 1,183,176→1,183,176 | 0 |
| `diagram_sequence_dark.png 4` | 52.97→52.99 (+0.1%) | 210.3→209.7 (-0.3%) | 9.38→9.14 (-2.6%) | 54.0→51.5 (-4.6%) | 21.3 / 37.5 | 3,439,424→3,439,424 | 0 |
| `diagram_sequence_dark.png 5` | 84.71→81.04 (-4.3%) | 325.0→312.6 (-3.8%) | 12.86→12.78 (-0.6%) | 70.0→70.7 (+0.9%) | 26.5 / 43.6 | 4,704,094→4,704,094 | 0 |
| `diagram_sequence_dark.png -2` | 4.38→4.52 (+3.1%) | 16.9→17.3 (+2.4%) | 1.67→1.70 (+1.6%) | 14.1→14.0 (-0.9%) | 10.9 / 16.7 | 150,264→150,264 | 0 |
| `logo_eof_softalpha.png 2` | 1.55→1.74 (+12.5%) | 12.8→13.0 (+1.4%) | 1.42→1.56 (+9.5%) | 7.7→7.6 (-1.2%) | 5.6 / 8.6 | 220,744→220,744 | 0 |
| `oversize_c4_components.png -2` | 34.27→33.94 (-1.0%) | 96.4→96.2 (-0.3%) | 6.56→6.54 (-0.3%) | 59.3→56.9 (-3.9%) | 56.2 / 69.2 | 451,681→451,681 | 0 |
| `oversize_c4_components.png -5` | 26.39→26.81 (+1.6%) | 74.6→77.5 (+4.0%) | 6.18→6.09 (-1.5%) | 54.4→57.2 (+5.2%) | 55.5 / 63.7 | 151,400→151,400 | 0 |
| **Non-tiny sum (11 cases)** | **244.53→240.95 (-1.5%)** | **1074.0→1063.5 (-1.0%)** | **47.60→47.23 (-0.8%)** | **358.2→356.6 (-0.5%)** | — | — | **0** |

### 9035f11: Staging: 2x-unrolled pre-sliced widen_rgb_row_simd without alpha_ff OR
- **Commit:** `9035f11` (parent `7dea8a3`) | **Status:** reverted | **Rounds:** 7 alternating | **1T==8T identical:** True | **Total pixel diffs:** 0
- **Notes:** Regressed oversize -2 (+2.4% 1T / +7.5% 8T) and oversize -5 (+6.0% 1T / +10.7% 8T), non-tiny sum 1T +1.6% / 8T +2.0%; reverted in 1dc7ed2.

| Image & Factor | 1T rs before→after (ms) | 1T wall before→after (ms) | 8T rs before→after (ms) | 8T wall before→after (ms) | Peak RSS 1T/8T (MiB) | File size before→after (B) | Pixel diffs |
|---|---:|---:|---:|---:|---:|---:|---:|
| `icon_favicon16.png 2` | 0.04→0.04 (+8.3%) | 1.9→1.9 (+2.9%) | 0.03→0.04 (+29.4%) | 2.0→2.0 (-2.0%) | 5.5 / 5.5 | 2,392→2,392 | 0 |
| `icon_favicon16.png 5` | 0.08→0.10 (+36.8%) | 2.4→2.5 (+1.1%) | 0.08→0.08 (+6.6%) | 2.2→2.2 (-1.8%) | 5.5 / 5.5 | 8,804→8,804 | 0 |
| `ui_tab_picker.png 2` | 2.66→2.67 (+0.5%) | 28.6→28.7 (+0.4%) | 0.93→0.86 (-7.4%) | 11.0→10.5 (-4.1%) | 5.6 / 12.0 | 486,547→486,547 | 0 |
| `ui_tab_picker.png 4` | 8.21→8.21 (-0.0%) | 100.0→100.1 (+0.1%) | 1.74→1.76 (+1.0%) | 25.0→24.6 (-1.7%) | 9.0 / 19.7 | 1,604,666→1,604,666 | 0 |
| `ui_tab_picker.png 5` | 12.20→12.23 (+0.3%) | 136.0→136.1 (+0.1%) | 2.40→2.34 (-2.5%) | 32.6→33.1 (+1.6%) | 10.4 / 22.3 | 2,167,528→2,167,528 | 0 |
| `ui_tab_picker.png -2` | 0.67→0.66 (-1.1%) | 6.4→6.4 (-0.7%) | 0.66→0.70 (+5.8%) | 6.7→6.5 (-2.3%) | 5.6 / 5.5 | 57,718→57,718 | 0 |
| `diagram_sequence_dark.png 2` | 16.37→16.83 (+2.8%) | 64.5→66.0 (+2.3%) | 3.94→4.30 (+9.1%) | 25.2→25.2 (+0.1%) | 13.6 / 25.6 | 1,183,176→1,183,176 | 0 |
| `diagram_sequence_dark.png 4` | 53.25→54.63 (+2.6%) | 210.4→213.1 (+1.3%) | 9.23→8.83 (-4.3%) | 52.2→50.1 (-4.1%) | 21.3 / 37.5 | 3,439,424→3,439,424 | 0 |
| `diagram_sequence_dark.png 5` | 80.69→80.11 (-0.7%) | 312.5→311.1 (-0.4%) | 12.71→12.50 (-1.6%) | 68.3→68.1 (-0.2%) | 26.5 / 43.6 | 4,704,094→4,704,094 | 0 |
| `diagram_sequence_dark.png -2` | 4.36→4.67 (+7.1%) | 16.2→17.3 (+6.4%) | 1.59→1.77 (+10.9%) | 13.5→13.2 (-2.5%) | 10.9 / 16.8 | 150,264→150,264 | 0 |
| `logo_eof_softalpha.png 2` | 1.52→1.52 (+0.5%) | 12.4→12.4 (+0.0%) | 1.27→1.25 (-1.5%) | 6.9→7.0 (+0.5%) | 5.6 / 8.4 | 220,744→220,744 | 0 |
| `oversize_c4_components.png -2` | 33.44→34.23 (+2.4%) | 92.9→94.4 (+1.6%) | 6.24→6.71 (+7.5%) | 56.9→58.1 (+2.2%) | 56.1 / 69.3 | 451,681→451,681 | 0 |
| `oversize_c4_components.png -5` | 24.94→26.44 (+6.0%) | 67.5→66.7 (-1.2%) | 5.94→6.57 (+10.7%) | 55.0→56.2 (+2.1%) | 55.5 / 63.8 | 151,400→151,400 | 0 |
| **Non-tiny sum (11 cases)** | **238.29→242.20 (+1.6%)** | **1047.3→1052.2 (+0.5%)** | **46.64→47.57 (+2.0%)** | **353.4→352.7 (-0.2%)** | — | — | **0** |

### 9def5cd: Emit pass: drop redundant & 255 masks in store_low_bytes
- **Commit:** `9def5cd` (parent `1dc7ed2`) | **Status:** no measurable effect (reverted) | **Rounds:** 9 alternating | **1T==8T identical:** True | **Total pixel diffs:** 0
- **Notes:** Within A/A noise on 9-round confirmation (1T rs -0.8%, 1T wall +0.5%, 8T rs +0.2%, 8T wall +1.5%); reverted in 83b45f0.

| Image & Factor | 1T rs before→after (ms) | 1T wall before→after (ms) | 8T rs before→after (ms) | 8T wall before→after (ms) | Peak RSS 1T/8T (MiB) | File size before→after (B) | Pixel diffs |
|---|---:|---:|---:|---:|---:|---:|---:|
| `icon_favicon16.png 2` | 0.04→0.04 (+0.0%) | 2.0→2.1 (+5.5%) | 0.04→0.04 (-2.6%) | 2.0→2.2 (+8.1%) | 5.6 / 5.5 | 2,392→2,392 | 0 |
| `icon_favicon16.png 5` | 0.08→0.08 (+6.6%) | 2.4→2.4 (+0.4%) | 0.08→0.08 (-1.2%) | 2.3→2.5 (+6.7%) | 5.5 / 5.6 | 8,804→8,804 | 0 |
| `ui_tab_picker.png 2` | 2.68→2.71 (+1.0%) | 29.2→29.1 (-0.2%) | 0.85→1.12 (+32.1%) | 11.4→12.1 (+6.0%) | 5.6 / 12.0 | 486,547→486,547 | 0 |
| `ui_tab_picker.png 4` | 8.05→7.97 (-1.0%) | 99.3→100.0 (+0.7%) | 1.69→1.61 (-4.8%) | 24.1→23.9 (-0.7%) | 9.0 / 19.4 | 1,604,666→1,604,666 | 0 |
| `ui_tab_picker.png 5` | 11.88→11.81 (-0.6%) | 133.9→135.6 (+1.3%) | 2.14→2.11 (-1.4%) | 30.1→30.3 (+0.8%) | 10.5 / 22.2 | 2,167,528→2,167,528 | 0 |
| `ui_tab_picker.png -2` | 0.67→0.65 (-3.3%) | 6.5→6.4 (-2.2%) | 0.65→0.70 (+7.2%) | 6.5→6.6 (+2.3%) | 5.5 / 5.6 | 57,718→57,718 | 0 |
| `diagram_sequence_dark.png 2` | 16.75→16.65 (-0.6%) | 65.6→65.1 (-0.8%) | 4.10→3.80 (-7.3%) | 25.6→25.1 (-2.0%) | 13.6 / 25.5 | 1,183,176→1,183,176 | 0 |
| `diagram_sequence_dark.png 4` | 51.93→52.02 (+0.2%) | 207.4→209.3 (+0.9%) | 8.96→8.52 (-4.9%) | 51.5→50.6 (-1.6%) | 21.3 / 37.5 | 3,439,424→3,439,424 | 0 |
| `diagram_sequence_dark.png 5` | 79.15→77.58 (-2.0%) | 310.7→305.9 (-1.6%) | 12.29→12.37 (+0.7%) | 67.5→68.7 (+1.9%) | 26.4 / 43.7 | 4,704,094→4,704,094 | 0 |
| `diagram_sequence_dark.png -2` | 4.36→4.55 (+4.2%) | 16.2→17.4 (+7.1%) | 1.58→1.88 (+18.7%) | 13.1→13.7 (+5.2%) | 11.0 / 16.7 | 150,264→150,264 | 0 |
| `logo_eof_softalpha.png 2` | 1.54→1.51 (-1.8%) | 12.3→12.3 (-0.1%) | 1.46→1.28 (-12.5%) | 7.1→7.3 (+2.6%) | 5.6 / 8.4 | 220,744→220,744 | 0 |
| `oversize_c4_components.png -2` | 32.45→32.13 (-1.0%) | 89.1→86.3 (-3.1%) | 7.08→7.81 (+10.3%) | 55.4→58.5 (+5.5%) | 56.2 / 69.2 | 451,681→451,681 | 0 |
| `oversize_c4_components.png -5` | 24.72→24.65 (-0.3%) | 68.1→76.1 (+11.7%) | 6.83→6.55 (-4.1%) | 52.6→52.9 (+0.6%) | 55.5 / 63.7 | 151,400→151,400 | 0 |
| **Non-tiny sum (11 cases)** | **234.20→232.24 (-0.8%)** | **1038.4→1043.5 (+0.5%)** | **47.63→47.75 (+0.2%)** | **344.8→349.9 (+1.5%)** | — | — | **0** |

### 4671ee9: Parallelism: size fused stripes in run_fused_plan by max(output_rgb, input_rgb) bytes
- **Commit:** `4671ee9` (parent `83b45f0`) | **Status:** reverted | **Rounds:** 7 alternating | **1T==8T identical:** True | **Total pixel diffs:** 0
- **Notes:** Doubling downscale stripes 8->16 doubled vertical-tap boundary overlap (~30 rows/boundary on -5), regressing oversize -5 (+3.4% 1T / +5.5% 8T) and diagram -2 (+13.8% 8T); reverted in c3d7db4.

| Image & Factor | 1T rs before→after (ms) | 1T wall before→after (ms) | 8T rs before→after (ms) | 8T wall before→after (ms) | Peak RSS 1T/8T (MiB) | File size before→after (B) | Pixel diffs |
|---|---:|---:|---:|---:|---:|---:|---:|
| `icon_favicon16.png 2` | 0.04→0.04 (+2.7%) | 2.2→2.1 (-2.4%) | 0.04→0.04 (-2.6%) | 2.0→2.1 (+4.3%) | 5.6 / 5.5 | 2,392→2,392 | 0 |
| `icon_favicon16.png 5` | 0.08→0.08 (-2.6%) | 2.5→2.4 (-0.9%) | 0.07→0.07 (-4.0%) | 2.4→2.3 (-4.1%) | 5.5 / 5.6 | 8,804→8,804 | 0 |
| `ui_tab_picker.png 2` | 2.65→2.69 (+1.2%) | 29.0→29.1 (+0.5%) | 0.89→0.84 (-5.1%) | 11.0→11.1 (+1.6%) | 5.7 / 12.1 | 486,547→486,547 | 0 |
| `ui_tab_picker.png 4` | 8.12→8.17 (+0.5%) | 100.2→100.9 (+0.7%) | 1.66→1.69 (+1.5%) | 24.1→24.8 (+2.6%) | 9.0 / 19.5 | 1,604,666→1,604,666 | 0 |
| `ui_tab_picker.png 5` | 12.01→12.17 (+1.4%) | 135.4→136.0 (+0.5%) | 2.20→2.19 (-0.6%) | 31.1→30.6 (-1.5%) | 10.5 / 22.2 | 2,167,528→2,167,528 | 0 |
| `ui_tab_picker.png -2` | 0.68→0.77 (+13.6%) | 6.7→6.7 (-0.6%) | 0.68→0.56 (-17.5%) | 6.7→6.2 (-8.6%) | 5.5 / 6.4 | 57,718→58,895 | 0 |
| `diagram_sequence_dark.png 2` | 17.13→16.74 (-2.2%) | 66.7→65.0 (-2.5%) | 3.26→3.48 (+6.6%) | 23.8→24.0 (+0.9%) | 13.6 / 25.6 | 1,183,176→1,183,176 | 0 |
| `diagram_sequence_dark.png 4` | 52.06→53.74 (+3.2%) | 208.1→212.7 (+2.3%) | 8.82→8.79 (-0.3%) | 50.3→50.6 (+0.5%) | 21.4 / 37.5 | 3,439,424→3,439,424 | 0 |
| `diagram_sequence_dark.png 5` | 79.43→79.79 (+0.5%) | 312.1→308.6 (-1.1%) | 12.37→12.44 (+0.6%) | 68.6→67.4 (-1.7%) | 26.4 / 43.7 | 4,704,094→4,704,094 | 0 |
| `diagram_sequence_dark.png -2` | 4.53→4.59 (+1.2%) | 17.3→16.0 (-7.4%) | 1.62→1.84 (+13.8%) | 12.7→12.9 (+1.4%) | 11.0 / 17.4 | 150,264→150,699 | 0 |
| `logo_eof_softalpha.png 2` | 1.51→1.50 (-0.7%) | 12.5→12.4 (-1.0%) | 1.31→1.18 (-10.0%) | 7.1→6.8 (-3.9%) | 5.6 / 8.5 | 220,744→220,744 | 0 |
| `oversize_c4_components.png -2` | 32.55→31.73 (-2.5%) | 89.7→84.5 (-5.7%) | 6.19→6.34 (+2.5%) | 50.9→52.8 (+3.8%) | 56.2 / 69.4 | 451,681→451,681 | 0 |
| `oversize_c4_components.png -5` | 24.93→25.77 (+3.4%) | 72.0→70.0 (-2.7%) | 5.64→5.95 (+5.5%) | 52.2→52.5 (+0.6%) | 55.4 / 66.1 | 151,400→152,163 | 0 |
| **Non-tiny sum (11 cases)** | **235.59→237.66 (+0.9%)** | **1049.6→1042.1 (-0.7%)** | **44.63→45.30 (+1.5%)** | **338.6→339.8 (+0.4%)** | — | — | **0** |

### db2661c: Vertical pass: fuse final 6-tap tile block into emit_8px_f32 (vert_acc6_emit_tile)
- **Commit:** `db2661c` (parent `c3d7db4`) | **Status:** no measurable effect (reverted) | **Rounds:** 9 alternating | **1T==8T identical:** True | **Total pixel diffs:** 0
- **Notes:** 9-round confirmation within A/A noise overall (1T rs -1.2%, 8T rs -0.6%, 8T wall +1.3%; oversize -5 +1.7% 1T / +7.6% 8T); reverted in 72bf102.

| Image & Factor | 1T rs before→after (ms) | 1T wall before→after (ms) | 8T rs before→after (ms) | 8T wall before→after (ms) | Peak RSS 1T/8T (MiB) | File size before→after (B) | Pixel diffs |
|---|---:|---:|---:|---:|---:|---:|---:|
| `icon_favicon16.png 2` | 0.04→0.04 (+0.0%) | 2.1→2.1 (+1.3%) | 0.04→0.04 (-2.6%) | 2.1→2.1 (-0.1%) | 5.5 / 5.5 | 2,392→2,392 | 0 |
| `icon_favicon16.png 5` | 0.08→0.07 (-3.9%) | 2.3→2.4 (+4.8%) | 0.07→0.08 (+8.1%) | 2.3→2.4 (+5.5%) | 5.5 / 5.6 | 8,804→8,804 | 0 |
| `ui_tab_picker.png 2` | 2.70→2.68 (-0.9%) | 29.2→28.9 (-1.0%) | 0.92→0.80 (-12.6%) | 11.3→10.8 (-4.1%) | 5.6 / 12.1 | 486,547→486,547 | 0 |
| `ui_tab_picker.png 4` | 8.06→8.11 (+0.6%) | 99.6→100.1 (+0.5%) | 1.66→1.78 (+6.9%) | 23.9→24.1 (+0.6%) | 9.0 / 19.5 | 1,604,666→1,604,666 | 0 |
| `ui_tab_picker.png 5` | 11.91→12.13 (+1.9%) | 134.6→135.3 (+0.6%) | 2.33→2.40 (+3.0%) | 33.4→32.2 (-3.6%) | 10.5 / 22.3 | 2,167,528→2,167,528 | 0 |
| `ui_tab_picker.png -2` | 0.65→0.64 (-1.5%) | 6.6→6.5 (-1.9%) | 0.66→0.65 (-1.1%) | 6.5→6.5 (+0.7%) | 5.5 / 5.5 | 57,718→57,718 | 0 |
| `diagram_sequence_dark.png 2` | 16.39→16.31 (-0.5%) | 64.1→64.2 (+0.3%) | 4.06→3.68 (-9.4%) | 25.1→25.2 (+0.4%) | 13.6 / 25.4 | 1,183,176→1,183,176 | 0 |
| `diagram_sequence_dark.png 4` | 53.45→52.68 (-1.4%) | 210.5→208.5 (-1.0%) | 8.51→8.52 (+0.1%) | 49.5→50.7 (+2.4%) | 21.4 / 37.5 | 3,439,424→3,439,424 | 0 |
| `diagram_sequence_dark.png 5` | 79.72→78.56 (-1.5%) | 309.7→306.7 (-0.9%) | 15.34→14.82 (-3.4%) | 79.1→79.5 (+0.5%) | 26.5 / 43.4 | 4,704,094→4,704,094 | 0 |
| `diagram_sequence_dark.png -2` | 4.29→4.19 (-2.4%) | 16.0→16.0 (-0.2%) | 1.68→1.67 (-0.7%) | 13.8→13.3 (-3.3%) | 11.0 / 16.7 | 150,264→150,264 | 0 |
| `logo_eof_softalpha.png 2` | 1.55→1.49 (-3.9%) | 12.5→12.4 (-0.8%) | 1.40→1.57 (+12.2%) | 7.4→7.1 (-3.8%) | 5.6 / 8.4 | 220,744→220,744 | 0 |
| `oversize_c4_components.png -2` | 30.99→29.85 (-3.7%) | 82.0→81.4 (-0.8%) | 6.45→6.41 (-0.6%) | 56.0→58.8 (+5.1%) | 56.3 / 69.3 | 451,681→451,681 | 0 |
| `oversize_c4_components.png -5` | 23.98→24.37 (+1.7%) | 64.2→67.7 (+5.5%) | 5.38→5.79 (+7.6%) | 53.6→56.0 (+4.6%) | 55.6 / 63.8 | 151,400→151,400 | 0 |
| **Non-tiny sum (11 cases)** | **233.68→230.99 (-1.1%)** | **1029.0→1027.8 (-0.1%)** | **48.39→48.08 (-0.6%)** | **359.5→364.3 (+1.3%)** | — | — | **0** |

### 72bf102 vs 9efd16e: Cumulative end-to-end: Final HEAD (72bf102) vs Baseline (9efd16e), 9 alternating rounds
- **Commit:** `72bf102 vs 9efd16e` (parent `9efd16e`) | **Status:** cumulative final | **Rounds:** 9 alternating | **1T==8T identical:** True | **Total pixel diffs:** 7637
- **Notes:** Non-tiny sum: 1T rs 270.86->236.70 ms (-12.6%), 1T wall 1092.9->1038.7 ms (-5.0%), 8T rs 49.55->44.68 ms (-9.8%), 8T wall 353.9->347.5 ms (-1.8%); 7,637 pixels changed (all from e9f781d, max diff 1).

| Image & Factor | 1T rs before→after (ms) | 1T wall before→after (ms) | 8T rs before→after (ms) | 8T wall before→after (ms) | Peak RSS 1T/8T (MiB) | File size before→after (B) | Pixel diffs |
|---|---:|---:|---:|---:|---:|---:|---:|
| `icon_favicon16.png 2` | 0.04→0.04 (-7.5%) | 2.2→2.1 (-3.7%) | 0.04→0.04 (-2.6%) | 2.2→2.0 (-8.6%) | 5.5 / 5.5 | 2,392→2,392 | 0 |
| `icon_favicon16.png 5` | 0.07→0.07 (-1.3%) | 2.4→2.3 (-4.5%) | 0.07→0.08 (+9.6%) | 2.3→2.3 (+1.1%) | 5.5 / 5.6 | 8,804→8,804 | 0 |
| `ui_tab_picker.png 2` | 2.92→2.65 (-9.2%) | 28.9→28.8 (-0.2%) | 0.91→0.96 (+5.8%) | 11.5→11.7 (+1.5%) | 5.6 / 12.0 | 486,544→486,547 | 4 |
| `ui_tab_picker.png 4` | 8.91→8.15 (-8.5%) | 101.3→100.4 (-0.9%) | 1.87→1.73 (-7.6%) | 25.0→25.2 (+0.5%) | 9.0 / 19.4 | 1,604,669→1,604,666 | 7 |
| `ui_tab_picker.png 5` | 13.02→11.94 (-8.3%) | 136.3→134.6 (-1.3%) | 2.49→2.23 (-10.7%) | 31.0→29.7 (-3.9%) | 10.5 / 22.3 | 2,167,530→2,167,528 | 9 |
| `ui_tab_picker.png -2` | 0.77→0.67 (-14.0%) | 6.7→6.5 (-2.3%) | 0.78→0.66 (-16.0%) | 6.6→6.3 (-3.6%) | 5.6 / 5.6 | 57,723→57,718 | 125 |
| `diagram_sequence_dark.png 2` | 17.86→16.76 (-6.2%) | 66.2→65.5 (-1.2%) | 3.67→3.46 (-5.7%) | 24.0→23.6 (-1.7%) | 13.6 / 25.6 | 1,183,177→1,183,176 | 4 |
| `diagram_sequence_dark.png 4` | 59.68→52.52 (-12.0%) | 216.9→208.2 (-4.0%) | 9.60→8.87 (-7.6%) | 51.7→51.5 (-0.3%) | 21.4 / 37.4 | 3,439,400→3,439,424 | 29 |
| `diagram_sequence_dark.png 5` | 92.56→81.89 (-11.5%) | 325.8→314.3 (-3.5%) | 14.49→12.66 (-12.6%) | 72.2→68.9 (-4.6%) | 26.5 / 43.6 | 4,704,069→4,704,094 | 25 |
| `diagram_sequence_dark.png -2` | 5.16→4.32 (-16.3%) | 16.8→16.4 (-2.5%) | 1.71→1.63 (-4.6%) | 12.9→13.2 (+2.1%) | 11.0 / 16.7 | 150,264→150,264 | 2 |
| `logo_eof_softalpha.png 2` | 1.53→1.56 (+1.8%) | 12.7→12.7 (+0.5%) | 1.33→1.29 (-2.4%) | 7.2→7.0 (-2.7%) | 5.6 / 8.5 | 220,744→220,744 | 0 |
| `oversize_c4_components.png -2` | 40.76→31.07 (-23.8%) | 102.0→82.5 (-19.1%) | 7.38→6.20 (-16.1%) | 59.0→55.8 (-5.5%) | 56.2 / 69.3 | 451,697→451,681 | 7428 |
| `oversize_c4_components.png -5` | 27.69→25.18 (-9.1%) | 79.3→68.8 (-13.2%) | 5.33→5.00 (-6.2%) | 52.8→54.7 (+3.5%) | 55.4 / 63.8 | 151,400→151,400 | 4 |
| **Non-tiny sum (11 cases)** | **270.86→236.70 (-12.6%)** | **1092.9→1038.7 (-5.0%)** | **49.55→44.68 (-9.8%)** | **353.9→347.5 (-1.8%)** | — | — | **7637** |

## Correctness Verification (Final `72bf102`)

- `blood check`: `ok: check`
- `blood lint src/`: `ok: 0 lint findings`
- `blood test`: `67/67 passed, 0 failed`
- `unsafe` audit: `0` occurrences in `src/`
- `scripts/invalid_inputs.py bin/blood_lanczos`: `38 cases, 0 FAILED`
- `scripts/run_factors.py` (all 4 testdata dirs): `472 cases: 457 ok, 15 refused as expected, 0 FAILED`
- `ulimit -v 4000000; scripts/compare_pillow.py`: `457 comparisons, 30 FAILED` — **exact same 30 misses** as baseline `9efd16e` (worst max abs diff `3`, worst mean `0.7750`, worst `% > 1` `7.5000%`). On opaque `-2` images, round-to-nearest-even (`e9f781d`) slightly reduced mean diff vs Pillow (e.g. `syn_gradient_256 -2`: `0.3823 -> 0.1509`, `oversize_c4_components -2`: `0.0049 -> 0.0045`, `ui_tab_picker -2`: `0.0915 -> 0.0911`).
- `1T == 8T` output byte-identity: **13/13 benchmark cases SHA-256 byte-identical**.

## Pixel Changes Per Commit

- **All kept zero-diff commits (`b18728d`, `9af7f3c`, `2d8476d`):** `0` pixels changed (100% byte-identical outputs).
- **Reverted commit `84060d8` (dual vertical accumulators, reverted in `fd06ec3`):** `2,276` pixels changed across the 13 benchmark cases (reverted, so `0` net effect).
- **Kept commit `e9f781d` (opaque SIMD round-to-nearest-even `clamp(v, 0, 255) + BIAS`):** `7,637` pixels changed out of ~122M benchmark pixels (`0.006%`), **max abs diff = 1** everywhere (exact even half-integer ties `2k + 0.5` rounding to `2k` instead of `2k + 1`):
  - `icon_favicon16.png` (`2`, `5`): `0`, `0`
  - `logo_eof_softalpha.png` (`2`): `0` (translucent path unchanged)
  - `ui_tab_picker.png` (`2`, `4`, `5`, `-2`): `4`, `7`, `9`, `125`
  - `diagram_sequence_dark.png` (`2`, `4`, `5`, `-2`): `4`, `29`, `25`, `2`
  - `oversize_c4_components.png` (`-2`, `-5`): `7,428` (out of 4,348,080 = `0.17%`), `4`
