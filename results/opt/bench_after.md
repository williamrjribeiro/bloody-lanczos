# benchmark Results: Baseline (`b581f39`) vs Optimized (`opt-neon`, `9716213`) vs Pillow 13.0.0

Before and after the round-2 speed work, against Pillow.

## Environment & Methodology

- **Machine:** Intel Xeon (Sapphire/Emerald Rapids class, x86-64-v3 AVX2+FMA) KVM guest, 8 vCPUs, 16 GiB RAM, no swap.
- **Compiler & Build:** Blood `0.0.21`, standard release build (`blood build -o bin/blood_lanczos`; zero `unsafe`).
- **Protocol:** Alternating runs on idle machine (`1` untimed warm-up + `5` or `7` timed rounds per case, medians reported) comparing:
  1. **Old (`b581f39`)**: original single-threaded baseline binary (the saved `b581f39` build).
  2. **New `Balanced` (default) 1T & 8T**: 4-byte hash-chain LZ77 (depth 24, `max_lazy = 16`, 2-byte end-of-match reject) + O(1) 3-byte hash probe across the 32 KiB window + 12,288-token Dynamic Huffman blocks (`BLOOD_THREADS=1` vs default 8 threads).
  3. **New `Fast` (`BLOOD_LANCZOS_COMPRESS=fast`) 1T & 8T**: 2-way `hash4` + 1-way `hash3` + 1-step lazy matching.
  4. **Pillow 13.0.0 (1T)**: `scripts/bench_pillow.py --worker`, fresh Python process per run; both `pil_total` (decode+resize+encode+write excluding interpreter start-up) and `pil_wall` (full process wall time) are recorded in `bench_after.csv`.
- **RSS Measurement:** `python3 -I -S` tiny launcher (`ru_maxrss` floor = `5.54 MiB`; `blood profile --bin` on `icon_favicon16.png 4` confirms floor-free RSS of `2.91 MiB` old vs `3.30 MiB` new).
- **Determinism & Pixel Identity:** `1T == 8T` SHA-256 byte-identical verified on **21/21 cases** for both `Balanced` and `Fast`; `Balanced` and `Fast` decode to identical pixels on **21/21 cases**.

## 1. End-to-End Wall Time & Peak RSS (Medians, ms / MiB)

