# bottleneck and fix: before / after

What was slow, what was done about it, and what the stopwatch said afterwards.

## What was slow

Stage timings (`BLOOD_LANCZOS_TIMING=1`) showed resampling was the largest stage for every
factor (e.g. 2.2 MP x4: decode 9 ms, resample 460 ms, encode 300 ms). `perf` is not installed,
so `blood profile --sample/--lines` cannot sample. The bottleneck was found from sub-stage
micro-benchmarks (`bench_micro.md`) and the disassembly from `blood profile --fn ... --asm`:

1. **Unpremultiply (the largest piece, ~4.3 ns/pixel).** `std.simd.f32x4.to_i32` is a saturating
   conversion that LLVM lowers to four scalar `cvttss2si` calls, each with NaN/overflow fix-ups. Each
   pixel also had a data-dependent branch on alpha and four bounds-checked byte stores.
2. **Vertical pass.** For each output row it zeroed a row of floats, then read and wrote that whole
   row once per tap (7-31 passes over memory per output row).
3. **The f32 intermediate image.** All needed source rows were filtered horizontally into one
   f32 buffer (`rows * out_w * 16` bytes: 133 MB for 1080p x2, 144 MB for 2.2 MP x4, 139 MB for
   the 17 MP /2). That cost page faults, zeroing and memory bandwidth, and it set the peak RSS.
4. **Horizontal pass.** One fma dependency chain per output pixel (4-cycle latency per tap).

The I/O glue (`pngio`) was not a bottleneck. Reading is one bounded read, the chunk scan is
linear, and decode/encode are single `pkg/image` calls. The one extra copy is in
`insert_after_ihdr` when colour chunks are carried over: a memcpy of the encoded PNG, well under
1% of encode time. Left as is.

## The fix (src/resample.blood)

- `unpremultiply_row`: four pixels per step in two `f32x8`, with no branches. Alpha below 0.5
  becomes a colour scale of 0. `trunc(x + 0.5)` is done exactly in float lanes: add `1.5 * 2^23`,
  then subtract 1 where that rounded up. The low byte of each lane is the result, and one `u8x16`
  swizzle and one 16-byte store write four pixels. The last `n % 4` pixels use the old one-pixel
  code (`unpremultiply_one`).
- Vertical pass (`vertical_row`): 32 floats of accumulators stay in registers for a whole pass over
  the taps (one load per tap and vector, one store per vector).
- Ring buffer: horizontally filtered rows go into a ring of `stride` rows (the longest vertical
  window). Each row is filtered once, just before the first output row that reads it. Windows only
  move forward and are never longer than the stride, so the ring always holds the current window.
- Horizontal pass: neighbouring output pixels with the same tap count run as two independent fma
  chains.

**Output is byte-identical.** Every output value goes through the same IEEE operations in the
same order as before (same fma sequence per lane, same clamp, same `255 / a`, same rounding). Evidence:
- `python3 scripts/same_output.py bin/blood_lanczos_before bin/blood_lanczos testdata/synthetic
  testdata/real testdata/real/big` (before = build of d0ef446): every image, all 8 factors, sha256 of
  the outputs (refusals compared by exit code). 424 cases, 0 differ. The same check on random-alpha
  noise images with odd sizes (333x217, 1001x3, 3x999, 257x131, 64x64, 5x5; made with numpy,
  not kept): 48 cases, 0 differ.
- New test `the four-pixel unpremultiply path matches the one-pixel path exactly` (edge-case and
  pseudo-random floats, 4099 pixels). It was mutation-checked: breaking the floor correction makes it fail.
- `blood bench --compare before`: no checksum mismatch on any resample bench.
- `python3 scripts/run_factors.py bin/blood_lanczos testdata/synthetic testdata/real testdata/real/big`
  (424 cases: 412 ok, 12 refused as expected, 0 FAILED) and then `python3 scripts/compare_pillow.py`:
  `results/correctness.csv` is byte-for-byte the same as master's (412 comparisons, 23 FAILED, worst
  max abs diff 3, the same as before).
- `blood test`: 48 passed.

## Interleaved end-to-end runs (stage timings from the CLI)

Before, after the unpremultiply change only (step 1), and the final build, run in rotation
(1 warm-up + 7 runs each, medians). Quiet machine (load ~1). Single thread.

| image | factor | build | resample ms (median of 7) | total ms (decode+resample+encode+write) |
| --- | --- | --- | --- | --- |
| ui_tab_picker.png | 4 | before | 57.1 | 133.5 |
| ui_tab_picker.png | 4 | step1_unpremul | 42.0 | 119.3 |
| ui_tab_picker.png | 4 | after | 29.3 | 111.7 |
| diagram_sequence_dark.png | 2 | before | 135.3 | 229.6 |
| diagram_sequence_dark.png | 2 | step1_unpremul | 111.3 | 208.2 |
| diagram_sequence_dark.png | 2 | after | 64.9 | 158.3 |
| diagram_sequence_dark.png | 4 | before | 458.3 | 780.2 |
| diagram_sequence_dark.png | 4 | step1_unpremul | 338.4 | 655.3 |
| diagram_sequence_dark.png | 4 | after | 213.1 | 530.3 |
| diagram_sequence_dark.png | -2 | before | 31.5 | 48.4 |
| diagram_sequence_dark.png | -2 | step1_unpremul | 28.8 | 45.0 |
| diagram_sequence_dark.png | -2 | after | 16.9 | 33.4 |
| big/oversize_c4_components.png | -2 | before | 252.1 | 354.0 |
| big/oversize_c4_components.png | -2 | step1_unpremul | 234.9 | 337.2 |
| big/oversize_c4_components.png | -2 | after | 140.0 | 241.1 |
| big/oversize_c4_components.png | -4 | before | 178.6 | 253.1 |
| big/oversize_c4_components.png | -4 | step1_unpremul | 165.6 | 236.9 |
| big/oversize_c4_components.png | -4 | after | 119.2 | 193.1 |

