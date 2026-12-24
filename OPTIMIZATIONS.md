# Optimisation log: every trick tried on blood_lanczos, with results

This file is the human-readable record of every speed technique that was tried on this
Lanczos3 PNG resizer, whether it was kept or undone. It is meant to be readable months
later by someone who was not here. Raw per-run numbers live in the benchmark files named
in each section; this file is the ledger that explains them.

- Round 2 (24 Dec 2026, morning): optimisation of the original build. Baseline `b581f39`,
  merged to master as `9efd16e`. Sources: `results/opt/profile_before.md`,
  `results/opt/techniques.md`, `results/opt/bench_after.md`, and the git history.
- Round 3 (24 Dec 2026, from 10:25): ideas from Rust/Zig/C resizers plus compiler
  settings, focused on scaling speed only. Branch `opt-scale`, starting at `9efd16e`.
  Sources: the per-commit messages (each has a before/after table against its direct
  parent) and the compiler-setting benchmark run.

## How to read the numbers

- **Scaling step** ("rs"): the time spent resampling the decoded pixels, printed by
  `BLOOD_LANCZOS_TIMING=1` as `resample_ms`. **Whole command** ("wall"): the time from
  starting the program to its exit, including PNG reading/decoding, scaling, PNG
  compression and writing.
- **1T / 8T**: one thread (`BLOOD_THREADS=1`) and eight threads (the default).
- **Upscale / downscale**: enlarging (factor 2, 4, 5) or shrinking (factor -2, -5). The
  benchmark set is 13 cases: icon (16x16) x2 and x5; ui_tab_picker (844x390) x2, x4, x5,
  -2; diagram_sequence_dark (1568x1434) x2, x4, x5, -2; logo_eof_softalpha x2 (the only
  image with transparency); oversize_c4_components (2970x5856) -2 and -5.
- **"Non-tiny sum"**: the 11 cases other than the two icon cases, added together. It is
  dominated by the large diagram upscales, so one noisy case can move it a lot.
- **Noise**: the same program, run twice, does not give exactly the same time. An
  "A/A run" times one binary against itself to see how big that difference is.
  - Round 3 coder's A/A (Gemini Neon, reported in commit messages): about ±1.9% on 1
    thread and ±1.6% on 8 threads for the non-tiny sum.
  - Supervisor's A/A (compiler-setting run, same binary twice, 5 rounds): non-tiny
    resample sum 0.989x (1T) and 0.964x (8T); median single case 1.008x (1T) and
    0.989x (8T); single cases ranged from 0.92x to 1.12x on 1 thread and 0.86x to
    1.12x on 8 threads. So a single-case change of a few percent is usually noise,
    and even the 8-thread sum can move by about 3-4% with no change at all.
  - Rule used here: a change inside the noise is **"no clear effect"**. A gain in a
    case that the change cannot reach (for example an upscale getting faster from a
    change that only applies to downscales) is treated as noise.
- **Main round-3 figures are the supervisor's independent run** (clean clone, every
  commit built and timed in one alternating session; see "Independent timing of every
  round-3 commit"). Gemini Neon's own per-commit figures are kept beside them and in
  the round-3 entries for comparison.
- **Independent run A/A** (same `9efd16e` binary twice): non-tiny scaling sum +0.6% (1T)
  and +2.3% (8T); downscale sum +2.3% (1T) and +4.7% (8T); single cases up to about 6%
  (1T) and about 10% (8T).
- Signs: negative = faster, positive = slower.

### Terms used below

- **Tap / tap window**: to compute one output pixel, Lanczos3 takes a weighted average of
  several nearby input pixels. Each input pixel used is a *tap*, and its weight comes
  from the Lanczos formula. Enlarging uses 6 taps per axis; shrinking by 2 uses about
  12; shrinking by 5 uses about 30.
- **Horizontal pass / vertical pass**: resizing is done in two steps, first across each
  row, then down each column (or the other way round).
- **Ring buffer**: the horizontal pass writes rows into a small circular buffer that
  holds only the few rows the vertical pass still needs (about 6-30 rows), instead of a
  full-size intermediate image. Old rows are overwritten once they are no longer needed.
- **Row pitch / stride**: the distance in memory from the start of one ring row to the
  next.
- **SIMD**: one CPU instruction working on several numbers at once. `f32x8` means eight
  32-bit floats in one 256-bit (AVX2) register.
- **FMA**: fused multiply-add, the instruction that computes `a*b + c` in one step.
- **Opaque fast path**: a shortcut used when the image has no transparency, skipping the
  alpha handling.
- **Stripe**: a band of output rows handled by one worker thread.
- **DEFLATE**: the compression algorithm inside PNG files. Its match finding is what
  decides file size and much of the encode time.
- **LTO**: link-time optimisation, a compiler option that lets the optimiser see the
  whole program at once.
- **PGO**: profile-guided optimisation, where the compiler uses a recorded run of the
  program to guide code layout.
- **x86-64-v2/v3/v4**: CPU feature levels. v3 includes AVX2 and is the default target;
  v4 adds AVX-512.

## Summary table

Round-3 columns give the supervisor's independent figures first, then Gemini Neon's own
figure in brackets. Both are non-tiny sums against the effective parent unless noted.
"Downscales" = the 4 shrinking cases. Round-2 figures are unchanged.