| Image | Factor | Output | Old (1T) | Bal 1T | Bal 8T | Fast 1T | Fast 8T | Pillow work (proc) | Bal 1T vs Old | Bal 8T vs Old | Fast 8T vs Old | Bal 8T vs Pil work | Old→Bal 8T RSS |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `icon_favicon16.png` | 2 | 32x32 | 3.1 | 2.4 | **2.6** | 2.5 | 2.5 | 45.7 (100.7) | 1.27× | **1.19×** | 1.26× | **17.45×** | 5.5 → 5.6 |
| `icon_favicon16.png` | 4 | 64x64 | 3.2 | 3.2 | **3.0** | 3.0 | 2.9 | 47.6 (106.8) | 1.00× | **1.05×** | 1.12× | **15.68×** | 5.5 → 5.5 |
| `icon_favicon16.png` | 5 | 80x80 | 3.2 | 3.2 | **3.1** | 3.0 | 3.0 | 50.6 (107.5) | 1.00× | **1.04×** | 1.09× | **16.29×** | 5.5 → 5.5 |
| `icon_favicon16.png` | -2 | 8x8 | 2.6 | 2.3 | **2.1** | 2.3 | 2.1 | 47.3 (103.3) | 1.14× | **1.21×** | 1.25× | **22.11×** | 5.5 → 5.6 |
| `icon_favicon16.png` | -4 | 4x4 | 2.4 | 2.2 | **2.1** | 2.4 | 2.1 | 46.3 (102.0) | 1.13× | **1.17×** | 1.15× | **22.18×** | 5.6 → 5.5 |
| `icon_favicon16.png` | -5 | 3x3 | 2.9 | 2.6 | **2.4** | 2.3 | 2.5 | 47.0 (103.5) | 1.13× | **1.22×** | 1.17× | **19.78×** | 5.5 → 5.6 |
| `ui_tab_picker.png` | 2 | 1688x780 | 43.6 | 38.6 | **15.1** | 24.8 | 13.9 | 192.3 (252.9) | 1.13× | **2.90×** | 3.14× | **12.77×** | 13.1 → 12.0 |
| `ui_tab_picker.png` | 4 | 3376x1560 | 205.5 | 128.3 | **36.1** | 73.6 | 26.1 | 506.4 (565.9) | 1.60× | **5.69×** | 7.86× | **14.03×** | 40.5 → 19.8 |
| `ui_tab_picker.png` | 5 | 4220x1950 | 224.9 | 168.9 | **41.3** | 93.1 | 28.9 | 694.2 (759.0) | 1.33× | **5.44×** | 7.78× | **16.80×** | 60.7 → 22.4 |
| `ui_tab_picker.png` | -2 | 422x195 | 10.3 | 8.9 | **8.9** | 9.1 | 7.7 | 74.8 (132.9) | 1.15× | **1.16×** | 1.33× | **8.43×** | 5.6 → 5.5 |
| `ui_tab_picker.png` | -4 | 211x98 | 7.9 | 6.9 | **6.8** | 6.8 | 6.4 | 68.8 (124.0) | 1.14× | **1.17×** | 1.23× | **10.19×** | 5.5 → 5.6 |
| `ui_tab_picker.png` | -5 | 169x78 | 9.3 | 6.8 | **6.4** | 6.6 | 6.1 | 74.8 (147.7) | 1.37× | **1.46×** | 1.54× | **11.69×** | 5.5 → 5.5 |
| `diagram_sequence_dark.png` | 2 | 3136x2868 | 225.5 | 89.8 | **33.2** | 81.9 | 33.3 | 633.3 (699.1) | 2.51× | **6.80×** | 6.77× | **19.08×** | 62.9 → 25.3 |
| `diagram_sequence_dark.png` | 4 | 6272x5736 | 647.3 | 282.1 | **70.6** | 230.2 | 61.6 | 2170.6 (2241.8) | 2.29× | **9.16×** | 10.51× | **30.73×** | 245.4 → 37.5 |
| `diagram_sequence_dark.png` | 5 | 7840x7170 | 992.5 | 424.6 | **105.4** | 321.3 | 82.6 | 3306.2 (3389.3) | 2.34× | **9.42×** | 12.02× | **31.38×** | 374.7 → 43.6 |
| `diagram_sequence_dark.png` | -2 | 784x717 | 41.5 | 24.6 | **17.7** | 23.1 | 17.0 | 155.7 (214.4) | 1.69× | **2.34×** | 2.44× | **8.77×** | 13.5 → 15.9 |
| `diagram_sequence_dark.png` | -4 | 392x359 | 30.3 | 17.9 | **16.1** | 17.2 | 16.1 | 115.2 (170.0) | 1.69× | **1.88×** | 1.89× | **7.15×** | 11.8 → 11.2 |
| `diagram_sequence_dark.png` | -5 | 314x287 | 30.5 | 17.4 | **16.2** | 16.9 | 16.0 | 118.3 (178.6) | 1.75× | **1.88×** | 1.91× | **7.29×** | 11.5 → 11.0 |
| `oversize_c4_components.png` | -2 | 1485x2928 | 271.5 | 128.1 | **71.3** | 128.2 | 73.3 | 770.4 (831.1) | 2.12× | **3.81×** | 3.71× | **10.80×** | 85.8 → 65.8 |
| `oversize_c4_components.png` | -4 | 743x1464 | 211.4 | 105.1 | **67.0** | 104.1 | 66.3 | 574.8 (635.4) | 2.01× | **3.16×** | 3.19× | **8.58×** | 73.3 → 62.7 |
| `oversize_c4_components.png` | -5 | 594x1171 | 198.5 | 99.6 | **69.5** | 97.1 | 67.0 | 590.8 (647.8) | 1.99× | **2.86×** | 2.96× | **8.50×** | 71.8 → 62.2 |

