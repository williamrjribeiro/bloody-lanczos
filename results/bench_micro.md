# micro-benchmarks (`blood bench`)

Micro-benchmarks of decode, resample and encode on their own.

Source: `src/bench.blood`. Inputs are synthetic and built in memory (deterministic): a 1920x1080
opaque photo-like image (sinusoid gradients, hard-edged blocks, xorshift noise) and a 512x512 image
with an opaque centre, a soft alpha ring and transparent corners. Each bench times one operation
per `b.step()`; building the input happens before the loop. `decode_*` decodes bytes made by
`image.png_encode`; `encode_*_result` encodes a resize result.

Command: `blood bench` (release, -O3), one process per benchmark, single thread. Machine and
versions: see `BENCH_METHOD.md`. MB/s = input bytes per iteration / time (RGBA8 input for
resample and encode, PNG bytes for decode).

Each bench returns a sampled FNV digest of its last result (independent of the iteration count).
`blood bench --compare before` checks these, and it reported no checksum mismatch between the old
and new resampler: the outputs are the same.

## Before (resampler at commit d0ef446, `blood bench --save before`)

```
name                                                median ns/iter  p95 ns/iter    MB/s   peak RSS
--------------------------------------------------------------------------------------------------
blood_lanczos.bench.bench_decode_1080p                     8973824      9069674   454.7   14.2 MiB
blood_lanczos.bench.bench_decode_512_alpha                 1567139      1631299   408.6    4.9 MiB
blood_lanczos.bench.bench_encode_1080p                     7285170      7624444  1138.5   22.2 MiB
blood_lanczos.bench.bench_encode_1080p_div2_result        11619859     12136965   178.5   28.2 MiB
blood_lanczos.bench.bench_encode_512_x2_result            27331368     27537997   153.5   15.9 MiB
blood_lanczos.bench.bench_resample_1080p_div2             19672285     20144496   421.6   30.1 MiB
blood_lanczos.bench.bench_resample_1080p_div4             15770493     16375564   525.9   19.2 MiB
blood_lanczos.bench.bench_resample_1080p_x2              120794175    126340069   68.67  136.9 MiB
blood_lanczos.bench.bench_resample_512_div2                2455231      2623826   427.1    5.9 MiB
blood_lanczos.bench.bench_resample_512_div4                2011529      2113818   521.3    4.3 MiB
blood_lanczos.bench.bench_resample_512_x2                 11192333     11605186   93.69   19.5 MiB
blood_lanczos.bench.bench_resample_512_x4                 38928953     41293156   26.94   51.6 MiB
bench: 12 benchmarks (-O3)
saved baseline: .blood/bench/before.jsonl
```

## After (this branch, `blood bench --compare before`, no checksum mismatch)

```
name                                                median ns/iter  p95 ns/iter    MB/s  peak RSS
-------------------------------------------------------------------------------------------------
blood_lanczos.bench.bench_decode_1080p                     8836388      8915560   461.8  14.3 MiB
blood_lanczos.bench.bench_decode_512_alpha                 1575439      1658276   406.5   5.1 MiB
blood_lanczos.bench.bench_encode_1080p                     7338449      7706298  1130.3  22.3 MiB
blood_lanczos.bench.bench_encode_1080p_div2_result        11148126     11179118   186.0  12.7 MiB
blood_lanczos.bench.bench_encode_512_x2_result            28666686     34471932   146.3  15.9 MiB
blood_lanczos.bench.bench_resample_1080p_div2             14122681     14469936   587.3  14.5 MiB
blood_lanczos.bench.bench_resample_1080p_div4             12334331     12763575   672.5  11.7 MiB
blood_lanczos.bench.bench_resample_1080p_x2               61363233     64449158   135.2  74.3 MiB
blood_lanczos.bench.bench_resample_512_div2                2071498      2405314   506.2   4.1 MiB
blood_lanczos.bench.bench_resample_512_div4                1917134      2368165   546.9   3.5 MiB
blood_lanczos.bench.bench_resample_512_x2                  7269072      7545361   144.3  11.7 MiB
blood_lanczos.bench.bench_resample_512_x4                 21423372     25032050   48.95  35.9 MiB
bench: 12 benchmarks (-O3)
```

Resample speed-up (median): 1080p x2 1.97x, 1080p /2 1.39x, 1080p /4 1.28x, 512 x2 1.54x,
512 x4 1.82x, 512 /2 1.19x, 512 /4 1.05x. Peak RSS of the resample benches roughly halves (no f32
intermediate image). Decode and encode are `pkg/image` and unchanged (differences are noise).

## Sub-stage probes (temporary, not kept in the tree)

To find the bottleneck, a temporary file in `namespace blood_lanczos.resample` timed the private
stages of a 1920x1080 -> 3840x2160 resize (8.3 MP out) separately. Medians, ns/iter, quiet machine:

| stage | before | after |
| --- | --- | --- |
| weight tables (both axes) | 0.67 ms | 0.70 ms (unchanged) |
| premultiply all 1080 rows | 1.40 ms | 1.38 ms (unchanged) |
| horizontal pass (premultiply + filter, 1080 rows) | 22.2 ms | 13.2 ms |
| vertical pass (2160 output rows, 7 taps) | 26.7 ms | 8.9 ms |
| unpremultiply + u8 store (8.3 MP) | 35.8 ms | 11.9 ms |

The sum of the stages before (~87 ms) against the whole-call time (~120 ms) also shows about
30 ms spent faulting in and zeroing the 133 MB f32 intermediate buffer, which the ring buffer removes.