| # | Technique | Round | Kept / undone | Scaling 1T | Scaling 8T | Whole command 1T / 8T | Commit |
|---|---|---|---|---|---|---|---|
| 1 | SIMD resampler: opacity scan, SIMD premultiply, f32x8 4-row horizontal, fused vertical+unpremultiply | 2 | kept | 1.79x-2.88x faster (vs b581f39) | n/a (1T build) | wall down, e.g. diagram /2 52.2 -> 31.2 ms | d11ae58 |
| 2 | Multi-core parallel resampling | 2 | kept | unchanged (1T path) | 3.8x-9.3x faster vs b581f39 | not recorded on its own | d678b72 |
| 3 | Parallel striped PNG encoder (compression) | 2 | kept, later replaced as default by #10 | n/a (encode) | encode 5.7x-11.1x faster | 8T wall 2.5x-7.8x faster vs b581f39 | 9938d76 |
| 4 | Fused resample + filter + DEFLATE per stripe | 2 | kept | see entry | see entry | 8T wall e.g. diagram x5 129.6 -> 94.3 ms (vs b581f39 999 ms) | e6fb6be |
| 5 | Stride-sampled PNG row filtering (compression) | 2 | kept | encode 1T -15% (diagram x4 166.7 -> 142.0) | encode 8T -6% (31.6 -> 29.6) | 8T wall -4% to -12% | 83464d1 |
| 6 | Direct strided RGB8 decode (PNG read) | 2 | kept | decode -27% to -32% on oversize | same | not separated from other changes | d3b16fd |
| 7 | L2-hot DEFLATE chunks (compression) | 2 | kept | 1T wall -5% to -14% | 8T wall -3% to -9% | see left | 13e0774 |
| 8 | Stripe cap 16, skip first-chunk zeroing | 2 | kept | 1T wall -1% to -5% | 8T wall -10% on diagram x5, ~0% elsewhere | see left | e345760 |
| 9 | Work-stealing stripe dispatch (compression) | 2 | kept | n/a | 8T wall -1.7% to -9.6% | see left | 3fa73ab |
| 10 | Balanced DEFLATE default (compression) | 2 | kept as default | slower than Fast | 8T wall +6% to +42% vs Fast | files 4.2%-10.6% smaller than Fast | 9716213 |
| 11 | Whole-number (i16 fixed-point) maths | 2 | undone | 2.5x-3.1x slower | 2.5x-3.1x slower | slower | not committed (tested, reverted) |
| 12 | Pre-packed SIMD tap weights | 2 | undone | 0.964x-0.998x (no clear gain) | not recorded | not recorded | not committed (tested, reverted) |
| 13 | LZ77 miss-skip (compression) | 2 | undone | ~0-2% | ~0-2% | files +1.5% on ui | not committed (tested, reverted) |
| 14 | Round-2 `--lto thin` | 2 | not adopted | 0.985x-1.009x | 1.026x-1.099x | see left | build flag only |
| 15 | Vertical: pre-sliced 6/4/1-tap accumulation for n != 6 | 3 | kept (confirmed on 1T downscales) | -0.9% / down -5.2% [G: +0.6%, down -1.8%] | +1.0% / down +0.8% [G: +0.3%, down -6.2%] | -0.2% / -0.8% [G: +1.2% / +0.7%] | b18728d |
| 16 | Vertical: hoist opaque check out of vert_emit_6 loop | 3 | undone | +6.0% [G: +12.8%] | +3.0% [G: +6.6%] | +2.3% / +1.0% [G: +4.8% / -1.1%] | ad0fee8, reverted by fe3af9b |
| 17 | Vertical: separate opaque 6-tap kernel | 3 | undone | +5.1% [G: +3.8%] | +3.9% [G: +6.1%] | +0.8% / +1.0% [G: -0.2% / +1.2%] | 32315d3, reverted by 5a799f2 |
| 18 | Horizontal: np == 6 specialisation, hoisted bounds checks | 3 | kept (confirmed) | -2.0% / down -3.1% [G: -0.5%, -2 cases -3.9%] | -1.0% / down -4.7% [G: -0.8%, -2 cases -6.6%] | -0.5% / -0.6% [G: +0.2% / +0.3%] | 9af7f3c |
| 19 | Vertical: 2-row fused 6-tap emit | 3 | undone | +6.6% [G: +6.3%] | +6.4% [G: +5.9%] | +1.7% / +0.9% [G: +2.3% / +0.6%] | 173160d, reverted by 79a4bea |
| 20 | Horizontal: 8-row batching for all scales | 3 | undone | -1.5% / down -4.4% [G: +1.3%, down -6.2%] | +2.0% / down +5.7% [G: +0.6%, down -1.6%] | -0.5% / +0.2% [G: +0.7% / -0.7%] | c973c0d, reverted by b9bdc29 |
| 21 | Horizontal: 8-row batching for downscales only | 3 | kept (confirmed on downscales) | +0.5% / down -5.4% [G: -4.8%, down -5.1%] | -1.4% / down -3.7% [G: -1.6%, down -3.1%] | +0.0% / +0.7% [G: -2.6% / -0.1%] | 2d8476d |
| 22 | Ring row pitch padding (+192 B) | 3 | undone | -0.3% [G: +5.8%] | +1.1% [G: -4.0%] | +0.8% / +0.2% [G: +3.5% / +0.5%] | dd5ee03, reverted by cdd637d |
| 23 | Trim exact-zero tap weights | 3 | undone (no clear effect) | +1.2% [G: -1.6%] | +1.4% [G: +1.7%] | +0.3% / +0.3% [G: -2.3% / +0.3%] | dba3b43, reverted by d933656 |
| 24 | Dual accumulators in vertical 6-tap | 3 | undone (no clear effect, 2,276 pixels changed) | -1.6% [G: +1.7%] | +1.0% [G: -2.2%] | +0.3% / +0.8% [G: +1.0% / -1.2%] | 84060d8, reverted by fd06ec3 |
| 25 | Opaque emit: round-to-nearest-even | 3 | kept (confirmed on upscales; 21,553 pixels changed by 1 over all 457 outputs) | -9.1% [G: -9.3%] | -5.6% [G: -4.4%] | -1.8% / +0.6% [G: -2.0% / -1.9%] | e9f781d |
| 26 | Emit: pack 8 pixels in one 32-byte store | 3 | undone (no clear effect) | -2.0% [G: -1.5%] | -2.4% [G: -0.7%] | -0.3% / -0.5% [G: -1.0% / -0.4%] | 47cbd09, reverted by 7dea8a3 |
| 27 | Staging: unrolled widen_rgb_row_simd | 3 | undone | +0.1% [G: +1.6%] | +1.0% [G: +2.0%] | +0.2% / -0.9% [G: +0.5% / -0.2%] | 9035f11, reverted by 1dc7ed2 |
| 28 | Emit: drop redundant & 255 masks | 3 | undone (no clear effect) | -2.7% [G: -0.8%] | -3.0% [G: +0.2%] | -1.1% / -0.4% [G: +0.5% / +1.5%] | 9def5cd, reverted by 83b45f0 |
| 29 | Parallelism: size fused stripes by max(output, input) bytes | 3 | undone | -0.0% [G: +0.9%] | -1.2% [G: +1.5%] | -0.2% / -1.9% [G: -0.7% / +0.4%] | 4671ee9, reverted by c3d7db4 |
| 30 | Vertical: fuse final 6-tap tile block into emit | 3 | undone (no clear effect) | -1.6% [G: -1.1%] | -2.1% [G: -0.6%] | -0.7% / -1.4% [G: -0.1% / +1.3%] | db2661c, reverted by 72bf102 |
| 31 | Compiler: `--opt 1`, `--opt 2`, `--opt s` | 3 | no change needed | no clear effect | no clear effect | no clear effect | build flag only |
| 32 | Compiler: `--opt z` | 3 | not adopted | no clear effect | no clear effect | 1T wall +3.9%, 8T wall +4.3% | build flag only |
| 33 | Compiler: `--lto thin`, `--lto full` | 3 | not adopted | no clear effect | no clear effect | no clear effect | build flag only |
| 34 | Compiler: `BLOOD_CPU=generic`, `x86-64-v2` | 3 | rejected | ~26x slower | ~19x slower | 1T ~7.5x slower | build setting only |
| 35 | Compiler: `BLOOD_CPU=x86-64-v4`, `native` (AVX-512) | 3 | not adopted (CPU-specific) | -5.5% / -7.6% | -10.4% / -8.5% | 1T -2.6% / -6.0% | build setting only |
| 36 | Compiler: PGO | 3 | not buildable here | not measured | not measured | not measured | build setting only |

Not listed as techniques: `1d7eca9` (benchmark harness script, no code change), the
opaque alpha-lane correctness fix `aeac83d`, and the round-2 documentation commits
(`49231a7`, `e77c628`, `c558dc5`, `a781c76`). `9049833` (before round 2) introduced the
ring of rows and the register-accumulated vertical pass in the first implementation; it
is part of the baseline `b581f39`.

## Round 2: b581f39 to 9efd16e

The round-2 commit messages mostly compare against the baseline `b581f39`, not against
the direct parent, so for several commits the effect of that one commit alone was not
measured separately. Where that is the case it says so. Round 2 also cared about file
size; round 3 does not.

### 1. SIMD resampler (`d11ae58`) - kept

- **What it does**: several changes in one commit. A 4-way unrolled SIMD scan that
  detects fully opaque images cheaply; SIMD conversion of input bytes to floats with
  premultiplication; a 256-bit `f32x8` horizontal pass that handles two taps per step and
  four source rows at a time; pre-sliced loops so the compiler can drop bounds checks; a
  vertical pass fused with unpremultiply (converting back from premultiplied floats to
  bytes), with a dedicated 6-tap kernel for upscales and compact byte packing.