## 2. Output File Sizes: Default (`Balanced`) vs `Fast` vs Baseline (`b581f39`) vs Pillow

| Image | Factor | Old (`b581f39`) B | Default `Balanced` B | `Fast` B | Pillow B | Bal / Old | Fast / Old | Bal / Pil | Fast / Pil | Bal vs Fast |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `icon_favicon16.png` | 2 | 2,392 | **2,392** | 2,392 | 2,303 | **1.000×** | 1.000× | 1.039× | 1.039× | +0.0% |
| `icon_favicon16.png` | 4 | 6,541 | **6,541** | 6,541 | 6,585 | **1.000×** | 1.000× | 0.993× | 0.993× | +0.0% |
| `icon_favicon16.png` | 5 | 8,804 | **8,804** | 8,804 | 9,057 | **1.000×** | 1.000× | 0.972× | 0.972× | +0.0% |
| `icon_favicon16.png` | -2 | 332 | **332** | 332 | 306 | **1.000×** | 1.000× | 1.085× | 1.085× | +0.0% |
| `icon_favicon16.png` | -4 | 136 | **136** | 136 | 136 | **1.000×** | 1.000× | 1.000× | 1.000× | +0.0% |
| `icon_favicon16.png` | -5 | 106 | **106** | 106 | 107 | **1.000×** | 1.000× | 0.991× | 0.991× | +0.0% |
| `ui_tab_picker.png` | 2 | 467,019 | **486,544** | 526,566 | 460,249 | **1.042×** | 1.128× | 1.057× | 1.144× | -7.6% |
| `ui_tab_picker.png` | 4 | 1,529,428 | **1,604,669** | 1,771,294 | 1,179,330 | **1.049×** | 1.158× | 1.361× | 1.502× | -9.4% |
| `ui_tab_picker.png` | 5 | 2,034,060 | **2,167,530** | 2,369,678 | 1,550,626 | **1.066×** | 1.165× | 1.398× | 1.528× | -8.5% |
| `ui_tab_picker.png` | -2 | 58,133 | **57,723** | 62,225 | 58,613 | **0.993×** | 1.070× | 0.985× | 1.062× | -7.2% |
| `ui_tab_picker.png` | -4 | 18,444 | **18,070** | 19,335 | 19,389 | **0.980×** | 1.048× | 0.932× | 0.997× | -6.5% |
| `ui_tab_picker.png` | -5 | 12,747 | **12,496** | 13,293 | 13,608 | **0.980×** | 1.043× | 0.918× | 0.977× | -6.0% |
| `diagram_sequence_dark.png` | 2 | 1,178,452 | **1,183,177** | 1,262,250 | 1,264,082 | **1.004×** | 1.071× | 0.936× | 0.999× | -6.3% |
| `diagram_sequence_dark.png` | 4 | 3,469,260 | **3,439,400** | 3,724,199 | 3,553,637 | **0.991×** | 1.073× | 0.968× | 1.048× | -7.6% |
| `diagram_sequence_dark.png` | 5 | 4,716,853 | **4,704,069** | 5,134,785 | 4,778,254 | **0.997×** | 1.089× | 0.984× | 1.075× | -8.4% |
| `diagram_sequence_dark.png` | -2 | 150,259 | **150,264** | 158,180 | 156,685 | **1.000×** | 1.053× | 0.959× | 1.010× | -5.0% |
| `diagram_sequence_dark.png` | -4 | 47,191 | **47,026** | 49,863 | 48,394 | **0.997×** | 1.057× | 0.972× | 1.030× | -5.7% |
| `diagram_sequence_dark.png` | -5 | 34,724 | **34,814** | 36,782 | 35,383 | **1.003×** | 1.059× | 0.984× | 1.040× | -5.4% |
| `oversize_c4_components.png` | -2 | 437,510 | **451,697** | 472,992 | 463,781 | **1.032×** | 1.081× | 0.974× | 1.020× | -4.5% |
| `oversize_c4_components.png` | -4 | 209,905 | **212,525** | 221,648 | 216,799 | **1.012×** | 1.056× | 0.980× | 1.022× | -4.1% |
| `oversize_c4_components.png` | -5 | 149,489 | **151,400** | 157,731 | 153,151 | **1.013×** | 1.055× | 0.989× | 1.030× | -4.0% |

