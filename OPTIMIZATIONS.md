# optimisation log: every drop of blood squeezed out of bloody-lanczos, with results

This file is the human-readable record of every speed technique that was tried on this
Lanczos3 PNG resizer, whether it was kept or undone. Some ideas drew blood. Most of them
just bled time, and were buried with a revert commit. It is meant to be readable months
later by someone who was not here. Raw per-run numbers live in the benchmark files named
in each section; this file is the ledger that explains them. Every experiment from #1 to #68
is here, with its exact numbers, commits and verdict, including the ones that lost.

- Round 2 (24 Dec 2026, morning): optimisation of the original build. Baseline `b581f39`,
  merged to master as `9efd16e`. Sources: `results/opt/profile_before.md`,
  `results/opt/techniques.md`, `results/opt/bench_after.md`, and the git history.
- Round 3 (24 Dec 2026, from 10:25): ideas from Rust/Zig/C resizers plus compiler
  settings, focused on scaling speed only. Branch `opt-scale`, starting at `9efd16e`.
  Sources: the per-commit messages (each has a before/after table against its direct
  parent) and the compiler-setting benchmark run.
- Round 4 (24 Dec 2026, from 13:04): faster PNG reading (`decode_ms`) and PNG
  writing/saving (`encode_ms + write_ms`), leaving `src/resample.blood` and decoded
  pixels untouched. Branch `opt-io`, starting at `8c58d80`. Sources: `results/opt3/changes.csv`,
  the raw `bench4.py` CSVs in `results/opt3/`, and the per-commit messages.

## how to read the numbers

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

### terms used below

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

## summary table: the body count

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
| 37 | DEFLATE: static (fixed) Huffman block choice | 4 | undone (no measurable effect; 0 B saved) | read -2.1% / +6.6% | save +1.9% / -0.2% | +3.2% / +0.4% | 3583157, reverted by 5af3ccb |
| 38 | DEFLATE: make existing `Fast` mode the default | 4 | undone (breaks size rule: 10 files >100 KiB over +10%, worst +17.0%) | read +0.1% / +2.9% | save -38.5% / -29.1% | -20.9% / -7.8% | 93653c5, reverted by 29fd0f2 |
| 39 | DEFLATE: shallow hash chain (depth 4, lazy 6, nice 32, insert 6, no interior htbl3) | 4 | undone (breaks size rule: 8 files >100 KiB over +10%, worst +13.9%) | read +2.4% / +3.4% | save -28.1% / -23.2% | -14.5% / -9.1% | 9391df5, reverted by 6344061 |
| 40 | DEFLATE: lighter Balanced hash chain (depth 6, lazy 8, nice 64, insert 16) | 4 | kept (total size +1.11%, worst >100 KiB +5.67%) | read -1.5% / +0.1% | save -22.9% / -18.8% (enc -23.9% / -21.5%) | -14.3% / -6.1% | 635a14b |
| 41 | DEFLATE: repeat-offset probe (`last_dist`) before hash-chain walk | 4 | undone (slower) | read -0.2% / +4.4% | save +5.4% / +1.8% (enc +5.2% / +2.9%) | +3.2% / +2.5% | d1cd681, reverted by 7276bcc |
| 42 | PNG filter: fixed `Up` filter on non-scored RGB rows | 4 | undone (breaks size rule: ui_tab_picker x2 +11.26%) | read -5.9% / -0.5% | save -7.6% / +2.1% | -5.3% / +1.8% | 0019d4c, reverted by 006418b |
| 43 | DEFLATE: content-change block splitting (`BlockSplitStats`) | 4 | undone (slower; -0.16% size) | read +1.8% / +0.2% | save +5.1% / +0.5% (enc +5.9% / +2.6%) | +3.2% / -0.2% | 635e162, reverted by c4cabc1 |
| 44 | DEFLATE: 4-way inline-bucket hash-table matchfinder (`ht_matchfinder`) | 4 | undone (marginal; failed Balanced<=Fast test) | read +3.1% / -1.4% | save -2.4% / -3.7% (enc -2.9% / -5.3%) | -1.6% / -1.0% | e140614, reverted by da4b26d |
| 45 | PNG decode: try `image.png.try_fast_inflate` before `inflate_into_exact` | 4 | undone (no measurable effect on benchmark suite) | read +8.0% / +2.3% | save +0.3% / +0.6% | +1.9% / +0.8% | 0237f97, reverted by d0cf1ea |
| 46 | PNG decode: parallel 2-pass RGB8 unfilter across `None`/`Sub` restart rows | 4 | kept (byte-identical) | read +1.7% / -21.0% | save +2.1% / -2.7% | +1.4% / -6.1% | d5bff7e |
| 47 | PNG decode: SIMD 4-row mixed Up/Paeth wavefront and `i16x8` single-row Paeth/Avg | 4 | kept (byte-identical) | read -6.5% / -5.3% | save -1.2% / -0.5% | -1.9% / -2.2% | 7692f24 |
| 48 | PNG decode: single-pass IDAT spans + zero-copy streaming inflate for multi-IDAT stored PNGs | 4 | kept (syn_many_idat_8k dec -55%, RSS -36 MiB) | read -3.1% / +7.0% (4610-IDAT -54.7% / -54.5%) | save -1.9% / -0.4% | -2.2% / +1.4% (4610-IDAT -5.0% / -10.3%) | 82bcd47 |
| 49 | PNG encode: parallel per-stripe CRC-32 via GF(2) `crc32_combine` | 4 | undone (slower on 8T) | read -0.2% / +1.9% | save -0.7% / +5.9% (enc -0.9% / +7.7%) | -0.5% / +2.1% | 41e86f5, reverted by 5e2a495 |
| 50 | PNG filter: sample filter scoring 1 in 16 rows instead of 1 in 8 | 4 | undone (no measurable effect) | read -0.8% / -3.2% | save -1.4% / +0.5% | -0.8% / -0.8% | 169d8e7, reverted by d9bcc27 |
| 51 | DEFLATE: increase Balanced block token limit 12,288 -> 24,576 | 4 | undone (no measurable effect; -417 KiB) | read -0.1% / +5.6% | save -0.4% / -1.9% | -0.8% / -2.0% | 44252a4, reverted by d8be36e |
| 52 | PNG decode: try `image.png.try_fast_zlib_inflate` before `inflate_into_exact` | 4 | undone (slower) | read +18.7% / +25.4% | save -2.4% / -0.4% | -0.1% / +4.1% | a6335ef, reverted by e78c4f0 |
| 53 | DEFLATE: skip `htbl3` updates on interior match positions and lazy steps | 4 | undone (slower and larger) | read +0.7% / -1.4% | save +2.4% / +5.0% (enc +2.1% / +4.3%) | +1.2% / +0.8% | 7ee7064, reverted by 392917b |
| 54 | DEFLATE: tighten Balanced hash chain to (depth 3, lazy 5, nice 48, insert 12) | 4 | undone (failed Balanced<=Fast unit test; +9.88% worst >100 KiB) | read +1.5% / +6.6% | save -10.9% / -9.9% (enc -11.8% / -12.0%) | -5.4% / -0.4% | 884dc72, reverted by 5067e86 |
| 55 | DEFLATE: tighten Balanced hash chain to (depth 4, lazy 6, nice 64, insert 16) | 4 | undone (failed Balanced<=Fast unit test; +9.84% worst >100 KiB) | read -0.6% / +0.4% | save -6.7% / -5.1% (enc -6.4% / -6.0%) | -4.1% / -1.3% | dae899d, reverted by f5097ce |
| 56 | DEFLATE: PNG row-stride match hint (`at - row_stride`, LastPNG) | 4 | undone (no speedup; breaks size rule +10.25% on grey_chord_labels x5) | read -1.7% / +2.0% | save -1.0% / +1.1% (enc -1.2% / +2.1%) | -1.1% / +1.1% | 73c1dff, reverted by 9e714f8 |
| 57 | PNG decode: try `image.png.try_soa_zlib_inflate_cap` (12/13-bit SoA) | 4 | undone (no measurable effect; benchmark ratios < 30%) | read +1.4% / +1.4% | save -0.4% / -0.5% | -0.5% / +0.2% | c56f8aa, reverted by 7c18d34 |
| 58 | DEFLATE: pre-packed len/dist spelling tables + 3-literal 64-bit batching | 4 | undone (no measurable effect) | read -3.3% / +2.2% | save -1.1% / -1.8% (enc -1.0% / -1.7%) | -1.5% / -0.5% | 1e896e3, reverted by b83ae61 |
| 59 | PNG filter: byte-subsampled 5-filter scoring (1/8 blocks) on scored RGB rows | 4 | undone (no measurable effect; ui x2 +3.8%) | read -0.2% / +0.0% | save -1.5% / -0.5% (enc -1.7% / -0.9%) | -1.6% / +0.7% | 5327dc4, reverted by 06252fd |
| 60 | PNG decode: generalized 8-row mixed Up/Average/Paeth AVX2 wavefront | 4 | undone (no measurable effect on 9-round confirm) | read -4.1% / -1.5% (9-rd oversize -1.5% / +1.0%) | save +2.5% / +0.1% | +1.4% / -1.2% | 470ebfc, reverted by 78ede98 |
| 61 | PNG encode: raise max stripes 16 -> 32 (128 KiB target) | 4 | undone (1T wall +2.9% / rs +7.2% outweighs 8T wall -2.4%) | read -0.3% / -1.5% | save +2.7% / -3.0% (enc +2.3% / -4.9%) | +2.9% / -2.4% | 14b227a, reverted by 97c6f46 |
| 62 | PNG decode: record IDAT spans in `pngio.scan` (skip 2nd chunk walk) | 4 | undone (no measurable effect) | read +1.4% / +1.4% | save +1.4% / +1.3% | +1.0% / -1.6% | 4fc0955, reverted by f1953bb |
| 63 | DEFLATE: re-apply shallower Balanced search (`9391df5`) for 5-way comparison | 4 (amended) | undone (`Fast` default won 5-way) | read -3.0% / -3.5% (vs bal6) | save -9.3% / -4.7% (vs bal6) | -7.1% / -1.5% (vs bal6) | 9712d9e, reverted by bc8577e |
| 64 | DEFLATE: re-apply `Fast` mode as default (`93653c5`) under amended size rule | 4 (amended) | kept (5-way winner; total +2.47%, worst >100 KiB +17.01%) | read -2.9% / -5.4% (vs bal6) | save -19.3% / -20.3% (vs bal6; -38.6% / -34.7% vs `8c58d80`) | -11.2% / -7.3% (vs bal6; -23.6% / -17.8% vs `8c58d80`) | 655622e |
| 65 | PNG filter: re-apply fixed `Up` on non-scored RGB rows (`0019d4c`) on top of `Fast` | 4 (amended) | kept (total +6.31%, worst >100 KiB +15.98%) | read -2.0% / +4.6% | save -8.5% / -6.2% (enc -9.6% / -7.3%) | -5.6% / -0.7% | 787f0e4 |
| 66 | PNG filter: fixed `Up` on all RGB rows after row 0 (`fpng` / `image-rs Fastest`) | 4 (amended) | kept (total +6.86%, worst >100 KiB +17.03%) | read +1.2% / -3.9% | save -2.1% / -2.0% (enc -2.4% / -2.1%) | -0.9% / -1.1% | 6f31d11 |
| 67 | PNG decode: `ffpng`-style zero-residual copy-above fast path in `wave8_rgb_up_paeth` | 4 (amended) | kept (byte-identical) | read **-11.3% / -5.9%** | save +1.1% / -1.3% | -1.3% / +1.2% | 51a32ea |
| 68 | DEFLATE: 2-byte end-of-match rejects + single `w4` load in `Fast` matcher | 4 (amended) | undone (slower) | read +0.3% / +0.4% | save +5.6% / +1.8% (enc +5.9% / +2.0%) | +2.7% / +0.1% | 5e78ec0, reverted by 5e11fe7 |