- **Source**: Blood's own `pkg/image/resample` and `pkg/image/resize`
  (https://github.com/anomalyco/blood).
- **Effect**: single-threaded resample vs `b581f39`: ui x2 11.99 -> 6.03 ms (1.99x), ui
  x4 41.35 -> 20.28 (2.04x), diagram x2 82.62 -> 42.60 (1.94x), diagram x4 250.64 ->
  140.28 (1.79x), diagram /2 26.91 -> 9.35 (2.88x), oversize /2 160.18 -> 65.11 (2.46x),
  oversize /4 136.10 -> 51.96 (2.62x). Wall, e.g. diagram /2 52.17 -> 31.17 ms. The
  sub-techniques were not timed one by one; `techniques.md` credits the SIMD
  premultiply with cutting the 17.4 MP /2 premultiply from ~26.9 ms to ~2-3 ms.
- **Pixels**: worst diff vs b581f39 across 448 cases was 1.
- **Why kept**: large, consistent speed-up of the scaling step.

### 2. Multi-core parallel resampling (`d678b72`) - kept

- **What it does**: splits the output rows into bands and resamples them on up to 8
  threads with `std.tasks.PoolTasks`; each worker has its own ring buffer. Small images
  (under 65,536 pixels) stay single-threaded. Also skips the opacity scan for colour
  types that cannot have transparency.
- **Source**: Blood `std.tasks`; the pattern was also seen in
  [zupat/related_post_gen PR #609](https://github.com/zupat/related_post_gen/pull/609).
- **Effect** (resample, vs b581f39 / 1T / 8T): ui x2 13.00 / 6.94 / 3.40 ms (8T 3.82x vs
  base); ui x4 37.39 / 20.83 / 6.34 (5.89x); diagram x2 85.76 / 55.35 / 10.74 (7.98x);
  diagram x4 252.15 / 142.00 / 29.07 (8.67x); diagram /2 19.59 / 9.07 / 3.14 (6.24x);
  oversize /2 154.16 / 62.98 / 16.57 (9.31x); oversize /4 129.69 / 46.88 / 15.00 (8.65x).
  Output is bit-identical between 1 and 8 threads.
- **Why kept**: the biggest single gain on 8 threads.

### 3. Parallel striped PNG encoder (`9938d76`) - kept (compression change)

- **What it does**: splits the image into row stripes, compresses each stripe on its own
  thread with a fast DEFLATE matcher, and joins the stripes with sync-flush blocks and
  combined Adler-32 checksums, so the output is the same on every run.
- **Source**: Blood `std/compress/deflate`, `pkg/image/png`; [maria-rcks/clottr](https://github.com/maria-rcks/clottr).
- **Effect** (encode, vs b581f39 / 1T / 8T): diagram x4 360.46 / 166.67 / 38.43 ms; ui
  x4 107.20 / 53.11 / 10.95 ms. 8T wall vs b581f39 2.5x-7.8x faster. **Files got
  bigger**: size 1.022x-1.162x of b581f39 (e.g. ui x5 1.162x).
- **Why kept**: large encode speed-up; the size cost was later reduced by #10.

### 4. Fused resample + PNG filter + DEFLATE per stripe (`e6fb6be`) - kept

- **What it does**: instead of building the whole resized image, then filtering it, then
  compressing it, each stripe resizes two rows into a tiny buffer, filters them while
  they are still in the CPU cache, and compresses them straight away. This removes two
  full-size buffers (144-225 MB and 108-169 MB on big upscales).
- **Source**: own design on top of the Blood PNG encoder.
- **Effect** (wall vs b581f39 / 1T / 8T): diagram x4 635.8 / 251.9 / 71.9 ms; diagram x5
  999.1 / 349.3 / 94.3 ms; ui x4 159.6 / 74.0 / 26.2 ms. Peak memory: diagram x4 245.4 ->
  56.5 MB, diagram x5 374.8 -> 76.4 MB. Byte-identical to the unfused path. The wall
  figures include the earlier commits.
- **Why kept**: faster and much less memory.

### 5. Stride-sampled PNG row filtering (`83464d1`) - kept (compression change)

- **What it does**: PNG tries 5 filters per row and picks the best. This scores the
  filters only on every 8th row and reuses that choice for the rows in between.
- **Source**: Blood `pkg/image/png/filter`.
- **Effect** vs parent `e6fb6be`: diagram x4 1T encode 166.7 -> 142.0 ms, 8T encode 31.6
  -> 29.6 ms; 8T wall ui x2 12.5 -> 11.0, ui x5 34.5 -> 31.3, diagram x5 94.3 -> 90.2 ms.
  Size unchanged on diagram x4 (1.084x).
- **Why kept**: faster encode at no size cost.

### 6. Direct strided RGB8 decode (`d3b16fd`, fix `aeac83d`) - kept (PNG read change)

- **What it does**: for plain 8-bit RGB PNGs, decodes straight into RGB rows kept in
  place (3 bytes per pixel) instead of expanding to RGBA, and resamples from that; uses
  an 8-row SIMD unfilter that handles alternating Up/Paeth rows.
- **Source**: Blood `pkg/image/png`.
- **Effect**: decode oversize 70.2 -> 54.9 ms (/2), 77.0 -> 52.2 (/4), 72.3 -> 51.6 (/5);
  diagram x4 10.7 -> 7.6 ms. Peak memory oversize /2 85.9 -> 66.9 MB. The wall figures
  in the commit also include earlier commits.
- **Fix `aeac83d`**: set the alpha lanes to 255 in the RGB8 widening and honour the
  opaque flag in a short tail loop (wrong pixels on 1-row RGB8 downscales). A
  correctness fix, not a speed change.
- **Why kept**: decode was the next bottleneck on large downscales.

### 7. L2-hot DEFLATE chunks (`13e0774`) - kept (compression change)

- **What it does**: each stripe streams its filtered rows through one reusable chunk
  buffer of at most 512 KiB that fits in the CPU's L2 cache, and writes literal pairs
  with one 64-bit store.
- **Effect** vs parent `d3b16fd`: 8T wall ui x4 27.7 -> 25.3, diagram x4 76.9 -> 70.5,
  diagram x5 98.7 -> 90.9 ms; 1T wall diagram x2 99.6 -> 85.4 ms. Memory diagram x4
  54.3 -> 38.1 MB. Diagram x4 size 1.084x -> 1.073x of old.
- **Why kept**: faster, less memory, slightly smaller files.

### 8. Stripe cap 16 and no redundant zeroing (`e345760`) - kept (compression change)

- **What it does**: at most 16 stripes (2 per core), and skips zeroing hash tables that
  were just allocated.
- **Effect** vs parent `13e0774`: 8T wall diagram x5 89.7 -> 80.4 ms, ui x2 11.5 -> 10.9,
  diagram x2 29.3 -> 28.4, diagram x4 65.7 -> 66.1; 1T wall diagram x4 236.4 -> 226.9 ms.
- **Why kept**: small gains, no losses beyond noise.

### 9. Work-stealing stripe dispatch (`3fa73ab`) - kept (compression change)

- **What it does**: idle threads take the next unfinished stripe instead of each thread
  getting a fixed share, which helps when stripes take very different times.
- **Source**: [zaydiscold/gyrase](https://github.com/zaydiscold/gyrase) (`src/hunt.blood`).
- **Effect** (8T wall vs parent): ui x2 11.6 -> 10.6, ui x4 23.3 -> 21.6, ui x5 30.7 ->
  28.4, diagram x2 27.1 -> 26.0, diagram x5 78.6 -> 75.2, oversize /2 68.4 -> 67.2 ms.
  Byte-identical output.
- **Why kept**: up to 9.6% faster on 8 threads, no downside.

### 10. Balanced DEFLATE default (`9716213`) - kept as default (compression change)

- **What it does**: replaces the fast matcher with a stronger one (4-byte hash chains
  with lazy matching plus a 3-byte hash over the whole window). The fast matcher stays
  available as `BLOOD_LANCZOS_COMPRESS=fast`.
- **Effect**: files 4.2%-10.6% smaller than Fast (diagram x4 3,722,499 -> 3,439,410 B;
  ui x4 1,771,294 -> 1,604,690 B). Speed cost vs Fast on 8 threads: diagram x4 63.4 ->
  69.8 ms, diagram x5 79.4 -> 88.9 ms, ui x4 23.8 -> 33.7 ms. Final round-2 result vs
  b581f39 (default Balanced, 8T, `bench_after.md`): diagram x4 647.3 -> 70.6 ms (9.16x),
  ui x4 205.5 -> 36.1 ms (5.69x), oversize /2 271.5 -> 71.3 ms (3.81x).
- **Why kept**: round 2 still cared about file size.

### 11. Whole-number (i16 fixed-point) maths - undone, 2.5x-3.1x slower

- **What it does**: store the tap weights as 16-bit whole numbers (Q14) and accumulate
  with the `i16x16.madd` instruction instead of floating-point FMAs.
- **Source**: Blood `pkg/image/resize/split16/{horiz,vert}.blood`.
- **Effect**: 2.5x-3.1x slower than the `f32x8` FMA path; diagram x4 1T resample 89.8 ->
  281.3 ms, 8T 16.3 -> 48.0 ms. The conversion between packed 16-bit lanes and the
  scalar stores cost more than the multiply saved.
- **Status**: tried and reverted during round 2; never committed, so there is no commit
  hash. Recorded in `results/opt/techniques.md` (#14). Round 3 did not retry it.

### 12. Pre-packed SIMD tap weights - undone

- **What it does**: store each pair of tap weights already spread across a SIMD register
  instead of building that register on each use.
- **Source**: [anomalyco/blood-benchmarks](https://github.com/anomalyco/blood-benchmarks) (ray tracer).
- **Effect**: 0.964x-0.998x on 1 thread (neutral or slightly slower); the weight table
  became 4x larger in the L1 cache.
- **Status**: reverted, not committed (`techniques.md` #15).

### 13. LZ77 miss-skip - undone (compression change)

- **What it does**: after many failed match searches, skip every other byte, and insert
  fewer positions into the hash tables.
- **Source**: Blood `std/compress/deflate/encode/fast.blood`.
- **Effect**: about 0-2% speed change, and ui_tab_picker files grew by 1.5%.
- **Status**: reverted, not committed (`techniques.md` #16).

### 14. Round-2 `--lto thin` - tested, not adopted

- Mixed, small effect: 0.985x-1.009x on 1 thread, 1.026x-1.099x on 8 threads
  (`techniques.md` #17). All round-2 tables use plain `blood build`.

### Round-2 ideas evaluated but not implemented

- Literal-only / RLE-only DEFLATE (fpng style): not used, because diagrams and
  screenshots rely on long-distance matches (`techniques.md` #18).
- Memory-mapped file reads: not needed; reading took 0.01-0.49 ms (#19).
- Speculative parallel PNG inflate: not implemented; the compressed stream is
  sequential (#20).

## Round 3: ideas from Rust/Zig/C resizers (branch opt-scale, from 9efd16e)

Each experiment is one commit measured against its direct parent with alternating runs
(1 warm-up + 7 rounds; 9def5cd used a 9-round confirmation). Ideas that did not help
were committed, measured, then undone with a separate revert commit. Figures below are
**Gemini Neon's own measurements**, kept for the record; the supervisor's independent
figures for each commit are in the section after entry 30 and are the main ones.

Research was done by DeepSeek V4.1 Flash Free, reading fast_image_resize, Pillow,
pillow-simd, stb_image_resize2, zimg, avir/lancir, zenresize and a Zig resampler.

Peak memory changed by at most 0.1 MiB in every round-3 commit except the 8-row
batching for all scales (#20), which is noted there. File sizes were unchanged except
where a commit changed pixels.

### 15. Vertical pass: pre-sliced 6/4/1-tap accumulation for n != 6 (`b18728d`) - kept (confirmed on 1 thread downscales by the independent run)

- **What it does**: when the vertical pass needs a tap count other than 6 (mainly
  downscales), it used a generic loop with bounds checks. This replaces it with
  unrolled, pre-sliced kernels for 6, 4 and 1 taps that work on small tiles that fit in
  the L1 cache, keeping the same summation order.
- **Source**: [stb_image_resize2.h](https://github.com/nothings/stb/blob/master/deprecated/stb_image_resize2.h)
  (vertical kernels, ~L10221) and [zimg AVX2](https://github.com/sekrit-twc/zimg/blob/master/src/zimg/resize/x86/resize_impl_avx2.cpp) (~L372-480).
- **Effect**: the 4 downscales: 1T 84.84 -> 83.34 ms (-1.8%), 8T 20.45 -> 19.18 ms
  (-6.2%). Per case 8T: ui -2 -11.8%, diagram -2 -10.3%, oversize -5 -8.4%, oversize -2
  -2.4%. Upscales were slightly slower (8T upscales sum +3.6%; diagram x2 1T +10.8%).
  Non-tiny sum: 1T +0.6%, 8T +0.3%; whole command +1.2% / +0.7%. 0 pixel diffs.
- **Why kept**: consistent gains on downscales, which is where it applies. The overall
  sums show no clear effect.
- **Independent recheck**: all four downscales faster on 1 thread (diagram -2 -6.0%,
  ui -2 -7.8%, oversize -2 -6.2%, oversize -5 -3.6%; downscale sum -5.2%); on 8
  threads the downscale sum was +0.8%, within that run's 8T noise. Non-tiny sum -0.9%
  (1T), +1.0% (8T). Verdict: kept; the 1T downscale gain is clear, no net loss.

### 16. Vertical pass: hoist opaque check out of the vert_emit_6 loop (`ad0fee8`, reverted by `fe3af9b`) - undone

- **What it does**: move the "is this image opaque?" test out of the inner loop of the
  6-tap vertical kernel, so the loop does not branch on it for every group of pixels.
- **Source**: own idea, from looking at the generated assembly.
- **Effect**: opaque upscales got much slower: diagram x5 1T 94.60 -> 122.06 ms
  (+29.0%), ui x5 1T +17.6%; non-tiny sum 1T +12.8%, 8T +6.6%. The transparent
  logo x2 got faster (-12.4% 1T / -7.9% 8T). The revert message blames a bigger
  function and more register pressure in the compiled code. 0 pixel diffs.
- **Why undone**: large regression on opaque upscales.

### 17. Vertical pass: separate opaque 6-tap kernel (`32315d3`, reverted by `5a799f2`) - undone

- **What it does**: a second try at the same goal: a separate copy of the 6-tap kernel
  for opaque images.
- **Source**: own idea, from the assembly.
- **Effect**: non-tiny sum 1T +3.8%, 8T +6.1%; diagram x5 +7.8% 1T / +17.2% 8T. The
  commit says that without the opaque branch the compiler ran the four accumulators one
  after another instead of interleaved. 0 pixel diffs.
- **Why undone**: slower on opaque upscales.

### 18. Horizontal pass: np == 6 specialisation and hoisted bounds checks (`9af7f3c`) - kept (confirmed by the independent run)

- **What it does**: the horizontal pass already had special code for 3 and 4 tap pairs.
  This adds an unrolled version for 6 tap pairs (used by -2 downscales) and checks the
  array lengths once before the loop instead of inside it. Same FMA order.
- **Source**: [stb_image_resize2.h](https://github.com/nothings/stb/blob/master/deprecated/stb_image_resize2.h)
  (~L10435-10724) and [pillow-simd horizontal convolution](https://github.com/uploadcare/pillow-simd/blob/simd/master/src/libImaging/ResampleSIMDHorizontalConv.c).
- **Effect**: the three -2 downscales: 1T 45.73 -> 43.94 ms (-3.9%), 8T 10.94 -> 10.22
  ms (-6.6%); oversize -2 1T -4.0%, 8T -7.5%; ui -2 1T -7.9%. Non-tiny sum 1T -0.5%,
  8T -0.8%; whole command +0.2% / +0.3%. 0 pixel diffs.
- **Why kept**: gains on the -2 cases where the new kernel applies; overall no clear
  effect.
- **Independent recheck**: the three -2 downscales each faster: 1T diagram -2 -5.7%,
  oversize -2 -4.8%, ui -2 -5.3%; 8T oversize -2 -5.6%, ui -2 -6.6%, diagram -2
  -0.1%. -2 sum -4.9% (1T) / -4.8% (8T). Non-tiny sum -2.0% (1T) / -1.0% (8T).
  Verdict: kept.

### 19. Vertical pass: 2-row fused 6-tap emit (`173160d`, reverted by `79a4bea`) - undone

- **What it does**: compute two neighbouring output rows together, since they read
  almost the same ring rows, to read the ring once instead of twice.
- **Source**: own idea.
- **Effect**: upscales slower: non-tiny sum 1T +6.3%, 8T +5.9%; diagram x4 1T +10.2%,
  ui x5 1T +16.0%. The commit blames extra weight broadcasts in the loop and pushing
  data out of L1 before the fused PNG filter. 0 pixel diffs.
- **Why undone**: slower upscales.

### 20. Horizontal pass: 8-row batching for all scales (`c973c0d`, reverted by `b9bdc29`) - undone

- **What it does**: the horizontal pass handled 4 source rows at a time (from round 2).
  This handles 8 rows at a time, so the tap weights and window positions are loaded once
  for 8 rows. The ring buffer grows by 4 rows.
- **Source**: [zimg AVX2](https://github.com/sekrit-twc/zimg/blob/master/src/zimg/resize/x86/resize_impl_avx2.cpp)
  (`resize_line8_h_fp_avx2`, ~L417-460) and Blood `pkg/image/resample/h8.blood`.
- **Effect**: downscales faster: 1T downscale sum -6.2%; oversize -2 1T -6.0%, oversize
  -5 1T -6.5%. Wide upscales slower: diagram x4 1T +7.8%, diagram x5 1T +3.7%, ui x2 8T
  +47.4%. Non-tiny sum +1.3% 1T / +0.6% 8T. Peak memory rose on wide upscales (8T:
  diagram x4 37.4 -> 42.2 MiB, diagram x5 43.6 -> 50.9 MiB). The commit blames the
  extra ring rows pushing the working set past the 2 MiB L2 cache on wide upscales.
  0 pixel diffs.
- **Why undone**: the gain on downscales was outweighed by losses on wide upscales.
  The downscale gain led to the next, limited version.

### 21. Horizontal pass: 8-row batching for downscales only (`2d8476d`) - kept (confirmed on downscales by the independent run)

- **What it does**: the same 8-row batching as #20, but only when the output is
  narrower than the input (downscales), and never beyond the rows a stripe needs.
  Upscales keep the 4-row code, so this commit cannot change upscale timings.
- **Source**: same as #20.
- **Effect, as claimed by Gemini Neon**: non-tiny sum 1T rs -4.8%, 8T rs -1.6%;
  oversize -2 1T -7.2%, 8T -9.6%; oversize -5 1T -3.2%; diagram -2 1T -4.4%.
- **Why the -4.8% is not trustworthy**: the four downscale cases together improved
  -5.1% (1T), but the upscale cases, which this change cannot touch, also "improved"
  by -4.7% (1T). diagram x5 enlarging alone went 106.48 -> 95.04 ms (-10.7%) on 1
  thread, and without diagram x5 the non-tiny 1T sum is only -1.4%. So most of the
  claimed overall gain is noise. Also ui_tab_picker -2 on 1 thread got 33.1% slower
  (0.71 -> 0.94 ms), which is far outside noise for a downscale, although 8T was
  +2.4%. 0 pixel diffs.
- **Status**: kept by the coder.
- **Independent recheck**: the four downscales together got 5.4% faster on 1 thread
  and 3.7% faster on 8 threads. The claimed overall -4.8% was not reproduced: the
  non-tiny sum was +0.5% (1T) and -1.4% (8T). ui_tab_picker -2 on 1 thread was +1.9%
  (0.681 -> 0.694 ms), not +33%, so the +33% was a noise spike. Verdict: kept, for its
  downscale gain.

### 22. Ring row pitch padding (`dd5ee03`, reverted by `cdd637d`) - undone

- **What it does**: when the ring's row pitch is a multiple of 1024 bytes, add 192
  bytes of padding per row, so that rows used together by the vertical pass do not land
  in the same cache sets (cache "aliasing").
- **Source**: [stb_image_resize2.h](https://github.com/nothings/stb/blob/master/deprecated/stb_image_resize2.h) (ring sizing, ~L7218-7233).
- **Effect**: 1T non-tiny sum +5.8%, 1T wall +3.5%; diagram x4 1T +12.0%; 8T sum -4.0%
  (mixed, within the wide 8T spread). The commit notes this CPU's caches are 12-way
  (L1) and 16-way (L2) associative, so 6 rows do not alias. 0 pixel diffs.
- **Why undone**: slower on 1 thread.

### 23. Trim exact-zero tap weights (`dba3b43`, reverted by `d933656`) - undone, no clear effect

- **What it does**: drop taps at the ends of the window whose weight is exactly zero,
  so fewer taps are computed.
- **Source**: [fast_image_resize](https://github.com/Cykooz/fast_image_resize/blob/main/src/convolution/mod.rs)
  (`precompute_coefficients`) and stb `cleanup_gathered_coefficients`.
- **Effect**: non-tiny sum 1T -1.6%, 8T +1.7%; downscales 1T +1.1%, 8T +5.0%. In
  floating point sin(k*pi) is about 1e-16, not exactly 0, so almost nothing was
  trimmed. 0 pixel diffs.
- **Why undone**: no clear effect.

### 24. Dual accumulators in the vertical 6-tap kernel (`84060d8`, reverted by `fd06ec3`) - undone, no clear effect

- **What it does**: add the even taps into one running sum and the odd taps into
  another, then add the two, so each addition does not have to wait for the previous
  one.
- **Source**: [zimg AVX2](https://github.com/sekrit-twc/zimg/blob/master/src/zimg/resize/x86/resize_impl_avx2.cpp) (~L372-415).
- **Effect**: non-tiny sum 1T +1.7%, 8T -2.2%; whole command +1.0% / -1.2%. **Changed
  2,276 pixels** because the additions happen in a different order.
- **Why undone**: no clear effect, and it changes pixels.

### 25. Opaque emit: round-to-nearest-even (`e9f781d`) - kept (confirmed by the independent run, changes pixels)

- **What it does**: when turning the final float into a byte, the old code used a
  6-instruction rounding sequence. This uses the CPU's native conversion after adding a
  rounding bias, which rounds halves to even. Fewer instructions and registers.
- **Source**: own idea, from the assembly.
- **Effect**: non-tiny sum 1T 265.06 -> 240.35 ms (-9.3%), 8T 52.07 -> 49.75 ms
  (-4.4%); whole command -2.0% / -1.9%. Upscales 1T -11.7%; diagram x4 1T -12.2%, 8T
  -12.6%; diagram x5 1T -12.7%. Downscales smaller: 1T -2.4%. **7,637 pixels changed**
  out of about 122 million, each by at most 1, on exact half-way ties (7,428 of them in
  oversize -2). File sizes changed by a few bytes (e.g. ui x2 486,544 -> 486,547).
  Pillow check: max diff 1.
- **Why kept**: clear gain beyond noise on upscales. Pixel change needs the full
  correctness check before merging.
- **Independent recheck**: upscales -11.3% (1T) / -9.6% (8T); non-tiny sum -9.1% /
  -5.6%. Downscales on 8 threads +4.2% (inside that run's 8T downscale-sum noise of 4.7%),
  including logo x2 8T +20.6%, a 1.2 ms transparent case that this opaque-only change
  does not touch, so that is noise. Verdict: kept.
- **Full-corpus pixel check**: over all 457 outputs, 61 files differ from `9efd16e`,
  21,553 pixels (0.004%), every changed value exactly 1 lower, all in opaque RGB
  outputs. Gemini's 7,637 counted only its benchmark cases.

### 26. Emit: pack 8 pixels in one 32-byte store (`47cbd09`, reverted by `7dea8a3`) - undone, no clear effect

- **What it does**: write 8 output pixels with one 32-byte store instead of two 16-byte
  stores.
- **Source**: own idea, from the assembly.
- **Effect**: non-tiny sum 1T -1.5%, 8T -0.7% (within noise). The transparent logo x2
  got slower: +12.5% 1T, +9.5% 8T. 0 pixel diffs.
- **Why undone**: no clear effect, and slower on the transparent image.

### 27. Staging: unrolled widen_rgb_row_simd (`9035f11`, reverted by `1dc7ed2`) - undone

- **What it does**: replace the loop that converts RGB8 input rows to floats with an
  unrolled, pre-sliced loop, and drop an OR with 255 that is not needed for opaque RGB8.
  "Staging" is the step that prepares input rows for the horizontal pass.
- **Source**: own idea, from the assembly.
- **Effect**: downscales slower: 1T downscale sum +4.1%, 8T +9.1%; oversize -2 +2.4% 1T
  / +7.5% 8T; oversize -5 +6.0% 1T / +10.7% 8T. Non-tiny sum +1.6% / +2.0%. 0 pixel
  diffs.
- **Why undone**: slower on large downscales.

### 28. Emit: drop redundant & 255 masks (`9def5cd`, reverted by `83b45f0`) - undone, no clear effect

- **What it does**: remove `& 255` masks in the byte-packing store that are already
  guaranteed by the value range.
- **Source**: own idea, from the assembly.
- **Effect** (9-round confirmation): non-tiny sum 1T -0.8%, 8T +0.2%; whole command
  +0.5% / +1.5%. 0 pixel diffs.
- **Why undone**: no clear effect.

### 29. Parallelism: size fused stripes by max(output, input) bytes (`4671ee9`, reverted by `c3d7db4`) - undone

- **What it does**: the fused pipeline splits the work into a fixed number of stripes.
  The count was based on the output size, so downscales got few stripes. This bases it
  on the larger of input and output size, so downscales are split into more stripes.
- **Source**: [avir/lancir](https://github.com/avaneev/avir/blob/master/lancir.h) (~L600-830, work-aware batching).
- **Effect**: mixed. ui -2 8T -17.5%, but diagram -2 8T +13.8%, oversize -5 +3.4% 1T /
  +5.5% 8T, ui -2 1T +13.6%. Non-tiny sum 1T +0.9%, 8T +1.5%; whole command -0.7% /
  +0.4%. The revert says doubling the downscale stripes doubled the overlap of vertical
  taps at stripe borders (about 30 input rows per border on -5). **File sizes changed**
  on three downscales: ui -2 57,718 -> 58,895 B (+2.0%), diagram -2 150,264 -> 150,699 B
  (+0.3%), oversize -5 151,400 -> 152,163 B (+0.5%), because stripe borders change where
  compression restarts. 0 pixel diffs.
- **Why undone**: no overall gain, losses on some downscales, and slightly bigger files.

### 30. Vertical pass: fuse final 6-tap tile block into emit (`db2661c`, reverted by `72bf102`) - undone, no clear effect

- **What it does**: the vertical pass for tap counts other than 6 writes its results
  into a small L1 tile and then reads them back to emit bytes. This writes the last
  block of the tile straight to the output row, skipping that store and reload.
- **Source**: own idea.
- **Effect** (9-round confirmation): non-tiny sum 1T -1.1%, 8T -0.6%; whole command
  -0.1% / +1.3%. oversize -2 1T -3.7%, but oversize -5 +1.7% 1T / +7.6% 8T. 0 pixel
  diffs.
- **Why undone**: no clear effect.

## Independent timing of every round-3 commit (supervisor, clean clone)

This section holds the **main figures for round 3**. The supervisor cloned the repo into a clean
directory, built `9efd16e` and every round-3 technique commit (kept and undone) from source with the
default `blood build`, and timed all of them, plus a second copy of the `9efd16e` binary (the A/A pair),
in one alternating session: 7 rounds, the order of the binaries shuffled at random in every round, on an
otherwise idle machine (load average about 2 or less at the end, no other heavy job). Each figure is the
median of the 7 rounds. The final code (`72bf102`, after the last revert) is the same code as `e9f781d`,
and its binary is byte-identical to the `e9f781d` build.

**Noise in this run (A/A pair, non-tiny sums):** scaling 1T +0.6%, 8T +2.3%; downscale sum 1T +2.3%,
8T +4.7%; whole command 1T +0.2%, 8T -0.0%. Single cases moved by up to about 6% on 1 thread and up to
about 10% on 8 threads with no change at all (8T: diagram -2 -10.2%, oversize -5 +8.7%, ui x2 +8.1%).
So small 8-thread differences are not evidence either way.

Each technique is compared with the code it was built on: its direct parent, or, when the parent was a
revert, the commit whose code that revert restored ("effective parent").

| # | Technique | Commit vs effective parent | Verdict after recheck | Scaling 1T all / downscales | Scaling 8T all / downscales | Whole command 1T / 8T |
|---|---|---|---|---|---|---|
| 15 | Vertical: pre-sliced 6/4/1-tap accumulation for n != 6 | `b18728d` vs `9efd16e` | kept (confirmed: 1T downscales -5.2%) | -0.9% / -5.2% | +1.0% / +0.8% | -0.2% / -0.8% |
| 16 | Vertical: hoist opaque check out of vert_emit_6 loop | `ad0fee8` vs `b18728d` | undone (regression) | +6.0% / +2.1% | +3.0% / -4.1% | +2.3% / +1.0% |
| 17 | Vertical: separate opaque 6-tap kernel | `32315d3` vs `b18728d` | undone (regression) | +5.1% / -0.6% | +3.9% / -1.1% | +0.8% / +1.0% |
| 18 | Horizontal: np == 6 specialisation, hoisted bounds checks | `9af7f3c` vs `b18728d` | kept (confirmed: -2 cases ~-5%) | -2.0% / -3.1% | -1.0% / -4.7% | -0.5% / -0.6% |
| 19 | Vertical: 2-row fused 6-tap emit | `173160d` vs `9af7f3c` | undone (regression) | +6.6% / +0.5% | +6.4% / +10.1% | +1.7% / +0.9% |
| 20 | Horizontal: 8-row batching for all scales | `c973c0d` vs `9af7f3c` | undone | -1.5% / -4.4% | +2.0% / +5.7% | -0.5% / +0.2% |
| 21 | Horizontal: 8-row batching for downscales only | `2d8476d` vs `9af7f3c` | kept (confirmed for downscales: -5.4% 1T / -3.7% 8T) | +0.5% / -5.4% | -1.4% / -3.7% | +0.0% / +0.7% |
| 22 | Ring row pitch padding (+192 B) | `dd5ee03` vs `2d8476d` | undone | -0.3% / +3.9% | +1.1% / +2.6% | +0.8% / +0.2% |
| 23 | Trim exact-zero tap weights | `dba3b43` vs `2d8476d` | undone (no clear effect) | +1.2% / +0.1% | +1.4% / +0.6% | +0.3% / +0.3% |
| 24 | Dual accumulators in vertical 6-tap | `84060d8` vs `2d8476d` | undone (no clear effect, pixels changed) | -1.6% / +0.3% | +1.0% / +4.6% | +0.3% / +0.8% |
| 25 | Opaque emit: round-to-nearest-even | `e9f781d` vs `2d8476d` | kept (confirmed on upscales: -11.3% 1T / -9.6% 8T) | -9.1% / -1.9% | -5.6% / +4.2% | -1.8% / +0.6% |
| 26 | Emit: pack 8 pixels in one 32-byte store | `47cbd09` vs `e9f781d` | undone (no clear effect) | -2.0% / -1.2% | -2.4% / -4.2% | -0.3% / -0.5% |
| 27 | Staging: unrolled widen_rgb_row_simd | `9035f11` vs `e9f781d` | undone | +0.1% / +3.5% | +1.0% / +1.6% | +0.2% / -0.9% |
| 28 | Emit: drop redundant & 255 masks | `9def5cd` vs `e9f781d` | undone (no clear effect) | -2.7% / -1.2% | -3.0% / -5.3% | -1.1% / -0.4% |
| 29 | Parallelism: size fused stripes by max(output, input) bytes | `4671ee9` vs `e9f781d` | undone | -0.0% / +1.5% | -1.2% / -0.9% | -0.2% / -1.9% |
| 30 | Vertical: fuse final 6-tap tile block into emit | `db2661c` vs `e9f781d` | undone (no clear effect) | -1.6% / -1.4% | -2.1% / -5.5% | -0.7% / -1.4% |

"all" = non-tiny sum (11 cases); "downscales" = the 4 shrinking cases. Negative = faster.

**Absolute non-tiny sums in the same run (ms):**

| Build | Scaling 1T | Scaling 8T | Whole command 1T | Whole command 8T |
|---|---|---|---|---|
| `9efd16e` (old) | 257.39 | 47.50 | 1143.4 | 440.5 |
| `9efd16e` A/A copy | 259.06 | 48.61 | 1145.3 | 440.3 |
| `b18728d` | 254.95 | 47.98 | 1141.5 | 437.0 |
| `9af7f3c` | 249.88 | 47.51 | 1135.6 | 434.4 |
| `2d8476d` | 251.05 | 46.87 | 1136.0 | 437.4 |
| `e9f781d` = final code | 228.29 | 44.22 | 1115.4 | 440.1 |

### Old (`9efd16e`), new (final code) and Pillow, 1 thread

| case | scaling old | new | Pillow | whole command old | new | Pillow process (Pillow stages only) | peak MiB old | new | Pillow | bytes old | new | Pillow |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| diagram_sequence_dark -2 | 5.07 | 4.16 | 42.25 | 25.5 | 24.6 | 182.5 (131.5) | 10.8 | 11.1 | 49.0 | 150,264 | 150,264 | 156,685 |
| diagram_sequence_dark x2 | 17.53 | 15.64 | 190.65 | 73.7 | 71.7 | 619.7 (562.9) | 13.7 | 13.7 | 110.0 | 1,183,177 | 1,183,176 | 1,264,082 |
| diagram_sequence_dark x4 | 56.76 | 50.36 | 621.61 | 219.1 | 212.0 | 2086.2 (2010.7) | 21.5 | 21.4 | 308.4 | 3,439,400 | 3,439,424 | 3,553,637 |
| diagram_sequence_dark x5 | 87.48 | 78.83 | 993.69 | 327.3 | 319.5 | 3114.0 (3030.7) | 26.5 | 26.5 | 465.0 | 4,704,069 | 4,704,094 | 4,778,254 |
| logo_eof_softalpha x2 | 1.53 | 1.52 | 7.32 | 21.6 | 21.3 | 148.8 (92.4) | 5.7 | 5.9 | 27.7 | 220,744 | 220,744 | 191,635 |
| oversize_c4_components -2 | 38.35 | 31.41 | 346.36 | 96.0 | 92.1 | 845.4 (763.0) | 56.1 | 56.3 | 207.4 | 451,697 | 451,681 | 463,781 |
| oversize_c4_components -5 | 24.92 | 22.65 | 274.66 | 71.1 | 68.1 | 653.6 (569.0) | 55.2 | 55.6 | 173.5 | 151,400 | 151,400 | 153,151 |
| ui_tab_picker -2 | 0.78 | 0.66 | 6.13 | 15.7 | 15.3 | 110.3 (61.5) | 5.7 | 5.7 | 28.1 | 57,723 | 57,718 | 58,613 |
| ui_tab_picker x2 | 2.91 | 2.69 | 27.57 | 37.6 | 37.8 | 223.4 (170.1) | 5.9 | 5.9 | 37.2 | 486,544 | 486,547 | 460,249 |
| ui_tab_picker x4 | 8.75 | 8.21 | 139.04 | 110.1 | 108.7 | 611.1 (548.4) | 9.1 | 9.1 | 65.8 | 1,604,669 | 1,604,666 | 1,179,330 |
| ui_tab_picker x5 | 13.31 | 12.15 | 149.27 | 145.7 | 144.4 | 685.2 (629.7) | 10.6 | 10.6 | 89.9 | 2,167,530 | 2,167,528 | 1,550,626 |
| icon_favicon16 x2 | 0.04 | 0.04 | 0.08 | 11.1 | 10.8 | 116.8 (48.1) | 5.7 | 5.7 | 25.1 | 2,392 | 2,392 | 2,303 |
| icon_favicon16 x5 | 0.08 | 0.08 | 0.19 | 11.2 | 10.9 | 107.8 (49.9) | 5.7 | 5.7 | 25.0 | 8,804 | 8,804 | 9,057 |
| **non-tiny sum (11 cases)** | **257.39** | **228.29** (-11.3%) | **2798.54** | **1143.4** | **1115.4** (-2.4%) | **9280.2 (8570.0)** | | | | | | |

### Old (`9efd16e`), new (final code) and Pillow, 8 threads

| case | scaling old | new | Pillow | whole command old | new | Pillow process (Pillow stages only) | peak MiB old | new | Pillow | bytes old | new | Pillow |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| diagram_sequence_dark -2 | 1.84 | 1.84 | 42.25 | 22.6 | 22.2 | 182.5 (131.5) | 15.9 | 16.8 | 49.0 | 150,264 | 150,264 | 156,685 |
| diagram_sequence_dark x2 | 3.54 | 3.34 | 190.65 | 32.4 | 32.7 | 619.7 (562.9) | 25.8 | 25.7 | 110.0 | 1,183,177 | 1,183,176 | 1,264,082 |
| diagram_sequence_dark x4 | 9.44 | 8.41 | 621.61 | 60.2 | 58.3 | 2086.2 (2010.7) | 37.6 | 37.5 | 308.4 | 3,439,400 | 3,439,424 | 3,553,637 |
| diagram_sequence_dark x5 | 13.44 | 12.21 | 993.69 | 77.8 | 76.0 | 3114.0 (3030.7) | 43.7 | 43.7 | 465.0 | 4,704,069 | 4,704,094 | 4,778,254 |
| logo_eof_softalpha x2 | 1.24 | 1.48 | 7.32 | 15.9 | 16.3 | 148.8 (92.4) | 8.5 | 8.7 | 27.7 | 220,744 | 220,744 | 191,635 |
| oversize_c4_components -2 | 6.85 | 6.48 | 346.36 | 63.2 | 64.2 | 845.4 (763.0) | 65.9 | 69.4 | 207.4 | 451,697 | 451,681 | 463,781 |
| oversize_c4_components -5 | 4.96 | 4.95 | 274.66 | 58.8 | 58.9 | 653.6 (569.0) | 62.3 | 63.9 | 173.5 | 151,400 | 151,400 | 153,151 |
| ui_tab_picker -2 | 0.79 | 0.65 | 6.13 | 15.3 | 15.3 | 110.3 (61.5) | 5.7 | 5.7 | 28.1 | 57,723 | 57,718 | 58,613 |
| ui_tab_picker x2 | 0.99 | 0.79 | 27.57 | 20.1 | 19.7 | 223.4 (170.1) | 12.2 | 12.2 | 37.2 | 486,544 | 486,547 | 460,249 |
| ui_tab_picker x4 | 1.90 | 1.86 | 139.04 | 34.3 | 36.9 | 611.1 (548.4) | 19.6 | 19.8 | 65.8 | 1,604,669 | 1,604,666 | 1,179,330 |
| ui_tab_picker x5 | 2.50 | 2.19 | 149.27 | 40.0 | 39.6 | 685.2 (629.7) | 22.5 | 22.5 | 89.9 | 2,167,530 | 2,167,528 | 1,550,626 |
| icon_favicon16 x2 | 0.04 | 0.04 | 0.08 | 10.7 | 11.0 | 116.8 (48.1) | 5.7 | 5.7 | 25.1 | 2,392 | 2,392 | 2,303 |
| icon_favicon16 x5 | 0.08 | 0.08 | 0.19 | 11.3 | 11.1 | 107.8 (49.9) | 5.7 | 5.8 | 25.0 | 8,804 | 8,804 | 9,057 |
| **non-tiny sum (11 cases)** | **47.50** | **44.22** (-6.9%) | **2798.54** | **440.5** | **440.1** (-0.1%) | **9280.2 (8570.0)** | | | | | | |

Pillow 13.0.0 ran on copies of the same images, one case at a time, median of 5 runs after 1 discarded
run. "Pillow process" is the whole Python process wall time including interpreter start-up; the number in
brackets is Pillow's own decode + resize + encode + write time. Pillow uses one thread. The scaling step
is the fairest comparison: on the non-tiny sum the new build takes 228.3 ms (1T) / 44.2 ms (8T) against
Pillow's 2,798.5 ms, about 12x / 63x less; old: 257.4 / 47.5 ms.

## Compiler settings (round 3)

Tested by the supervisor on the `9efd16e` code, one setting at a time, all 12 builds
timed in one alternating run (5 rounds, 13 cases, 1 and 8 threads). Ratios are the
non-tiny sums against the default build (`blood build` = release, `--opt 3`, `--lto
off`, CPU x86-64-v3). No setting changed output bytes.

| Setting | Scaling 1T | Scaling 8T | Whole command 1T / 8T | Verdict |
|---|---|---|---|---|
| default build (A/A copy) | 0.989 | 0.964 | 0.993 / 1.000 | noise baseline |
| `--dev` | not timed in this run | | | debug build, not for speed |
| `--opt 1` | 1.023 | 0.962 | 1.012 / 1.000 | no clear effect |
| `--opt 2` | 1.017 | 0.954 | 0.997 / 0.998 | no clear effect |
| `--opt s` | 0.998 | 0.945 | 0.993 / 0.990 | no clear effect |
| `--opt z` | 1.007 | 0.961 | 1.039 / 1.043 | slower whole command; not adopted |
| `--lto thin` | 0.974 | 0.955 | 0.972 / 0.994 | no clear effect |
| `--lto full` | 1.005 | 0.970 | 1.004 / 1.024 | no clear effect |
| `BLOOD_CPU=generic` | 26.7x | 19.6x | 7.7x / 4.3x | rejected: no AVX2 |
| `BLOOD_CPU=x86-64-v2` | 26.3x | 19.2x | 7.5x / 3.9x | rejected: no AVX2 |
| `BLOOD_CPU=x86-64-v4` | 0.945 | 0.896 | 0.974 / 0.981 | faster, but AVX-512 only: not default |
| `BLOOD_CPU=native` | 0.924 | 0.915 | 0.940 / 0.980 | faster, but tied to this CPU: not default |
| `--pgo generate` | not built | | | failed: the profiling runtime library `libclang_rt.profile.a` is missing here |

- The default must keep running on x86-64-v3 CPUs, so v4 and native were not adopted
  even though they were a few percent faster here.
- No build flag that weakens safety checks (bounds checks, overflow checks) was found
  in `blood build --help`; such checks are controlled in source (`@overflow`).
- `--dev` was built but not timed: it is the unoptimised debug build.

## Ideas skipped without testing (untested)

These were listed in the research notes but not tried in round 3 so far. Nothing here
has measured numbers.

- Cache-budget sizing of bands / ring (from [avir/lancir](https://github.com/avaneev/avir/blob/master/lancir.h), ~L600-830): low expected gain, since the ring is already small.
- Choosing vertical-first axis order for very asymmetric downscales (Pillow `Resample.c`, stb `stbir__should_do_vertical_first`): this tool scales both axes by the same factor, so it rarely applies, and it needs a second pipeline.
- Vertical scatter for more than 8x downscales (stb ~L6519-6565): the largest downscale here is 5x.
- Fixed-point i16 / madd kernels again (fast_image_resize, pillow-simd, zimg, Zig): rejected in round 2 at 2.5x-3.1x slower.
- Column tiling of the vertical filter: zenresize documented it as a negative result.
- AVX-512 / VNNI kernels written by hand: outside the x86-64-v3 default target (the v4/native builds above let the compiler use AVX-512 automatically).
- Horizontal tap-count specialisation for other widths (np == 5, 7, 8): only np == 6 was tried (`9af7f3c`).

### Compiler figures: which set is right

Two sets of compiler figures were reported. They come from the **same** benchmark run
(`/tmp/vampir-r3/cc_bench.csv`, 5 rounds); they differ only in how the 13 cases were
combined into one number:

- **Median of the per-case ratios** (each case counts the same): this is the earlier
  report, "x86-64-v4/native about 3-6% faster" and "generic/v2 about 17-25x slower".
- **Ratio of the summed times** (large cases weigh more): this is the table above.

| Setting | 1T scaling, median of cases | 1T scaling, sum | 8T scaling, median of cases | 8T scaling, sum |
|---|---|---|---|---|
| A/A (default vs itself) | 1.008 | 0.989 | 0.989 | 0.964 |
| `BLOOD_CPU=generic` | 26.3x | 26.7x | 18.2x | 19.6x |
| `BLOOD_CPU=x86-64-v2` | 25.7x | 26.3x | 17.4x | 19.2x |
| `BLOOD_CPU=x86-64-v4` | 0.963 | 0.945 | 0.934 | 0.896 |
| `BLOOD_CPU=native` | 0.950 | 0.924 | 0.926 | 0.915 |

Medians are over the 11 non-tiny cases. So the earlier "3-6%" is -3.7% (v4) and -5.0%
(native) on 1 thread and -6.6% / -7.4% on 8 threads, and "17-25x" is the 8-thread end
(~17-18x) to the 1-thread end (~26x) of the median ratios. Neither set is wrong; the
sum ratio is larger for v4/native because the big diagram upscales gained more than the
small cases. **The set used in this file is the ratio of sums** (the table above), to
match how every other figure in this file is summed. Either way the conclusion is the
same: v4 and native are a few percent faster here but need AVX-512 or this exact CPU,
and generic/v2 lose AVX2 and are about 20-27x slower at scaling. The default stays
x86-64-v3.

## Final check of the round-3 result (supervisor, clean clone)

Final code: `72bf102` (same code as `e9f781d`), on branch `opt-scale`, with the ledger
commits `959fb28` and `acfae02` and this update on top. Built from a clean clone with
the default `blood build` (x86-64-v3); the binary is byte-identical to the `e9f781d`
build timed above. `9efd16e` was rebuilt the same way and matched the saved baseline
binary.

| Check | Result |
|---|---|
| `blood check`, `blood lint`, `blood test` | 67 of 67 tests pass; lint only reports the existing advice-level notes from the Blood standard library |
| 472 size cases (59 images x 8 factors) | 457 ok with exactly the expected size, 15 refused as expected by the output limit, 0 failed |
| Bad-input cases | 38 cases, 0 failed |
| Pillow comparison (457 outputs, limits max <= 3, mean <= 0.5, <= 1% off by more than 1) | 427 pass, 30 fail, exactly the same 30 cases that already fail on `9efd16e` (grey/palette/16-bit images with transparency, tiny icons); no new failure. 11 comparisons changed slightly, all still passing (e.g. syn_gradient_256 -2 mean 0.382 -> 0.151) |
| 1-thread vs 8-thread output files, final | byte-identical in all 516 files (59 sources + 457 outputs) |
| Pixels vs `9efd16e` | 61 of 457 outputs differ, 21,553 of 541,148,131 pixels (0.0040%), every changed channel value exactly 1 lower, all in opaque RGB outputs; same at 1 and 8 threads. All of it comes from `e9f781d` (round-to-nearest-even ties); no other kept commit changed pixels |
| File sizes vs `9efd16e` | 55 outputs differ by a few bytes (side effect of the pixel changes); total over all outputs 253,634,908 -> 253,635,069 bytes (+0.0001%). Largest relative changes are tiny synthetic files (syn_meta_text -2 207 -> 228 B) |
| Peak memory vs `9efd16e` | unchanged within 0.1 MiB on upscales; downscales on 8 threads use more because of `2d8476d`'s extra ring rows: oversize -2 65.9 -> 69.4 MiB, oversize -5 62.3 -> 63.9 MiB, diagram -2 15.9 -> 16.8 MiB |
| `unsafe` | none in `src/` |

**What got worse:** nothing in the scaling step overall. On 8 threads, logo x2 (the
transparent image, 1.2 ms) measured 1.24 -> 1.48 ms, and oversize -2 / -5 whole command
on 8 threads 63.2 -> 64.2 / 58.8 -> 58.9 ms; these are inside the 8-thread noise. Peak
memory on 8-thread downscales rose by up to 3.5 MiB (see table). A few files grew by a
few bytes.

## Projects read in round 3 (by DeepSeek V4.1 Flash Free) and what each contributed

- [stb_image_resize2.h](https://github.com/nothings/stb/blob/master/deprecated/stb_image_resize2.h): tap-count-specialised vertical and horizontal kernels (#15, #18), ring padding (#22), zero-coefficient trimming (#23).
- [zimg AVX2 resize](https://github.com/sekrit-twc/zimg/blob/master/src/zimg/resize/x86/resize_impl_avx2.cpp): specialised/unrolled kernels (#15), 8-row horizontal batching (#20, #21), dual accumulators (#24).
- [pillow-simd horizontal convolution](https://github.com/uploadcare/pillow-simd/blob/simd/master/src/libImaging/ResampleSIMDHorizontalConv.c): structure of the horizontal pass (#18).
- [fast_image_resize](https://github.com/Cykooz/fast_image_resize): zero-coefficient trimming (#23); fixed-point kernels (skipped, slow in round 2).
- [avir / lancir](https://github.com/avaneev/avir/blob/master/lancir.h): work-aware stripe sizing (#29); cache-budget bands (skipped).
- [Pillow Resample.c](https://github.com/python-pillow/Pillow/blob/main/src/libImaging/Resample.c): axis-order choice (skipped, not applicable).
- [zenresize analysis](https://github.com/imazen/zenresize/blob/main/TILED_VFILTER_ANALYSIS.md): column tiling (skipped, reported negative result there).
- A Zig resampler (TensorFold `resample.zig`): fixed-point kernels (skipped).

Only techniques were taken; no third-party code was copied, built or run.

**Log check:** in the T3 logs Gemini Neon's coding thread has 230 items (83 shell
commands, 38 file reads, 27 file changes, 1 file search) and no web search or fetch;
its reads were the Blood skill, the research notes, the repo and the local Blood
sources. The 3 web searches and the downloads of source files were all in DeepSeek
V4.1 Flash Free's research thread.