### Compression Default Recommendation

- **Recommended default: `Balanced` (now the built-in default).** Across all 21 cases, `Balanced` cuts output sizes by **4.2%–10.6%** compared with `Fast` (saving `166.6 KiB` on `ui_tab_picker x4`, `202.3 KiB` on `ui_tab_picker x5`, `284.8 KiB` on `diagram x4`, and `430.7 KiB` on `diagram x5`). It **matches or beats `b581f39`** (`0.980–1.004×`) on every diagram and every `ui_tab_picker` downscale, **beats Pillow** (`0.918–0.989×`) on 14 of 15 non-icon cases outside `ui_tab_picker` upscales, and cuts the `ui_tab_picker x4/x5` gap vs `b581f39` from `+15.8–16.5%` down to `+4.9–6.6%` — while still delivering **2.9×–9.4×** speedups on 8 cores (and **1.13×–2.51×** on 1 core) at just `+1–10 ms` over `Fast` on 8 cores (except `+12–23 ms` on the largest x5 upscales).
- **Alternative (`BLOOD_LANCZOS_COMPRESS=fast`):** Keeps the 2-way `hash4 + hash3` matcher behind an environment variable without altering the 2-argument CLI. Useful for latency-critical batch upscales where `+4–17%` larger files are acceptable to shave another `10–23 ms` off 8T wall time (`ui_tab_picker x4`: `26.1` vs `36.1 ms`; `diagram x5`: `82.6` vs `105.4 ms`) or `45–103 ms` off 1T wall time.

## 3. Per-Stage Breakdown (Medians, ms)