## Harness runs before and after (`scripts/bench_blood.sh`, 5 runs + warm-up, medians)

`bench_blood_before.{csv,md}` (binary at d0ef446) and `bench_blood.{csv,md}` (this branch) were run
back to back on the same quiet machine. Peak RSS is ru_maxrss, or `blood profile`'s figure where
ru_maxrss sits at the launcher floor (tiny icon).

| image | factor | output | resample ms before | after | speed-up | wall ms before | after | peak RSS MB before | after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| icon_favicon16.png | 2 | 32x32 | 0.0 | 0.0 | 1.13x | 2.2 | 2.0 | 2.6 | 2.8 |
| icon_favicon16.png | 4 | 64x64 | 0.1 | 0.1 | 1.28x | 2.2 | 2.3 | 2.8 | 2.9 |
| icon_favicon16.png | 5 | 80x80 | 0.1 | 0.1 | 1.08x | 2.3 | 2.8 | 3.0 | 2.8 |
| icon_favicon16.png | -2 | 8x8 | 0.0 | 0.0 | 0.91x | 2.2 | 2.0 | 2.3 | 2.4 |
| icon_favicon16.png | -4 | 4x4 | 0.0 | 0.0 | 0.77x | 2.0 | 1.8 | 2.4 | 2.3 |
| icon_favicon16.png | -5 | 3x3 | 0.0 | 0.0 | 0.95x | 1.7 | 1.9 | 2.3 | 2.4 |
| ui_tab_picker.png | 2 | 1688x780 | 18.5 | 10.7 | 1.72x | 40.3 | 35.5 | 18.9 | 13.1 |
| ui_tab_picker.png | 4 | 3376x1560 | 64.6 | 31.1 | 2.08x | 150.2 | 124.8 | 44.1 | 40.5 |
| ui_tab_picker.png | 5 | 4220x1950 | 95.8 | 49.2 | 1.95x | 226.6 | 196.2 | 60.7 | 60.7 |
| ui_tab_picker.png | -2 | 422x195 | 4.8 | 2.6 | 1.82x | 10.7 | 8.0 | 6.8 | 4.1 |
| ui_tab_picker.png | -4 | 211x98 | 2.7 | 2.2 | 1.23x | 6.6 | 5.9 | 5.1 | 3.8 |
| ui_tab_picker.png | -5 | 169x78 | 3.0 | 2.1 | 1.46x | 7.3 | 5.9 | 5.0 | 3.9 |
| diagram_sequence_dark.png | 2 | 3136x2868 | 138.3 | 68.6 | 2.02x | 239.4 | 176.3 | 114.2 | 62.9 |
| diagram_sequence_dark.png | 4 | 6272x5736 | 471.8 | 213.9 | 2.21x | 802.4 | 545.8 | 285.9 | 245.3 |
| diagram_sequence_dark.png | 5 | 7840x7170 | 656.5 | 327.3 | 2.01x | 1148.1 | 827.6 | 397.6 | 374.7 |
| diagram_sequence_dark.png | -2 | 784x717 | 26.4 | 16.2 | 1.63x | 42.6 | 31.2 | 30.7 | 13.5 |
| diagram_sequence_dark.png | -4 | 392x359 | 19.6 | 15.0 | 1.31x | 30.8 | 26.3 | 20.4 | 11.8 |
| diagram_sequence_dark.png | -5 | 314x287 | 19.9 | 13.0 | 1.54x | 32.7 | 22.6 | 18.2 | 11.6 |
| oversize_c4_components.png | -2 | 1485x2928 | 235.9 | 131.5 | 1.79x | 324.3 | 236.2 | 218.2 | 85.9 |
| oversize_c4_components.png | -4 | 743x1464 | 169.0 | 106.5 | 1.59x | 242.9 | 183.9 | 139.4 | 73.3 |
| oversize_c4_components.png | -5 | 594x1171 | 153.8 | 114.0 | 1.35x | 223.7 | 187.9 | 124.7 | 71.8 |

Resample time is 1.6-2.2x faster for real images (the 16x16 icon's resample is ~0.01-0.1 ms:
noise). Peak RSS falls the most on downscales (17 MP /2: 218 -> 86 MB), where the f32
intermediate was the largest buffer. On big upscales, peak RSS is now set by the u8 output and
the encoder's buffers (pkg/image), not by the resampler.