Not listed as techniques: `1d7eca9` (benchmark harness script, no code change), the
opaque alpha-lane correctness fix `aeac83d`, and the round-2 documentation commits
(`49231a7`, `e77c628`, `c558dc5`, `a781c76`). `9049833` (before round 2) introduced the
ring of rows and the register-accumulated vertical pass in the first implementation; it
is part of the baseline `b581f39`.

## round 2: first blood (b581f39 to 9efd16e)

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

### round-2 ideas evaluated but not implemented

- Literal-only / RLE-only DEFLATE (fpng style): not used, because diagrams and
  screenshots rely on long-distance matches (`techniques.md` #18).
- Memory-mapped file reads: not needed; reading took 0.01-0.49 ms (#19).
- Speculative parallel PNG inflate: not implemented; the compressed stream is
  sequential (#20).

## round 3: borrowing from the neighbours, Rust/Zig/C resizers (branch opt-scale, from 9efd16e)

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

## independent timing of every round-3 commit (supervisor, clean clone)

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

## compiler settings (round 3)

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

## ideas skipped without testing (untested, and left that way)

These were listed in the research notes but not tried in round 3 so far. Nothing here
has measured numbers.

- Cache-budget sizing of bands / ring (from [avir/lancir](https://github.com/avaneev/avir/blob/master/lancir.h), ~L600-830): low expected gain, since the ring is already small.
- Choosing vertical-first axis order for very asymmetric downscales (Pillow `Resample.c`, stb `stbir__should_do_vertical_first`): this tool scales both axes by the same factor, so it rarely applies, and it needs a second pipeline.
- Vertical scatter for more than 8x downscales (stb ~L6519-6565): the largest downscale here is 5x.
- Fixed-point i16 / madd kernels again (fast_image_resize, pillow-simd, zimg, Zig): rejected in round 2 at 2.5x-3.1x slower.
- Column tiling of the vertical filter: zenresize documented it as a negative result.
- AVX-512 / VNNI kernels written by hand: outside the x86-64-v3 default target (the v4/native builds above let the compiler use AVX-512 automatically).
- Horizontal tap-count specialisation for other widths (np == 5, 7, 8): only np == 6 was tried (`9af7f3c`).

### compiler figures: which set is right

Two sets of compiler figures were reported. They come from the **same** benchmark run
(one compiler benchmark CSV, 5 rounds); they differ only in how the 13 cases were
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

## final check of the round-3 result (supervisor, clean clone)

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

## projects read in round 3 (by DeepSeek V4.1 Flash Free) and what each contributed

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

## round 4: faster PNG reading and writing (branch opt-io, from 8c58d80)

Target: PNG reading (`decode_ms`) and PNG writing/saving (`encode_ms + write_ms`), plus
whole-command time (`wall_ms`). Scaling (`src/resample.blood`) was not touched, and
decoded output pixels stayed 100% identical to `8c58d80` across all 457 outputs.

**Fixed file-size rule (from `PLAN.md`):** over the 457 outputs that `8c58d80` writes in
the 472 size-case run (total `253,635,069` bytes, 57 outputs > 100 KiB): (1) total bytes
`<= 1.10x` baseline (`<= +10%`); (2) no single output > 100 KiB may be more than 10%
larger than `8c58d80`. Every experiment was timed against its direct parent with
`bench4.py` (7 alternating shuffled rounds after 1 warm-up; 9 rounds for the final
cumulative run and idle A/A), and checked against all 457 outputs for pixel identity,
byte identity, and the size rule. Raw data lives in `results/opt3/changes.csv` and
`results/opt3/*.csv`.

**A/A noise baselines on `8c58d80` (non-tiny 11-case sums):**
- Initial A/A (7 rounds, load ~3.1–4.3, `results/opt3/aa_8c58d80.csv`):
  1T: read `+1.62%`, encode `+3.00%`, write `+0.52%`, save `+2.91%`, wall `+1.57%`.
  8T: read `-0.35%`, encode `+2.26%`, write `+4.66%`, save `+2.63%`, wall `-2.78%`.
- Idle A/A (9 rounds, load ~1.2, `results/opt3/aa_idle_8c58d80.csv`):
  1T: read `-0.67%`, encode `-0.19%`, write `-2.01%`, save `-0.26%`, wall `-0.26%`.
  8T: read `-0.81%`, encode `+0.71%`, write `-1.53%`, save `+0.34%`, wall `+0.63%`.

**Sub-stage profile of `8c58d80` (before any edits):**
- Reading (`decode_ms`): `oversize_c4_components -2` (~49 ms) was ~65% inflate (~30–37 ms)
  and **~34% unfilter (~15–19 ms)**; `diagram_sequence_dark` (~7 ms) was ~55% inflate and
  **~44% unfilter (~3.0–3.7 ms)**; `syn_many_idat_8k -2` (4,610 IDAT chunks, 37.76 MiB)
  spent **8.6 ms (25%)** copying IDAT chunks into a contiguous `spill` buffer.
- Saving (`encode_ms + write_ms`): on large upscales (`diagram x4/x5`, `ui x4/x5`), LZ77
  match finding was **72–87% of `encode_ms`**, row filtering 4–15%, Huffman 7–10%,
  Adler-32 1–2.5%, and `assemble_png` 1–7%.

### 37. Static (fixed) Huffman blocks as a third block choice (`3583157`, reverted by `5af3ccb`) - undone, no measurable effect

- **What it does**: adds RFC 1951 fixed Huffman (`BTYPE=01`) with precomputed const code
  tables as a third block choice beside dynamic Huffman and stored in `emit_dynamic_block`,
  picking whichever has the lowest exact bit cost.
- **Source**: [libdeflate `deflate_flush_block`](https://github.com/ebiggers/libdeflate/blob/master/lib/deflate_compress.c).
- **Effect** (11-case sums vs `8c58d80`, 7 rounds):
  - 1T: read `147.36 -> 144.23` (`-2.13%`), enc `827.97 -> 842.36` (`+1.74%`), wr `30.60 -> 32.55` (`+6.36%`), save `858.57 -> 874.91` (`+1.90%`), wall `1552.53 -> 1601.57` (`+3.16%`).
  - 8T: read `147.08 -> 156.84` (`+6.64%`), enc `254.03 -> 251.09` (`-1.16%`), wr `30.80 -> 33.26` (`+8.00%`), save `284.83 -> 284.35` (`-0.17%`), wall `796.06 -> 799.38` (`+0.42%`).
- **File size**: 457/457 outputs **byte-identical** (`+0.000%`, worst any `+0.00%`, worst >100 KiB `+0.00%`; 13-case `+0.00%`). `pngenc` only handles `>= 32 KiB` rasters with 12,288-token filtered PNG blocks, where skewed zero/delta distributions always favour dynamic Huffman (or stored for pure noise) over fixed codes.
- **Verdict**: undone (no measurable effect, 0 bytes saved).

### 38. Make existing `Fast` mode the default (`93653c5`, reverted by `29fd0f2`) - undone, breaks file-size rule

- **What it does**: switches the default `CompressMode` in `src/main.blood` from `Balanced`
  to the existing `Fast` 2-way `hash4` + 1-way `hash3` matcher.
- **Source**: existing `Fast` preset in `src/pngenc.blood`.
- **Effect** (11-case sums vs `5af3ccb`, 7 rounds):
  - 1T: read `142.45 -> 142.66` (`+0.15%`), enc `866.41 -> 522.63` (`-39.68%`), wr `26.43 -> 26.77` (`+1.27%`), save `892.85 -> 549.40` (`-38.47%`), wall `1593.36 -> 1260.52` (`-20.89%`).
  - 8T: read `144.58 -> 148.77` (`+2.90%`), enc `242.09 -> 162.90` (`-32.71%`), wr `26.91 -> 27.94` (`+3.85%`), save `269.00 -> 190.84` (`-29.06%`), wall `753.15 -> 694.54` (`-7.78%`).
- **File size**: total `253,635,069 -> 259,905,021` (`+2.472%`), worst any `syn_greya16 x5` (`+123.35%`), **worst >100 KiB `real/grey_chord_labels.png x5` (`279,889 -> 327,487`, `+17.01%`)**; **10 files >100 KiB exceed +10%** (including `ui_tab_picker x3/x4`, `ui_player_screenshot x4/x5`, `grey_chart_ocr x2/x3/x4`). 13-case bytes `+8.56%`.
- **Verdict**: undone (breaks fixed size rule #2).

### 39. Shallow hash chain: depth 4, lazy 6, nice 32, insert 6, no interior `htbl3` (`9391df5`, reverted by `6344061`) - undone, breaks file-size rule

- **What it does**: lowers `Balanced` LZ77 parameters from `(24, 16, 96, 32)` to
  `(4, 6, 32, 6)` and stops updating `htbl3` inside `chain_insert4`.
- **Source**: own idea (middle mode between `Balanced` and `Fast`).
- **Effect** (11-case sums vs `29fd0f2`, 7 rounds):
  - 1T: read `135.51 -> 138.75` (`+2.40%`), enc `791.18 -> 559.87` (`-29.24%`), wr `26.53 -> 27.96` (`+5.42%`), save `817.70 -> 587.84` (`-28.11%`), wall `1480.66 -> 1265.34` (`-14.54%`).
  - 8T: read `139.60 -> 144.36` (`+3.41%`), enc `230.79 -> 166.83` (`-27.72%`), wr `28.51 -> 32.34` (`+13.46%`), save `259.30 -> 199.17` (`-23.19%`), wall `728.01 -> 661.60` (`-9.12%`).
- **File size**: total `253,635,069 -> 259,753,344` (`+2.412%`), worst any `syn_rgb8_trns x4` (`+63.88%`), **worst >100 KiB `real/grey_chord_labels.png x5` (`+13.92%`)**; **8 files >100 KiB exceed +10%**. 13-case bytes `+6.81%`.
- **Verdict**: undone (breaks fixed size rule #2; dropping `htbl3` interior inserts hurt 3-byte greyscale RGB8 matches).

### 40. Lighter Balanced hash chain: depth 6, lazy 8, nice 64, insert 16 (`635a14b`) - kept

- **What it does**: tunes the default `Balanced` LZ77 hash-chain parameters in
  `deflate_chunk_chain_into` from `(max_depth=24, max_lazy=16, nice_len=96, max_insert=32)`
  to `(6, 8, 64, 16)`, keeping `htbl3` interior match inserts so 3-byte matches on greyscale
  and UI images stay strong.
- **Source**: own idea (middle preset between `Balanced` and `Fast`).
- **Effect** (11-case sums vs `6344061`, 7 rounds):
  - 1T: read `151.41 -> 149.21` (`-1.45%`), enc `904.75 -> 688.26` (`-23.93%`), wr `27.96 -> 30.86` (`+10.38%`), save `932.71 -> 719.13` (`-22.90%`), wall `1666.81 -> 1428.10` (`-14.32%`).
  - 8T: read `143.31 -> 143.39` (`+0.06%`), enc `252.62 -> 198.38` (`-21.47%`), wr `28.49 -> 29.88` (`+4.85%`), save `281.11 -> 228.25` (`-18.80%`), wall `741.44 -> 696.34` (`-6.08%`).
- **File size**: **PASS with wide margin** — total `253,635,069 -> 256,451,839` (`+1.111%`),
  worst any `syn_rgb8_trns x4` (`+46.43%`), worst >100 KiB `real/grey_chord_labels.png x5`
  (`279,889 -> 295,762`, `+5.67%`), **0 files >100 KiB over +10%**. 13-case bytes `+3.12%`
  (`14,628,438 -> 15,084,453`). 0/457 pixel diffs; 272/457 byte-identical to `8c58d80`;
  1T==8T byte-identical.
- **Verdict**: kept (big saving win on both 1T and 8T, passes all tests and size rule).

### 41. Repeat-offset probe (`last_dist`) before hash-chain walk (`d1cd681`, reverted by `7276bcc`) - undone, slower

- **What it does**: remembers the distance of the last emitted match (`last_dist`) and
  checks `data[at - last_dist]` before walking the hash chain, short-circuiting matches
  `>= max_lazy` or seeding `chain_find_match4`.
- **Source**: [zune-image `FastMatchFinder` `rep1`](https://github.com/etemesi254/zune-image).
- **Effect** (11-case sums vs `635a14b`, 7 rounds):
  - 1T: read `144.31 -> 144.01` (`-0.20%`), enc `648.42 -> 682.21` (`+5.21%`), wr `29.47 -> 32.18` (`+9.18%`), save `677.89 -> 714.39` (`+5.38%`), wall `1377.80 -> 1422.34` (`+3.23%`).
  - 8T: read `148.42 -> 155.01` (`+4.44%`), enc `198.79 -> 204.60` (`+2.93%`), wr `29.48 -> 27.72` (`-5.97%`), save `228.27 -> 232.32` (`+1.78%`), wall `702.03 -> 719.58` (`+2.50%`).
- **File size**: slightly smaller (`+1.111% -> +1.096%` total, 13-case `-0.06%`).
- **Verdict**: undone (extra per-position probe/branch costs more than the shallow depth-6 hash chain saves).

### 42. Fixed `Up` filter on non-scored RGB rows (`0019d4c`, reverted by `006418b`) - undone, breaks file-size rule

- **What it does**: on the 7 of 8 RGB rows that are not scored by `filter_row_hint`,
  applies fixed `Up` (filter 2, pure `u8x32` `cur - up`) instead of reusing the sampled
  `hint` filter.
- **Source**: [fpng](https://github.com/richgel999/fpng) and [image-rs/png `Compression::Fastest`](https://github.com/image-rs/image-png).
- **Effect** (11-case sums vs `7276bcc`, 7 rounds):
  - 1T: read `153.77 -> 144.63` (`-5.94%`), enc `657.07 -> 605.99` (`-7.77%`), wr `29.34 -> 28.57` (`-2.62%`), save `686.41 -> 634.57` (`-7.55%`), wall `1387.89 -> 1314.03` (`-5.32%`).
  - 8T: read `143.65 -> 143.00` (`-0.46%`), enc `188.54 -> 192.68` (`+2.20%`), wr `27.62 -> 28.01` (`+1.39%`), save `216.17 -> 220.69` (`+2.09%`), wall `671.15 -> 683.20` (`+1.79%`).
- **File size**: total `253,635,069 -> 264,887,344` (`+4.436%`), **worst >100 KiB `real/ui_tab_picker.png x2` (`486,547 -> 541,325`, `+11.26%`)**, 1 file >100 KiB over +10%. 13-case bytes `+3.62%` over parent.
- **Verdict**: undone (breaks fixed size rule #2 and did not help 8T save).

### 43. Content-change block splitting (`635e162`, reverted by `c4cabc1`) - undone, slower

- **What it does**: replaces fixed 12,288-token block splits with libdeflate/zune's
  10-bucket literal/match observation heuristic (`BlockSplitStats`, checked every 512
  tokens, minimum 5,000 bytes, hard cap 32,768 tokens).
- **Source**: [libdeflate](https://github.com/ebiggers/libdeflate) and [zune-image `zune_block.rs`](https://github.com/etemesi254/zune-image).
- **Effect** (11-case sums vs `006418b`, 7 rounds):
  - 1T: read `137.64 -> 140.07` (`+1.77%`), enc `632.82 -> 669.85` (`+5.85%`), wr `33.72 -> 30.94` (`-8.23%`), save `666.54 -> 700.80` (`+5.14%`), wall `1338.75 -> 1382.05` (`+3.23%`).
  - 8T: read `133.63 -> 133.94` (`+0.23%`), enc `181.03 -> 185.73` (`+2.59%`), wr `34.98 -> 31.28` (`-10.59%`), save `216.02 -> 217.01` (`+0.46%`), wall `656.30 -> 655.21` (`-0.17%`).
- **File size**: saved `-412 KiB` (`+1.111% -> +0.948%` total; worst >100 KiB `+5.63%`; 13-case `-0.26%`).
- **Verdict**: undone (per-token observation counting regressed encode speed).

### 44. 4-way inline-bucket hash-table matchfinder (`e140614`, reverted by `da4b26d`) - undone, marginal / unit test fail

- **What it does**: replaces the separate `prev` hash-chain ring with an 8,192 x 4-way
  inline-bucket hash table (all 4 candidates in one 16-byte slice, 64 KiB less scratch RAM)
  plus full-window `hash3` and 1-step lazy matching.
- **Source**: [libdeflate `ht_matchfinder.h`](https://github.com/ebiggers/libdeflate/blob/master/lib/ht_matchfinder.h).
- **Effect** (11-case sums vs `c4cabc1`, 7 rounds):
  - 1T: read `126.31 -> 130.23` (`+3.10%`), enc `602.10 -> 584.95` (`-2.85%`), wr `30.23 -> 32.54` (`+7.62%`), save `632.34 -> 617.49` (`-2.35%`), wall `1262.68 -> 1242.73` (`-1.58%`).
  - 8T: read `130.27 -> 128.46` (`-1.39%`), enc `130.25 -> 123.40` (`-5.26%`), wr `31.30 -> 32.17` (`+2.79%`), save `161.55 -> 155.57` (`-3.70%`), wall `564.37 -> 558.65` (`-1.01%`).
- **File size**: total `+1.605%` (`+0.49%` vs parent), worst >100 KiB `+6.50%`, 13-case `+0.91%`. Failed existing `Balanced <= Fast` unit test on synthetic periodic data (`3953 > 3913`).
- **Verdict**: undone (small speed gain near noise, larger files, failed unit test).

### 45. Try `image.png.try_fast_inflate` before `std.compress.deflate.inflate_into_exact` (`0237f97`, reverted by `d0cf1ea`) - undone, no measurable effect

- **What it does**: calls Blood's `image.png.try_fast_inflate` (12-bit SoA literal-only /
  stored inflater) before `std.compress.deflate.inflate_into_exact` in `pngdec.decode_fast`,
  falling back when it returns `.None`.
- **Source**: Blood `pkg/image/png/zlib.blood` (https://github.com/anomalyco/blood).
- **Effect** (11-case sums vs `da4b26d`, 7 rounds):
  - 1T: read `140.74 -> 152.02` (`+8.01%`, noise spike on oversize -5), save `669.85 -> 671.99` (`+0.32%`), wall `1349.41 -> 1375.39` (`+1.93%`).
  - 8T: read `142.94 -> 146.18` (`+2.26%`), save `161.81 -> 162.72` (`+0.56%`), wall `588.53 -> 593.29` (`+0.81%`).
  - Extra check on `syn_many_idat_8k -2` (`0x78 0x01` stored blocks): `decode_ms` `35.3 -> 32.0 ms`.
- **File size**: unchanged (byte-identical to parent).
- **Verdict**: undone (none of the 13 benchmark PNGs use `0x78 0x01` literal-only streams, so it always returns `.None`).

### 46. Parallel 2-pass RGB8 unfilter across `None`/`Sub` restart rows (`d5bff7e`) - kept

- **What it does**: PNG rows with filter `0` (`None`) or `1` (`Sub`) do not depend on the
  row above. For RGB8 rasters `>= 1.5 MiB`, Pass 0 validates all filter bytes and finds
  each chunk's first `None`/`Sub` row; Pass 1 unfilters each chunk's independent suffix
  `[first_indep .. c_rows)` in parallel via `std.tasks.par_for_chunks_mut`; Pass 2
  snapshots the ready last row of each preceding chunk (~62 KiB) and unfilters all ready
  chunk prefixes `[0 .. first_indep)` in parallel too (with sequential fallback for any
  chunk whose predecessor lacked a `None`/`Sub` row). Zero `unsafe`, bit-identical to 1T.
- **Source**: own idea (from sub-stage profiling showing unfilter was 34–44% of `decode_ms`).
- **Effect** (11-case sums vs `d0cf1ea`, 7 rounds):
  - 1T: read `126.27 -> 128.44` (`+1.73%`), save `625.26 -> 638.49` (`+2.12%`), wall `1240.05 -> 1256.94` (`+1.36%`).
  - 8T: **read `129.00 -> 101.94` (`-20.98%`)**, save `160.21 -> 155.89` (`-2.70%`), **wall `561.44 -> 527.21` (`-6.10%`)**.
  - Per-case 8T read: `oversize -2` `44.46 -> 34.39 ms` (`-23%`, wall `-15%`), `oversize -5` `44.95 -> 35.65 ms` (`-21%`, wall `-11%`), `diagram` `-14%` to `-35%`.
- **File size**: unchanged (457/457 byte-identical to parent, 1T==8T byte-identical). Peak RSS `+0.5–0.7 MiB` on `oversize` (62 KiB boundary snapshot + worker stack).
- **Verdict**: kept (large, clean 8T read and wall-time win).

### 47. SIMD 4-row mixed Up/Paeth wavefront and `i16x8` single-row Paeth/Avg unfilters (`7692f24`) - kept

- **What it does**: real PNGs have isolated `Sub`/`Average` rows that break 8-row wavefronts,
  previously dropping 74–141 Paeth rows and 70 Average rows per image down to byte-by-byte
  scalar code. Adds a 4-row `u8x16` mixed Up/Paeth diagonal wavefront (`wave4_rgb_up_paeth`),
  dispatches pure 8/4-row Paeth/Avg runs to `image.png_wave8_rgb` / `image.png_wave4_rgb`,
  adds 4-pixel `i16x8` SIMD single-row Paeth/Average helpers (`unfilter_paeth3_simd` /
  `unfilter_avg3_simd`), and streamlines `wave8_rgb_up_paeth`'s loop bounds.
- **Source**: Blood `pkg/image/png/{unfilter,wave}.blood` (https://github.com/anomalyco/blood) + own idea.
- **Effect** (11-case sums vs `d5bff7e`, 7 rounds):
  - 1T: **read `130.74 -> 122.31` (`-6.45%`)**, save `618.86 -> 611.51` (`-1.19%`), wall `1239.53 -> 1216.63` (`-1.85%`).
  - 8T: **read `103.59 -> 98.15` (`-5.26%`)**, save `151.21 -> 150.50` (`-0.48%`), wall `519.44 -> 508.10` (`-2.18%`).
  - Per-case read: `ui_tab_picker` `-7%` to `-26%`, `diagram x5` `-21%` 1T / `-6%` 8T, `oversize -2/-5` `-4%` to `-7%`.
- **File size**: unchanged (457/457 byte-identical to parent, 1T==8T byte-identical). Peak RSS unchanged.
- **Verdict**: kept (consistent read win on both 1T and 8T).

### 48. Single-pass IDAT spans and zero-copy streaming inflate for multi-IDAT stored PNGs (`82bcd47`) - kept

- **What it does**: collects IDAT `(offset, len)` spans in one pass during chunk validation
  (removing the third chunk scan) and streams stored-block RFC 1950 zlib streams directly
  across multiple IDAT chunks into `raw` without allocating or copying a contiguous `spill`
  buffer (verifying zlib header, `NLEN`, exact `expected` length, no trailing bytes, and
  Adler-32; falling back cleanly to `spill` + `inflate_into_exact` on any compressed block).
- **Source**: own idea (Candidate #7: avoid IDAT gather copy for multi-IDAT files).
- **Effect** (7 rounds vs `7692f24`):
  - **4,610-IDAT `syn_many_idat_8k.png -2`** (37.76 MiB stored): 1T read `41.06 -> 18.59 ms`
    (`-54.7%`), wall `456.8 -> 434.0 ms` (`-5.0%`), **peak RSS `110.9 -> 74.9 MiB` (`-36.0 MiB`)**;
    8T read `44.26 -> 20.14 ms` (`-54.5%`), wall `202.7 -> 181.9 ms` (`-10.3%`), **peak RSS `111.0 -> 76.0 MiB` (`-35.0 MiB`)**.
  - 13 compressed benchmark cases: 1T read `126.60 -> 122.63` (`-3.14%`), wall `-2.17%`; 8T read `101.82 -> 108.90` (`+6.95%`, single noise blip on oversize -5), wall `+1.39%`.
- **File size**: unchanged (457/457 byte-identical to parent). Added 5 malformed/truncated multi-IDAT tests.
- **Verdict**: kept (halves decode time and cuts 36 MiB peak RAM on multi-IDAT stored PNGs with zero downside on compressed PNGs).

### 49. Parallel per-stripe CRC-32 combined via GF(2) `crc32_combine` (`41e86f5`, reverted by `5e2a495`) - undone, slower on 8T

- **What it does**: computes each stripe's IEEE 802.3 CRC-32 inside the parallel worker
  and combines them in `assemble_png` via GF(2) matrix squaring instead of running
  single-threaded `std.hash.crc32_from` over the assembled IDAT.
- **Source**: own idea (zlib `crc32_combine` technique).
- **Effect** (11-case sums vs `82bcd47`, 7 rounds):
  - 1T: read `123.37 -> 123.13` (`-0.20%`), enc `635.62 -> 630.12` (`-0.87%`), wr `28.75 -> 29.69` (`+3.26%`), save `664.37 -> 659.81` (`-0.69%`), wall `1300.28 -> 1293.67` (`-0.51%`).
  - 8T: read `104.22 -> 106.21` (`+1.91%`), enc `126.53 -> 136.24` (`+7.68%`), wr `30.67 -> 30.19` (`-1.57%`), save `157.20 -> 166.43` (`+5.87%`), wall `536.21 -> 547.45` (`+2.10%`).
- **File size**: unchanged (byte-identical).
- **Verdict**: undone (Blood's single-pass PCLMULQDQ `crc32_from` is ~0.3 ms on 4.7 MiB, cheaper than 16x scalar GF(2) matrix squarings + per-stripe passes).

### 50. Sample PNG row filter scoring 1 in 16 rows instead of 1 in 8 (`169d8e7`, reverted by `d9bcc27`) - undone, no measurable effect

- **What it does**: changes stride-sampled row filter scoring from `(dy & 7) == 0` to
  `(dy & 15) == 0`, keeping adaptive `hint` reuse on non-scored rows.
- **Source**: own idea.
- **Effect** (11-case sums vs `5e2a495`, 7 rounds):
  - 1T: read `-0.84%`, enc `579.34 -> 572.27` (`-1.22%`), save `610.95 -> 602.22` (`-1.43%`), wall `-0.79%`.
  - 8T: read `-3.24%`, enc `116.95 -> 116.42` (`-0.45%`), save `145.31 -> 146.09` (`+0.54%`), wall `-0.84%`.
- **File size**: nearly unchanged (`+1.111% -> +1.119%` total, worst >100 KiB `+5.61%`, 13-case `+0.06%`).
- **Verdict**: undone (within A/A noise; scoring 1 in 8 rows is already a tiny share of `encode_ms`).

### 51. Increase Balanced block token limit 12,288 -> 24,576 (`44252a4`, reverted by `d8be36e`) - undone, no measurable effect

- **What it does**: doubles `CHAIN_BLOCK_TOKENS` from `12,288` to `24,576` (inside the
  existing `32,776`-token buffer) to halve Huffman tree builds and dynamic headers.
- **Source**: own idea (libdeflate larger fast-level blocks).
- **Effect** (11-case sums vs `d9bcc27`, 7 rounds):
  - 1T: read `-0.05%`, enc `569.75 -> 566.42` (`-0.58%`), save `599.85 -> 597.69` (`-0.36%`), wall `-0.81%`.
  - 8T: read `+5.59%`, enc `117.79 -> 114.27` (`-2.99%`), save `146.00 -> 143.28` (`-1.86%`), wall `-2.03%`.
- **File size**: saved `-417 KiB` (`+1.111% -> +0.946%` total, worst >100 KiB `+5.64%`, 13-case `+0.21%`).
- **Verdict**: undone (speed change within A/A noise).

### 52. Try `image.png.try_fast_zlib_inflate` before `inflate_into_exact` (`a6335ef`, reverted by `e78c4f0`) - undone, slower

- **What it does**: calls Blood `pkg/image`'s general 11-bit multi-symbol zlib inflater
  (`image.png.try_fast_zlib_inflate`) before `std.compress.deflate.inflate_into_exact`.
- **Source**: Blood `pkg/image/png/zlib/inflate.blood` (https://github.com/anomalyco/blood).
- **Effect** (11-case sums vs `d8be36e`, 7 rounds):
  - 1T: **read `121.97 -> 144.80` (`+18.71%`)**, save `620.96 -> 606.11` (`-2.39%`), wall `-0.09%`.
  - 8T: **read `99.73 -> 125.02` (`+25.36%`)**, save `145.84 -> 145.20` (`-0.44%`), wall `501.20 -> 521.89` (`+4.13%`).
- **File size**: unchanged (byte-identical).
- **Verdict**: undone (`std.compress.deflate.inflate_into_exact`'s 12-bit/10-bit fused-step AVX2 loop with 64-byte copies and incremental Adler-32 is substantially faster on every image).

### 53. Skip `htbl3` updates on interior match positions and lazy steps (`7ee7064`, reverted by `392917b`) - undone, slower and larger

- **What it does**: removes `htbl3` writes inside `chain_insert4` and skips `htbl3`
  reads/writes during lazy steps (`prev_len > 0`).
- **Source**: own idea.
- **Effect** (11-case sums vs `e78c4f0`, 7 rounds):
  - 1T: read `+0.69%`, enc `570.01 -> 582.01` (`+2.11%`), save `598.14 -> 612.31` (`+2.37%`), wall `+1.17%`.
  - 8T: read `-1.43%`, enc `117.58 -> 122.66` (`+4.32%`), save `145.27 -> 152.48` (`+4.96%`), wall `+0.84%`.
- **File size**: larger (`+1.111% -> +1.278%` total, worst >100 KiB `+5.90%`, 13-case `+0.72%`).
- **Verdict**: undone (missing 3-byte matches emitted more literal tokens and cost more time than the hash writes saved).

### 54. Tighten Balanced hash chain to depth 3, lazy 5, nice 48, insert 12 (`884dc72`, reverted by `5067e86`) - undone, failed unit test

- **What it does**: tightens `Balanced` LZ77 parameters from `(6, 8, 64, 16)` to `(3, 5, 48, 12)`.
- **Source**: own idea (middle preset tuning).
- **Effect** (11-case sums vs `392917b`, 7 rounds):
  - 1T: read `+1.49%`, enc `628.62 -> 554.33` (`-11.82%`), save `657.35 -> 586.03` (`-10.85%`), wall `1294.24 -> 1224.38` (`-5.40%`).
  - 8T: read `+6.63%`, enc `130.92 -> 115.19` (`-12.02%`), save `160.24 -> 144.37` (`-9.91%`), wall `-0.43%`.
- **File size**: total `+2.105%`, worst >100 KiB `real/ui_player_screenshot.png x5` (`+9.88%`, only 0.12% margin), 13-case `+2.92%`. Failed existing `Balanced <= Fast` unit test (`5106 > 3913`).
- **Verdict**: undone (failed existing unit test and razor-thin size margin).

### 55. Tighten Balanced hash chain to depth 4, lazy 6, nice 64, insert 16 (`dae899d`, reverted by `f5097ce`) - undone, failed unit test

- **What it does**: tightens `Balanced` LZ77 depth and lazy limit from `(6, 8, 64, 16)` to `(4, 6, 64, 16)`.
- **Source**: own idea (middle preset tuning).
- **Effect** (11-case sums vs `5067e86`, 7 rounds):
  - 1T: read `-0.62%`, enc `586.41 -> 548.79` (`-6.42%`), save `616.49 -> 575.38` (`-6.67%`), wall `1224.90 -> 1174.14` (`-4.14%`).
  - 8T: read `+0.40%`, enc `116.55 -> 109.55` (`-6.01%`), save `145.17 -> 137.83` (`-5.06%`), wall `501.53 -> 494.86` (`-1.33%`).
- **File size**: total `+1.584%`, worst >100 KiB `real/grey_chord_labels.png x5` (`+9.84%`), 13-case `+1.34%`. Failed existing `Balanced <= Fast` unit test (`4213 > 3913`).
- **Verdict**: undone (failed existing unit test and razor-thin size margin).

### 56. PNG row-stride match hint (`at - row_stride`) before hash-chain walk (`73c1dff`, reverted by `9e714f8`) - undone, no speedup & breaks size rule

- **What it does**: passes the filtered PNG `row_stride` (`1 + 3*ow` / `1 + 4*ow`) into
  `deflate_chunk_chain_into` and probes `data[at - row_stride]` before the hash table /
  chain walk, short-circuiting matches `>= max_lazy` (skipping interior inserts) or
  seeding `chain_find_match4`.
- **Source**: [LastPNG `deflate/parse.rs`](https://github.com/homm/lastpng/blob/main/deflate/parse.rs).
- **Effect** (11-case sums vs `9897209`, 7 rounds):
  - 1T: read `116.75 -> 114.76` (`-1.70%`), enc `559.10 -> 552.63` (`-1.16%`), wr `29.39 -> 30.16` (`+2.61%`), save `588.50 -> 582.79` (`-0.97%`), wall `1159.85 -> 1147.22` (`-1.09%`).
  - 8T: read `95.71 -> 97.65` (`+2.03%`), enc `106.79 -> 108.98` (`+2.05%`), wr `31.34 -> 30.62` (`-2.28%`), save `138.12 -> 139.60` (`+1.07%`), wall `467.15 -> 472.30` (`+1.10%`).
- **File size**: total `253,635,069 -> 257,275,564` (`+1.435%`), **worst >100 KiB `real/grey_chord_labels.png x5` (`279,889 -> 308,582`, `+10.25%`, FAIL)**; 13-case bytes `+0.91%`.
- **Verdict**: undone (no measurable speedup and broke size rule #2; on Up/Paeth-filtered PNG rows, identical vertical pixels already collapse to zero runs caught by `rle_len_simd`).

### 57. Try `image.png.try_soa_zlib_inflate_cap` (12/13-bit SoA) before `inflate_into_exact` (`c56f8aa`, reverted by `7c18d34`) - undone, no measurable effect

- **What it does**: tries Blood `pkg/image`'s 12/13-bit SoA literal-dominant inflater
  (`image.png.try_soa_zlib_inflate_cap`, matching `inflate_rows_with_cap`'s `>= 30%`
  compressed/raw ratio gate) before `std.compress.deflate.inflate_into_exact` in
  `pngdec.decode_fast`.
- **Source**: Blood `pkg/image/png/zlib/inflate.blood` (https://github.com/anomalyco/blood).
- **Effect** (11-case sums vs `9e714f8`, 7 rounds):
  - 1T: read `119.36 -> 121.07` (`+1.43%`), save `-0.36%`, wall `-0.53%`.
  - 8T: read `100.17 -> 101.58` (`+1.41%`), save `-0.48%`, wall `+0.16%`.
  - Extra 15-round alternating check on high-entropy `syn_photo_640x480 -2` (60.4% ratio, where SoA activates): 1T `decode_ms` `1.910 -> 1.897 ms` (`-0.7%`).
- **File size**: unchanged (byte-identical).
- **Verdict**: undone (none of the 13 benchmark PNGs exceed the 30% ratio gate — they range from 1.1% to 13.2% — and even at 60.4% ratio the gain was inside noise).

### 58. Pre-packed len/dist spelling tables and 3-literal 64-bit batching (`1e896e3`, reverted by `b83ae61`) - undone, no measurable effect

- **What it does**: precomputes a 259-entry `len_tbl` and 30-entry `dist_tbl` once per
  block in `emit_dynamic_block` (2 table lookups per match instead of 8) and batches up
  to 3 consecutive literals into one 64-bit `fast_put_slice` store.
- **Source**: Blood `std/compress/deflate/encode/huff.blood` and [LastPNG `deflate/bitstream.rs`](https://github.com/homm/lastpng/blob/main/deflate/bitstream.rs).
- **Effect** (11-case sums vs `7c18d34`, 7 rounds):
  - 1T: read `-3.33%`, enc `607.37 -> 601.54` (`-0.96%`), save `637.16 -> 629.93` (`-1.14%`), wall `-1.46%`.
  - 8T: read `+2.18%`, enc `122.59 -> 120.49` (`-1.72%`), save `152.83 -> 150.05` (`-1.82%`), wall `-0.52%`.
- **File size**: unchanged (457/457 byte-identical to parent).
- **Verdict**: undone (within A/A noise; `emit_dynamic_block` already used 64-bit `fast_put_slice` + 2-literal batching and Huffman spelling is ~8% of `encode_ms`).

### 59. Byte-subsampled 5-filter scoring (1/8 blocks) on scored RGB rows (`5327dc4`, reverted by `06252fd`) - undone, no measurable effect

- **What it does**: on the 1 in 8 scored RGB rows (`width >= 64`), scores one 32-byte
  block every 256 bytes (1/8 of row bytes) using `u8x32` wrapped-delta sums to choose
  `hint`, then emits once with `filter_rgb_direct`.
- **Source**: [LastPNG `src/row_ops.rs`](https://github.com/homm/lastpng/blob/main/src/row_ops.rs) and [fpnge `SelectPredictorApprox`](https://github.com/veluca93/fpnge).
- **Effect** (11-case sums vs `b83ae61`, 7 rounds):
  - 1T: read `-0.16%`, enc `676.72 -> 665.30` (`-1.69%`), save `706.83 -> 696.19` (`-1.51%`), wall `-1.57%`.
  - 8T: read `+0.01%`, enc `127.42 -> 126.26` (`-0.91%`), save `157.16 -> 156.40` (`-0.49%`), wall `+0.67%`.
- **File size**: total `+1.204%`, worst >100 KiB `real/ui_tab_picker.png x2` (`+7.59%`, up from `+3.65%`), 13-case `+0.63%`.
- **Verdict**: undone (within A/A noise while growing `ui_tab_picker x2` by `+3.8%`).

### 60. Generalized 8-row mixed Up/Average/Paeth AVX2 wavefront (`470ebfc`, reverted by `78ede98`) - undone, no measurable effect

- **What it does**: extends 8-row AVX2 diagonal-wavefront unfiltering to arbitrary mixes
  of `Up` (2), `Average` (3), and `Paeth` (4) rows via two `boolx32` lane masks
  (`wave8_rgb_up_avg_paeth`), keeping specialized paths when `avg_mask` is 0 or `0xff`.
- **Source**: Round 4 research notes Reading #3.
- **Effect** (vs `06252fd`):
  - 7-round `bench4`: 1T read `125.23 -> 120.09` (`-4.11%`), wall `+1.41%`; 8T read `100.10 -> 98.58` (`-1.52%`), wall `-1.18%`.
  - 9-round confirmation: `oversize -2` 1T `-1.48%` / 8T `+0.97%`; `poster_mushroom_guide -2` (194 Average rows) 1T `+1.06%` / 8T `-4.00%`.
- **File size**: unchanged (byte-identical).
- **Verdict**: undone (within noise; #47's SIMD 4-row wavefront and `i16x8` single-row Average/Paeth kernels already captured the speedup).

### 61. Raise max stripes from 16 to 32 with 128 KiB target (`14b227a`, reverted by `97c6f46`) - undone, 1T regression

- **What it does**: lowers the stripe target from 256 KiB to 128 KiB and raises the cap
  from 16 to 32 in `encode_rgba_par` and `run_fused_plan` for finer 8T work-stealing.
- **Source**: Round 4 research notes Saving #10.
- **Effect** (9-round confirmation vs `78ede98`, `results/opt3/exp25_stripe32_confirm9.csv`):
  - 1T: read `-0.33%`, **scale `298.68 -> 320.23` (`+7.22%`)**, enc `+2.34%`, save `+2.71%`, **wall `1254.07 -> 1290.86` (`+2.93%`)**.
  - 8T: read `-1.46%`, enc `120.64 -> 114.70` (`-4.93%`), save `150.89 -> 146.33` (`-3.02%`), wall `508.75 -> 496.34` (`-2.44%`).
- **File size**: total `+1.126%` (`+0.015%` vs parent), worst >100 KiB `+6.03%`, 13-case `+0.05%`. Peak RSS rose up to `+1.3 MiB` (`diagram x4`).
- **Verdict**: undone (2x stripe allocations and vertical-tap boundary overlap regressed 1T wall `+2.93%` / scaling `+7.22%` and peak RSS for only `-2.44%` 8T wall).

### 62. Record IDAT spans in `pngio.scan` to skip duplicate chunk walk (`4fc0955`, reverted by `f1953bb`) - undone, no measurable effect

- **What it does**: records `IdatSpan` offsets/lengths and chunk-order flags during
  `pngio.scan` so `pngdec.decode_fast` skips its second chunk walk.
- **Source**: Round 4 research notes Reading #10.
- **Effect** (11-case sums vs `97c6f46`, 7 rounds):
  - 1T: read `118.19 -> 119.88` (`+1.43%`), save `+1.42%`, wall `+0.96%`.
  - 8T: read `97.00 -> 98.37` (`+1.42%`), save `+1.34%`, wall `-1.63%`.
- **File size**: unchanged (byte-identical).
- **Verdict**: undone (within A/A noise; rescanning 33–142 chunk headers takes `< 0.01 ms`).

Not listed as a speed technique: `d5a7989` (unit tests for mixed stored+compressed multi-IDAT fallback and varied PNG types: palette, grey, grey+alpha, RGBA, 16-bit, tRNS, Adam7; no expected speed effect).

### cumulative round 4 result: `8c58d80` vs final (`d5a7989`, 9 alternating rounds on idle machine)

Four kept speed commits: `635a14b` (lighter Balanced LZ77), `d5bff7e` (parallel 2-pass RGB8 unfilter), `7692f24` (SIMD 4-row wavefront + `i16x8` Paeth/Avg fallbacks), and `82bcd47` (single-pass IDAT spans + zero-copy multi-IDAT stored inflate). Idle A/A noise in the same session: `< 0.8%` on read/save/wall (`results/opt3/aa_idle_8c58d80.csv`).

| Stage (11 non-tiny cases sum, ms) | 1T `8c58d80` | 1T final | 1T change | 8T `8c58d80` | 8T final | 8T change |
|---|---:|---:|---:|---:|---:|---:|
| Read (`decode_ms`) | 124.05 | 121.70 | -1.89% | 125.57 | **94.94** | **-24.39%** |
| Scale (`resample_ms`, untouched) | 288.32 | 287.83 | -0.17% | 61.89 | 59.90 | -3.23% |
| Encode (`encode_ms`) | 733.41 | **563.38** | **-23.18%** | 145.09 | **117.79** | **-18.81%** |
| Write (`write_ms`) | 27.84 | 28.25 | +1.49% | 25.73 | 29.27 | +13.78% |
| Save (`encode_ms + write_ms`) | 761.25 | **591.64** | **-22.28%** | 170.82 | **147.06** | **-13.91%** |
| **Whole command (`wall_ms`)** | **1357.77** | **1181.84** | **-12.96%** | **551.04** | **486.86** | **-11.65%** |

Extra multi-IDAT 4,610-chunk case (`syn_many_idat_8k.png -2`, 7 alternating rounds):
1T read `41.06 -> 18.59 ms` (`-54.7%`), wall `456.8 -> 434.0 ms` (`-5.0%`), RSS `110.9 -> 74.9 MiB`;
8T read `44.26 -> 20.14 ms` (`-54.5%`), wall `202.7 -> 181.9 ms` (`-10.3%`), RSS `111.0 -> 76.0 MiB`.

### final round 4 correctness check

| Check | Result |
|---|---|
| `blood check`, `blood lint`, `blood test` | **70 of 70** tests pass (67 original + 3 new Round 4 test functions); 0 lint findings in `src/` |
| 472 size cases (59 images x 8 factors) | **457 ok** with exact expected size, **15 refused** as expected, **0 failed** |
| Bad-input cases (`scripts/invalid_inputs.sh`) | **38 cases, 0 failed** |
| Pillow comparison (457 outputs, `ulimit -v 4000000`) | **427 pass, 30 fail** — exact same 30 known misses as `8c58d80` (worst max 3, worst mean 0.7750) |
| Decoded pixels vs `8c58d80` (all 457 outputs) | **0/457 pixel diffs** (100% pixel-identical; `src/resample.blood` untouched) |
| Byte-identical outputs vs `8c58d80` | 272/457 byte-identical (185 larger files recompressed by `635a14b`; commits `d5bff7e`, `7692f24`, `82bcd47` are 457/457 byte-identical to their parents) |
| 1-thread vs 8-thread outputs (all 457 outputs) | **457/457 byte-identical** (0 diffs) |
| File-size rule (457 outputs vs `8c58d80`) | **PASS**: total `253,635,069 -> 256,451,839` (**+1.111%** <= +10%), worst any `syn_rgb8_trns x4` (`+46.43%`), worst >100 KiB `real/grey_chord_labels.png x5` (`279,889 -> 295,762`, **+5.67%** <= +10%), **0 files >100 KiB over +10%**. Secondary 13-case benchmark total: `14,628,438 -> 15,084,453` (`+3.12%`) |
| Peak memory | Within `0.2–0.7 MiB` on benchmark images (`oversize -2` 1T `56.3 -> 56.9` / 8T `69.3 -> 70.1 MiB`); `-36 MiB` on `syn_many_idat_8k` |
| `unsafe` / checksums / bounds / atomic write | **0 `unsafe`** in `src/`; all CRCs, Adler-32s, bounds checks, and `Fs.write_atomic` intact |

### round 4 amendment (24 Dec 2026): keeping the faster saving; per-file 10% limit dropped

On 24 Dec 2026 William was told that the faster saving cut save time by 23–29% on 8 cores
but broke the 10% per-large-file limit that the supervisor (Vampir) had chosen, and replied:
"That's a huge speed improvement! We should definitely keep it". William decided to keep the
faster saving; the size limits — both the original ones and the amended ones below — were
chosen by the supervisor when updating `PLAN.md`:
- **Rule 2 (no single file > 100 KiB more than 10% larger than `8c58d80`) is DROPPED.**
- **Rule 1 stays**: total bytes over all 457 test outputs must stay `<= 1.10x` `8c58d80`
  (`<= +10%`), and decoded output pixels must remain 100% identical to `8c58d80`.
- Growth of up to about **17%** on the worst single file > 100 KiB is accepted; any change
  pushing a file > 100 KiB well past ~17% is rejected and reported.

**Triage of earlier Round 4 reverts under the amended rule:**
- **Re-applied & kept**: `#38` `Fast` mode as default (`93653c5` -> `655622e`, won the 5-way
  comparison decisively on both 8T wall and 8T save; total `+2.47%`, worst >100 KiB `+17.01%`),
  and `#42` fixed `Up` filter on non-scored RGB rows (`0019d4c` -> `787f0e4`, paired with
  `Fast` for another `-8.5%` 1T / `-6.2%` 8T save while *reducing* worst >100 KiB from `+17.01%`
  to `+15.98%`).
- **Re-applied, compared, then reverted**: `#39` shallower `Balanced` search (`9391df5` ->
  `9712d9e`, reverted by `bc8577e`) — tested in the 5-way alternating run and beaten by
  `Fast` default on both 8T wall (`487.8` vs `517.9 ms`) and 8T save (`124.4` vs `148.7 ms`);
  reverting `9712d9e` keeps optional `BLOOD_LANCZOS_COMPRESS=balanced` at the stronger `635a14b`
  preset.
- **Left rejected (not re-applied)**: every idea that had **no speed gain or was slower**
  (`#37` static Huffman, `#41` repeat-offset probe, `#43` content-change block splitting,
  `#44` 4-way inline-bucket `ht_matchfinder`, `#45`/`#52`/`#57` package inflaters, `#49`
  parallel `crc32_combine`, `#50`/`#59` cheaper filter scoring, `#51` 24K blocks, `#53` skip
  interior `htbl3`, `#56` LastPNG row-stride match hint, `#60` generalized Up/Avg/Paeth
  wavefront, `#61` 32 stripes, `#62` IDAT spans in `scan`) or failed existing unit tests
  (`#54`, `#55`).

#### 5-way head-to-head alternating comparison (`results/opt3/exp27_compare_saving_defaults.csv`, 7 shuffled rounds)

All five binaries timed in ONE alternating session (with `8c58d80` A/A pair):

| Variant | 1T read (ms) | 1T save (ms) | 1T wall (ms) | 8T read (ms) | 8T save (ms) | 8T wall (ms) | 457-file total vs `8c58d80` | Worst >100 KiB |
|---|---:|---:|---:|---:|---:|---:|---|---|
| `8c58d80` (`baseA`) | 130.61 | 838.38 | 1481.04 | 135.96 | 190.45 | 593.71 | `+0.00%` | `+0.00%` |
| `8c58d80` (`baseB` A/A) | 129.69 (-0.7%) | 814.20 (-2.9%) | 1447.97 (-2.2%) | 134.16 (-1.3%) | 186.18 (-2.2%) | 587.36 (-1.1%) | `+0.00%` | `+0.00%` |
| `bal6` (`635a14b` + decode wins) | 125.59 (-3.8%) | 638.08 (-23.9%) | 1274.20 (-14.0%) | 107.51 (-20.9%) | 156.03 (-18.1%) | 525.97 (-11.4%) | `+1.11%` | `+5.67%` (`grey_chord_labels x5`) |
| `shallow` (`9712d9e` / `9391df5`) | 121.83 (-6.7%) | 578.54 (-31.0%) | 1183.50 (-20.1%) | 103.73 (-23.7%) | 148.72 (-21.9%) | 517.87 (-12.8%) | `+2.41%` | `+13.92%` (`grey_chord_labels x5`) |
| **`fast` (`655622e` / `93653c5`)** | **121.95 (-6.6%)** | **515.06 (-38.6%)** | **1131.68 (-23.6%)** | **101.75 (-25.2%)** | **124.35 (-34.7%)** | **487.78 (-17.8%)** | **`+2.47%`** | **`+17.01%`** (`grey_chord_labels x5`) |

### 63. Re-apply shallower Balanced search (`9712d9e`, reverted by `bc8577e`) - undone, beaten by `Fast` default

- **What it does**: re-applied `9391df5` (`depth=4, lazy=6, nice=32, insert=6`, no interior
  `htbl3`) from kept state `158d724` for the 5-way head-to-head run above.
- **Source**: own idea (re-apply of `#39`).
- **Effect**: faster than `bal6` (8T save `-4.7%`, 8T wall `-1.5%`, 1T save `-9.3%`), but
  clearly beaten by `Fast` default `655622e` (8T save `124.4` vs `148.7 ms`, 8T wall `487.8`
  vs `517.9 ms`).
- **Verdict**: undone (`bc8577e`) so `BLOOD_LANCZOS_COMPRESS=balanced` keeps `635a14b`.

### 64. Re-apply `Fast` mode as default (`655622e`) - kept

- **What it does**: re-applied `93653c5` (`src/main.blood`: default `CompressMode.Fast`;
  `BLOOD_LANCZOS_COMPRESS=balanced` selects `Balanced`).
- **Source**: existing `Fast` preset in `src/pngenc.blood`.
- **Effect** (5-way run above): vs `8c58d80`, 1T save `-38.6%` / wall `-23.6%`, 8T save
  **`-34.7%`** / wall **`-17.8%`**; vs `bal6`, 1T save `-19.3%` / wall `-11.2%`, 8T save
  `-20.3%` / wall `-7.3%`.
- **File size**: total `+2.472%` (`253,635,069 -> 259,905,021`), worst >100 KiB `+17.01%`
  (`grey_chord_labels x5`), 0 pixel diffs, 1T==8T byte-identical.
- **Verdict**: kept (decisive winner of the 5-way comparison, exceeds the 23–29% 8T save target).

### 65. Re-apply fixed `Up` filter on non-scored RGB rows on top of `Fast` (`787f0e4`) - kept

- **What it does**: re-applied `0019d4c` (fixed `Up` filter on the 7 of 8 non-scored RGB
  rows) on top of `Fast` default (`bc8577e`).
- **Source**: [fpng](https://github.com/richgel999/fpng) and [image-rs/png `Compression::Fastest`](https://github.com/image-rs/image-png).
- **Effect** (9-round confirmation vs `bc8577e`, `results/opt3/exp28_fast_fixed_up_confirm9.csv`):
  - 1T: read `-2.02%`, enc `481.30 -> 435.06` (`-9.61%`), wr `+11.43%`, **save `509.28 -> 466.24` (`-8.45%`)**, **wall `1147.98 -> 1083.44` (`-5.62%`)**.
  - 8T: read `+4.61%`, enc `110.85 -> 102.82` (`-7.25%`), wr `-2.58%`, **save `141.44 -> 132.62` (`-6.24%`)**, wall `-0.68%` (`diagram x5` 8T save `-10%` / wall `-7%`).
- **File size**: total `253,635,069 -> 269,647,621` (**`+6.313%`** `<= +10%`), worst any
  `syn_greya16 x5` (`+123.35%`), **worst >100 KiB `real/ui_tab_picker.png x2` (`+15.98%`)**
  — actually *lower* than `Fast` alone (`+17.01%`), because `Up` paired better with `Fast` on
  `grey_chord_labels`! 13-case bytes `+4.14%`.
- **Verdict**: kept.

### 66. Fixed `Up` filter on all RGB rows after row 0 (`6f31d11`) - kept

- **What it does**: removes the remaining 1-in-8 `filter_row_hint` scoring pass on opaque
  RGB rows (`oy > 0`), applying fixed `Up` (filter 2) to every non-identical RGB row after
  `try_same_row_tag` (row 0 still uses `filter_row_hint`).
- **Source**: [fpng `fpng.cpp`](https://github.com/richgel999/fpng/blob/master/src/fpng.cpp) and [image-rs/png `Compression::Fastest`](https://github.com/image-rs/image-png).
- **Effect** (9 rounds vs `787f0e4`, `results/opt3/exp29_fast_all_up.csv`):
  - 1T: read `+1.24%`, enc `436.59 -> 426.35` (`-2.35%`), save `467.95 -> 458.14` (`-2.10%`), wall `-0.92%`.
  - 8T: read `-3.86%`, enc `100.28 -> 98.15` (`-2.12%`), save `131.86 -> 129.28` (`-1.95%`), wall `-1.06%`.
- **File size**: total `253,635,069 -> 271,031,215` (**`+6.859%`** `<= +10%`), worst any
  `syn_greya16 x5` (`+123.35%`), worst >100 KiB `real/ui_tab_picker.png x2` (**`+17.03%`**
  `<= ~17%`), 13-case bytes `+0.18%` over parent.
- **Verdict**: kept (consistent gain on both 1T and 8T beyond idle A/A noise, simpler code).

### 67. `ffpng`-style zero-residual copy-above fast path in `wave8_rgb_up_paeth` (`51a32ea`) - kept

- **What it does**: in `wave8_rgb_up_paeth`, checks whether all 96 residual bytes of the
  8-row x 4-pixel tile are `0` AND `cur == diag` (`left == upper_left`). When true, both
  `Up` and `Paeth` evaluate identically to `up` for all 4 diagonal steps (`da = dc = |b-a|`,
  `db = 0`), skipping the input `transpose_4x4` and all four `paeth32` + `select` calls
  (hits **94.4%** of tiles on `oversize_c4_components` and **92.7%** on `diagram_sequence_dark`).
  Also routes pure-Paeth 8-row groups (`up_mask == 0`) through `wave8_rgb_up_paeth`.
- **Source**: [ffpng `ffpng.h`](https://github.com/vtlmks/ffpng/blob/master/ffpng.h) (zero-residual copy-above) + own diagonal wavefront adaptation.
- **Effect** (9 rounds vs `6f31d11`, `results/opt3/exp30_wave8_zero_res.csv`):
  - 1T: **read `133.28 -> 118.19` (`-11.32%`)**, save `+1.07%`, wall `-1.28%`.
  - 8T: **read `110.82 -> 104.23` (`-5.94%`)**, save `-1.28%`, wall `+1.16%`.
  - Every non-tiny case improved on 1T decode: `oversize -5` `-16%` 1T / `-12%` 8T, `oversize -2` `-8%` 1T / `-3%` 8T, `diagram` `-6%` to `-16%` 1T, `ui -2` `-21%` 1T.
- **File size**: unchanged (457/457 byte-identical to parent, 0 pixel diffs, 0 extra RSS).
- **Verdict**: kept (major decode speedup on both 1T and 8T with zero downside).

### 68. 2-byte end-of-match rejects + single `w4` load in `Fast` matcher (`5e78ec0`, reverted by `5e11fe7`) - undone, slower

- **What it does**: loads `w4` once per position in `deflate_chunk_into` and adds 2-byte
  end-of-match compares before `load_u32_le(cand) == w4` on `p1` and the 1-step lazy probe.
- **Source**: own idea.
- **Effect** (9 rounds vs `51a32ea`, `results/opt3/exp31_fast_end_reject.csv`):
  - 1T: enc `415.15 -> 439.58` (`+5.88%`), save `+5.61%`, wall `+2.70%`.
  - 8T: enc `89.98 -> 91.78` (`+2.00%`), save `+1.76%`, wall `+0.11%`.
- **File size**: unchanged (byte-identical).
- **Verdict**: undone (`load_u32_le(cand) == w4` already rejected hash collisions cheaper than an extra memory load at `cand + best_len`).

### final round 4 result after amendment (`5e11fe7` vs `8c58d80`, 9 alternating rounds with A/A pair)

Kept speed commits on `opt-io` (8 total, 7 active on default path + `635a14b` on optional `BLOOD_LANCZOS_COMPRESS=balanced`): `635a14b`, `d5bff7e`, `7692f24`, `82bcd47`, `655622e`, `787f0e4`, `6f31d11`, `51a32ea`. Raw data: `results/opt3/final_amended_vs_8c58d80.csv`.

| Stage (11 non-tiny cases sum, ms) | 1T `8c58d80` (`baseA` / `baseB` A/A) | 1T final | 1T change | 8T `8c58d80` (`baseA` / `baseB` A/A) | 8T final | 8T change |
|---|---|---|---|---|---|---|
| Read (`decode_ms`) | 142.38 / 142.60 (+0.2%) | **121.71** | **-14.52%** | 143.60 / 149.90 (+4.4%) | **111.02** | **-22.69%** |
| Scale (`resample_ms`, untouched) | 329.06 / 340.54 (+3.5%) | 319.59 | -2.88% | 71.98 / 70.58 (-2.0%) | 67.83 | -5.77% |
| Encode (`encode_ms`) | 818.03 / 845.47 (+3.4%) | **445.49** | **-45.54%** | 170.78 / 169.97 (-0.5%) | **102.16** | **-40.18%** |
| Write (`write_ms`) | 29.63 / 28.48 (-3.9%) | 29.61 | -0.07% | 26.82 / 26.50 (-1.2%) | 31.68 | +18.08% |
| Save (`encode_ms + write_ms`) | 847.65 / 873.96 (+3.1%) | **475.10** | **-43.95%** | 197.61 / 196.47 (-0.6%) | **133.83** | **-32.27%** |
| **Whole command (`wall_ms`)** | **1530.79 / 1583.08 (+3.4%)** | **1125.94** | **-26.45%** | **640.79 / 653.21 (+1.9%)** | **529.70** | **-17.34%** |

**Final correctness & amended file-size check (`5e11fe7`):**
- `blood check`, `blood lint`, `blood test`: **70 / 70** pass; 0 lint findings in `src/`.
- 472 size cases: **457 ok, 15 refused as expected, 0 failed**.
- Decoded pixels vs `8c58d80` (all 457 outputs, `ulimit -v 4000000`): **0 / 457 pixel diffs** (`src/resample.blood` untouched; 270 / 457 byte-identical).
- 1T vs 8T across all 457 outputs: **457 / 457 byte-identical**.
- Pillow comparison (`ulimit -v 4000000`): **427 pass, 30 fail** — exact same 30 known misses as `8c58d80` (worst max 3, worst mean 0.7750).
- Bad inputs (`scripts/invalid_inputs.sh`): **38 cases, 0 failed**.
- Amended file-size rule (457 outputs vs `8c58d80`): **PASS** — total `253,635,069 -> 271,031,215` (**`+6.859%`** `<= +10%`), worst any `synthetic/syn_greya16.png x5` (`6,342 -> 14,165`, `+123.35%`), worst >100 KiB `real/ui_tab_picker.png x2` (`486,547 -> 569,409`, **`+17.03%`** `<= ~17%`). Secondary 13-case benchmark set: `14,628,438 -> 16,568,449` (`+13.26%`).
- `unsafe`: **0** in `src/`; checksums, bounds checks, and atomic write intact. Peak RSS within `0.2–0.7 MiB` on benchmark images (`-36 MiB` on `syn_many_idat_8k`).

### independent verification of round 4 (`opt-io` `1d798ed`, supervisor, clean clone, 24 Dec 2026)

**Round 4 experiment tally:** **32 experiments** (`#37`–`#68`), of which **8 speed commits** are kept in the final state (`635a14b`, `d5bff7e`, `7692f24`, `82bcd47`, `655622e`, `787f0e4`, `6f31d11`, `51a32ea`) and **24 were undone** (counting the re-applied shallower search `#63` and `#68`). `#38` `Fast` default and `#42` fixed `Up` were undone earlier under the supervisor's original per-file 10% limit and later re-applied and kept (`#64` / `#65`) after William decided to keep the faster saving and the supervisor dropped that per-file limit. Note that `#66` (`6f31d11`, fixed `Up` on all RGB rows after row 0) and `#67` (`51a32ea`, `ffpng`-style zero-residual fast path in `wave8_rgb_up_paeth`) were extra experiments run after the decision, beyond the queued recheck.

**File-size basis:** all size percentages compare the **same input image at the same scale**, saved by `8c58d80` and by the final version (`1d798ed`, default mode).

**Independent alternating benchmark** (clean clone, default release build, `1d798ed` vs `8c58d80`, 9 rounds with A/A pair, started on an idle machine at load `0.92`; raw CSV in `results/opt3/indep_final_vs_8c58d80.csv`; sums of per-case medians over the 11 non-tiny benchmark cases):

| Stage | 1T `8c58d80` (A / A) | 1T final (`1d798ed`) | 1T change | 8T `8c58d80` (A / A) | 8T final (`1d798ed`) | 8T change |
|---|---:|---:|---:|---:|---:|---:|
| Read (`decode_ms`) | 137.80 / 142.12 (+3.1%) | **113.86** | **-17.4%** | 134.86 / 129.92 (-3.7%) | **98.45** | **-27.0%** |
| Scale (`resample_ms`) | 318.01 / 320.49 (+0.8%) | 311.29 | -2.1% | 63.09 / 70.16 (+11.2%) | 61.70 | -2.2% |
| Save (`encode + write`) | 834.93 / 851.71 (+2.0%) | **476.75** | **-42.9%** | 187.84 / 190.65 (+1.5%) | **127.63** | **-32.1%** |
| **Whole command (`wall`)** | **1480.56 / 1515.54 (+2.4%)** | **1092.82** | **-26.2%** | **600.81 / 608.53 (+1.3%)** | **499.01** | **-16.9%** |
| Whole command incl. 2 tiny icon cases | 1510.29 / 1544.91 | 1124.00 | -25.6% | 629.28 / 636.40 | 527.67 | -16.2% |

- **Pillow whole command** (same 11 cases, fresh process each run): `9,927 ms` (1T run) / `9,598 ms` (8T run), vs final `1,093 ms` (1T) / `499 ms` (8T).
- **Peak RSS (max over cases):** 1T `56.3 -> 56.4 MiB`; 8T `69.5 -> 69.7 MiB`; Pillow `458.7 MiB`.
- **Noise:** the A/A pair differs by up to about 3–4% on read/save/wall (8T scale A/A `+11%`); an earlier attempt at 14:48 was disturbed by another job on the machine and was discarded.

**Independent correctness & size checks (clean clone of `1d798ed`):**

| Check | Result |
|---|---|
| `blood check`, `blood lint`, `blood test` | `check` ok; `lint` exit 0 with 0 findings in `src/`; **70 / 70** tests pass |
| 472 size cases (final and `8c58d80`) | **457 ok, 15 refused as expected, 0 failed** |
| Decoded pixels vs `8c58d80` | **0 / 457** decoded-pixel differences at default threads, 1T, and 8T; 187 / 457 files byte-different (recompressed) |
| 1T vs 8T (final binary) | **457 / 457 byte-identical** |
| Pillow (`ulimit -v 4000000`) | **427 pass, 30 fail** — the same 30 cases as `8c58d80` |
| Invalid inputs | **38 cases, 0 failed** |
| New malformed/varied decode cases (`malformed.py`, 131 PNGs: 78 valid, 53 malformed across bad filter bytes at rows `0..699` incl. parallel-chunk boundaries, truncated deflate/stored streams, bad Adler-32, bad NLEN, trailing garbage, extra/short data, non-consecutive IDAT, corrupt IDAT CRC, bad zlib header, FDICT, mixed stored+deflate, empty/tiny IDATs, widths `1..333`, all filter patterns; x2 and -2, `8c58d80` and final, 1T and 8T) | **0 failures** (valid files decode to identical pixels; malformed files rejected with no output left behind, same exit status as `8c58d80`) |
| `BLOOD_LANCZOS_COMPRESS` mode check | Final: unset, `"fast"`, `"FAST"`, `"xyz"` -> byte-identical `Fast` output (`ui_tab_picker x2`, `569,409` B); `"balanced"` -> `546,054` B. `8c58d80`: unset/`"balanced"`/`"xyz"` -> `Balanced`, `"fast"` -> `Fast`. Both modes remain selectable |
| Sizes (457 outputs, default mode, same input and scale, vs `8c58d80`) | Total `253,635,069 -> 271,031,215` B (**`+6.859%`**, limit `+10%`); worst any size `syn_greya16 x5` `6,342 -> 14,165` B (`+123.35%`); worst >100 KiB `ui_tab_picker x2` `486,547 -> 569,409` B (**`+17.03%`**); 27 files >100 KiB grew >10%, 1 grew >17%; 18 files shrank |