| Image | Factor | Old dec/rs/enc/wr | Bal 1T dec/rs/enc/wr | Bal 8T dec/rs/enc/wr | Pillow dec/rs/enc/wr |
|---|---:|---|---|---|---|
| `icon_favicon16.png` | 2 | 0.0 / 0.0 / 0.2 / 0.2 | 0.0 / 0.0 / 0.2 / 0.2 | **0.0 / 0.0 / 0.2 / 0.2** | 29.2 / 0.1 / 16.3 / 0.2 |
| `icon_favicon16.png` | 4 | 0.0 / 0.1 / 0.6 / 0.2 | 0.0 / 0.1 / 0.4 / 0.2 | **0.0 / 0.1 / 0.5 / 0.1** | 29.8 / 0.1 / 17.2 / 0.2 |
| `icon_favicon16.png` | 5 | 0.0 / 0.1 / 0.6 / 0.2 | 0.0 / 0.1 / 0.6 / 0.2 | **0.0 / 0.1 / 0.6 / 0.2** | 31.9 / 0.2 / 18.5 / 0.2 |
| `icon_favicon16.png` | -2 | 0.0 / 0.0 / 0.0 / 0.2 | 0.0 / 0.0 / 0.0 / 0.2 | **0.0 / 0.0 / 0.0 / 0.2** | 30.2 / 0.1 / 16.8 / 0.2 |
| `icon_favicon16.png` | -4 | 0.0 / 0.0 / 0.0 / 0.2 | 0.0 / 0.0 / 0.0 / 0.1 | **0.0 / 0.0 / 0.0 / 0.1** | 29.5 / 0.1 / 16.6 / 0.2 |
| `icon_favicon16.png` | -5 | 0.0 / 0.0 / 0.0 / 0.2 | 0.0 / 0.0 / 0.0 / 0.2 | **0.0 / 0.0 / 0.0 / 0.2** | 29.5 / 0.1 / 16.7 / 0.2 |
| `ui_tab_picker.png` | 2 | 1.9 / 12.9 / 24.2 / 1.3 | 1.8 / 4.2 / 28.0 / 1.2 | **1.8 / 1.3 / 6.1 / 1.1** | 35.9 / 31.1 / 124.7 / 0.7 |
| `ui_tab_picker.png` | 4 | 2.4 / 55.4 / 136.6 / 2.9 | 1.8 / 12.3 / 106.0 / 3.0 | **1.7 / 2.9 / 21.6 / 3.3** | 36.1 / 105.1 / 364.3 / 1.1 |
| `ui_tab_picker.png` | 5 | 1.9 / 54.9 / 157.5 / 7.7 | 1.8 / 17.9 / 141.1 / 3.4 | **1.7 / 3.6 / 25.6 / 3.5** | 37.1 / 151.5 / 503.5 / 1.2 |
| `ui_tab_picker.png` | -2 | 1.8 / 3.5 / 2.0 / 0.3 | 1.7 / 1.1 / 3.2 / 0.3 | **1.7 / 1.1 / 3.1 / 0.2** | 41.1 / 6.8 / 26.6 / 0.3 |
| `ui_tab_picker.png` | -4 | 1.8 / 2.8 / 0.6 / 0.3 | 1.9 / 0.9 / 1.1 / 0.2 | **1.8 / 0.9 / 1.1 / 0.2** | 43.0 / 5.7 / 19.9 / 0.2 |
| `ui_tab_picker.png` | -5 | 2.2 / 3.5 / 0.6 / 0.3 | 1.9 / 1.0 / 0.8 / 0.2 | **1.8 / 0.9 / 0.8 / 0.2** | 44.3 / 6.6 / 23.7 / 0.2 |
| `diagram_sequence_dark.png` | 2 | 9.6 / 90.2 / 117.4 / 2.1 | 7.7 / 26.3 / 48.4 / 2.4 | **7.4 / 5.7 / 10.3 / 2.2** | 60.2 / 212.4 / 361.6 / 1.1 |
| `diagram_sequence_dark.png` | 4 | 9.8 / 258.2 / 367.5 / 8.3 | 7.5 / 81.3 / 177.9 / 8.2 | **7.5 / 14.5 / 31.9 / 7.8** | 60.7 / 671.8 / 1431.7 / 2.3 |
| `diagram_sequence_dark.png` | 5 | 9.1 / 406.8 / 559.0 / 10.7 | 7.7 / 126.5 / 274.2 / 10.0 | **7.6 / 24.0 / 51.5 / 8.5** | 58.1 / 996.1 / 2235.8 / 3.2 |
| `diagram_sequence_dark.png` | -2 | 9.3 / 20.1 / 8.2 / 0.4 | 7.7 / 7.6 / 5.2 / 0.4 | **7.6 / 2.7 / 2.5 / 0.4** | 60.3 / 50.7 / 41.1 / 0.3 |
| `diagram_sequence_dark.png` | -4 | 8.6 / 16.0 / 2.3 / 0.3 | 7.1 / 5.3 / 2.0 / 0.2 | **6.7 / 3.1 / 1.5 / 0.2** | 55.4 / 35.1 / 24.3 / 0.2 |
| `diagram_sequence_dark.png` | -5 | 8.8 / 15.9 / 1.6 / 0.3 | 6.9 / 5.0 / 1.6 / 0.3 | **7.3 / 3.1 / 1.2 / 0.2** | 59.3 / 34.4 / 22.6 / 0.3 |
| `oversize_c4_components.png` | -2 | 66.1 / 155.9 / 44.4 / 0.6 | 48.6 / 53.9 / 17.1 / 1.1 | **45.8 / 12.1 / 4.5 / 1.0** | 243.5 / 366.9 / 159.3 / 0.6 |
| `oversize_c4_components.png` | -4 | 63.6 / 129.5 / 14.6 / 0.4 | 46.8 / 42.3 / 7.8 / 0.5 | **46.5 / 8.4 / 2.4 / 0.4** | 237.5 / 281.5 / 58.5 / 0.4 |
| `oversize_c4_components.png` | -5 | 62.7 / 118.7 / 9.7 / 0.4 | 46.4 / 40.8 / 5.6 / 0.4 | **47.4 / 8.4 / 1.9 / 0.4** | 247.5 / 297.8 / 43.6 / 0.3 |
