# blood_lanczos: a Lanczos3-only PNG resizer in Blood

```
blood_lanczos /absolute/path/photo.png FACTOR      # FACTOR is one of 2 3 4 5 -2 -3 -4 -5
```

`2` doubles width and height, `-2` halves them, and so on. The result is written next to the source as
`photo_x2.png` (or `photo_div2.png`, `photo_x5.png`, ...), and its path is printed on stdout. The source is only ever
read. Running again replaces the tool's earlier output (written to a temporary sibling file, then renamed).

## Build, test and run

Blood 0.0.21 is needed. In the shell this was built in, `blood` was **not** on PATH, so `/home/box/.local/bin/blood` was used:

```sh
export PATH=/home/box/.local/bin:$PATH
blood check && blood lint && blood test      # 59 Blood tests
blood build -o bin/blood_lanczos             # release (optimised) build
bin/blood_lanczos "$PWD/examples/logo_eof_softalpha.png" 2
blood bench                                  # micro-benchmarks in src/bench.blood
```

Built by a lead agent running Claude **Opus 5.5** (`claude-opus-5-5`) in T3 Code, which directed Claude Code sub-agents (see
"How it was built"). Sources are in `src/` (`src: "src"` in `package.blood`), because `CLAUDE.md` is a symlink and `blood`
refuses to load a package folder that contains one.

| file | contents |
|---|---|
| `src/resample.blood` | the Lanczos3 core: `blood_lanczos.resample.resize_rgba(src, w, h, out_w, out_h)`, pure, no services |
| `src/cli.blood` | argument parsing and validation, size rule, output naming, exit codes |
| `src/pngio.blood` | chunk scan (CRC, IHDR, APNG, tRNS, colour chunks), size limits, decode/encode via `pkg/image`, atomic write |
| `src/main.blood` | `run(args) -> u8 needs { Fs, Stdio, Env }`, `main()`, optional stage timing |
| `src/*_tests.blood` | tests; the end-to-end ones run on `std.sys.MemFs` + `Stdio.Capture` fakes |
| `src/bench.blood` | `blood bench` functions (decode / resample / encode separately, synthetic in-memory images) |
| `scripts/` | Python harness: Pillow comparison, invalid inputs, benchmarks, exact model, test image generator |
| `results/` | the committed reports quoted below |

## Reference implementation and licence

The reference is **Pillow 13.0.0** (tag `13.0.0`, commit `293218ad059d994baf1777d882911bed6a49704a`), file
`src/libImaging/Resample.c` (the `lanczos_filter`, `precompute_coeffs`, `ImagingResampleHorizontal/Vertical`
functions), plus `Image.resize` in `src/PIL/Image.py` (RGBA is resized as premultiplied `RGBa`) and `Convert.c`
(premultiply/unpremultiply). A copy of `Resample.c` is in `docs/reference/` for study; it is not compiled or linked.

Pillow is licensed under the MIT-CMU licence. As its terms require, the copyright and permission notice is included in
full in [`docs/reference/LICENSE-Pillow`](docs/reference/LICENSE-Pillow):

> Copyright © 1997-2011 by Secret Labs AB, Copyright © 1995-2011 by Fredrik Lundh and contributors,
> Copyright © 2010 by Jeffrey 'Alex' Clark and contributors. (Full permission notice in the file.)

`src/resample.blood` is a **new implementation** in Blood. It uses the same maths, but its structure and number
handling are different, so it is not a port (see below). It does not bind to C and does not call `pkg/image`'s
`resize`/`resample`. PNG **decoding and encoding** use Blood's own `pkg/image` (v0.0.21, `image.png_decode(...,
.Libpng)` and `image.png_encode`).

## Design

**Lanczos3, as in the reference.** The kernel is `L(x) = sinc(x)·sinc(x/3)` on [-3, 3). For each axis,
`scale = in/out` and `filterscale = max(scale, 1)`, so the support of 3·filterscale is **widened when downscaling** and the
kernel filters (anti-aliases) properly. Each output index `i` gets `center = (i + 0.5)·scale`. The tap window runs from
`max(0, trunc(center − support + 0.5))` to `min(in, trunc(center + support + 0.5))`, with weights
`L((x − center + 0.5)/filterscale)` normalised to sum 1. The horizontal pass runs first, then the vertical pass. An axis
whose size does not change is copied, not filtered.

**Where it differs from Pillow, on purpose.**
- **Precision:** weights are computed in f64 and stored as f32. Samples are premultiplied f32 throughout, and the
  result is rounded **once** at the end. Pillow uses 22-bit fixed-point weights and rounds to 8 bits three times: the
  premultiplied source, the intermediate, and the final unpremultiply, which uses truncating integer division.
- **Clamping:** the intermediate is clamped to [0, 255] like Pillow's `clip8`, but not rounded.
- **Final step:** alpha is clamped, and alpha < 0.5 becomes (0,0,0,0). Otherwise colour is `clamp(round(c·255/α))`,
  using the unrounded α, with rounding half up.

**Alpha.** Colour is premultiplied before filtering, so transparent pixels contribute nothing. There are no dark or
coloured fringes even when the hidden colour under α = 0 is black or bright green. `examples/syn_rgba_soft_hidden_green*`
shows this, and the test "premultiplication proof" checks it.

**Speed.** Each pixel is a `simd<f32, 4>`.
- Horizontal pass: works on two output pixels at once, with fused multiply-add (FMA).
- Source: premultiplied one row at a time into a reused buffer.
- Intermediate: only a small ring of rows is kept, so memory stays low.
- Vertical pass: accumulates in registers.
- Unpremultiply: has no branches.

The resampler runs on one thread, as Pillow's resize does.

**Output size.** Factor `k > 0` gives `n·k`. Factor `−k` gives `max(1, ⌊(2n + k) / 2k⌋)`, i.e. `n/k` rounded to the
nearest integer with halves rounded up, and never below 1 pixel. Examples: 433 → /2 → 217, 16 → /5 → 3, 1 → /5 → 1.

**Errors.** Each error gives one line on stderr starting `blood_lanczos: error: `, a non-zero exit code, and no output or
temporary file.
- **Exit 2 (usage errors):** wrong argument count, relative path, name not ending in `.png` (any case), or a factor that
  is not exactly one of the eight strings (`1 0 6 -1 +2 02 2.0 x ""` are all refused). A usage line follows the error.
- **Exit 1 (everything else):**
  - the file is missing, a directory, not a regular file (FIFO), or unreadable;
  - the file is not a PNG (bad signature), or is corrupt (truncated, CRC mismatch, bad IHDR, undecodable data, invalid tRNS);
  - the PNG is animated (`acTL`);
  - the input is over 32,000,000 pixels, or the output is over the encoder limit;
  - the write fails.
- **Output limit:** `image.png_encode` refuses more than 67,108,864 pixels or more than 268,435,456 bytes of RGBA rows,
  so the tool checks that rule from the IHDR **before** decoding, without integer overflow.
- **Writing:** the output is written with `std.sys.Fs.write_atomic`: a sibling temporary file with exclusive create, then
  a rename. A failure removes the temporary file.
- **Stdout failure:** if printing the output path fails after a successful write, the tool says so
  (`wrote OUT but could not print its path`) and exits 1.

### PNG types and metadata

| input | handling |
|---|---|
| greyscale 1/2/4/8/16-bit, grey+alpha 8/16, RGB 8/16, RGBA 8/16, palette 1/2/4/8 | supported (decoded to RGBA8) |
| tRNS (palette alpha, grey/RGB colour key, also at 16 bits) | supported, the key is matched at full bit depth |
| Adam7 interlaced | supported |
| 16-bit samples | supported, **reduced to 8 bits** (high byte, as libpng's strip-16) before resampling; output is 8-bit |
| output colour type | RGB8 if every output pixel is opaque, else RGBA8 (that is what `image.png_encode` writes); greyscale and palette inputs therefore come out as RGB(A), with correct pixels but sometimes a larger file |
| `gAMA`, `cHRM`, `sRGB`, `iCCP`, `cICP` | copied unchanged after IHDR; resampling is done on the stored (gamma-encoded) values, like Pillow |
| `iCCP` on a grey source | dropped (a GRAY profile is invalid in an RGB PNG) |
| other ancillary chunks (`tEXt`, `zTXt`, `iTXt`, `pHYs`, `eXIf`, `tIME`, `bKGD`, `sBIT`, `hIST`, `sPLT`, ...) | dropped |
| data after `IEND` | ignored |
| animated PNG (`acTL`) | **refused** (`unsupported PNG: animated PNG`); we would otherwise drop frames silently |
| > 4096 chunks (libpng's 8 KiB IDATs) | supported (tested on a 4610-chunk file) |

## Test images

- **Real images:** `testdata/real/` holds 14 **copies** of images from local coding projects (icons, logos with soft
  alpha, UI screenshots, greyscale chart strips, a diagram, a poster, and one 17 MP diagram that is too large for any
  upscale). Each was viewed first, and none shows private material.
- **Git-ignored copies:** the 2 large ones live in `testdata/real/big/`, which is git-ignored.
  `scripts/fetch_real_testdata.sh` restores them on this machine and checks their sha256.
- **Synthetic images:** 44 files in `testdata/synthetic/syn_*`, generated by `scripts/make_synthetic.py`:
  - every colour type and bit depth, plus tRNS variants;
  - Adam7 images;
  - sizes from 1x1 up;
  - alpha fringe tests;
  - colour chunks, tRNS, APNG, and trailing data.

  `--big` also generates the git-ignored 4610-IDAT file.
- **Invalid inputs:** 8 files in `testdata/invalid/`.

`testdata/MANIFEST.md` lists origin, type and checksum for each file. The tool is only ever run on copies under
`results/tmp/`.

## Correctness

```sh
python3 scripts/run_factors.py  $PWD/bin/blood_lanczos testdata/synthetic testdata/synthetic/big testdata/real testdata/real/big
python3 scripts/compare_pillow.py
python3 scripts/explain_mismatch.py -j 3
bash    scripts/invalid_inputs.sh $PWD/bin/blood_lanczos
```

- **Sizes** (`results/sizes.md`): 59 images × 8 factors = 472 runs. 457 succeed with exactly the expected size and open
  in Pillow (an independent decoder). 15 are refused, all as expected by the output limit: the upscales of the 17 MP
  image, and x3–x5 of the 12.6 MP many-IDAT file. Every source sha256 is unchanged.
- **Invalid inputs** (`results/invalid.md`): 38 cases, 0 failures.
  - Cases: argument count, relative paths, 9 bad factors, a missing file, a directory, each file in `testdata/invalid/`,
    and APNG.
  - Each is checked for the exit code, the stderr prefix, empty stdout, an unchanged directory listing (including hidden
    temp files) and unchanged sha256 of every file.
  - A valid case run twice replaces its output with identical bytes.

**Pixel comparison with Pillow 13.0.0** (`results/correctness.md`). The tolerance was written into `PLAN.md`
**before** the first comparison and was not changed:
- **Metric:** 8-bit premultiplied values (colour `round(c·a/255)`, alpha as is).
- **Pass rule, per image and factor:** max abs diff ≤ 3 **and** mean abs diff ≤ 0.5 **and** ≤ 1 % of values differing
  by more than 1.

| set | cases | pass | worst max | worst mean | average mean |
|---|---|---|---|---|---|
| real images (incl. the 2 big ones) | 108 | 104 | 3 | 0.44 | 0.055 |
| opaque real images (screenshots, diagrams, grey strips, poster) | 60 | 60 | **1** | 0.09 | 0.021 |
| synthetic (incl. the many-IDAT file) | 349 | 323 | 3 | 0.78 | 0.104 |
| **all** | **457** | **427** | **3** | 0.78 | 0.093 |

**30 cases fail the gate, and the README does not hide them.** Every one is a transparent or palette image, or a tiny
output (16x16 → 3x3, where one value is 11 % of the image). One is a checkerboard tie. `results/explain.md` shows the
cause with evidence:

- **Exact model and emulation:** `scripts/exact_model.py` has an exact float64 model of the same maths, and a numpy
  emulation of every Pillow rounding step. **Both were written for this project by our own analysis sub-agent**, from
  the formulas in Pillow's `Resample.c` and `Convert.c`. They were not taken from Pillow or any other outside source. The emulation is **byte-identical to real Pillow on all 457 cases**.
- **f32 model of our code:** an f32 model of our code is byte-identical to our binary on all 457 cases.
- **Our output against the exact result:** it is **never more than 1 away, and passes the gate on 457/457**. Every
  value that differs by 1 is within 1e-4 of a .5 rounding tie.
- **Pillow against the exact result:** it passes on only 428/457. Its error is concentrated on partly transparent
  pixels, and in 29 of the 30 failing cases our output equals the exact result while Pillow's does not.
- **Main cause:** Pillow's final step. It rounds the premultiplied result to 8 bits, then divides by α with truncation,
  which magnifies the rounding error at low α and biases it downwards. With only that step turned off, the emulated
  Pillow passes the gate against our output in 29 of 30 cases. The rest comes from its 8-bit intermediate.
- **The tie case:** `syn_checker_255` at /5 is a 1-pixel checkerboard whose exact result is 127.5 everywhere. Our f32
  sums land just above the tie and Pillow's fixed-point sums land just below it. Each is within 1 of the exact value,
  but together they give a mean difference of 0.62.

The Blood tests also check the maths without Pillow:
- kernel values;
- tap windows and normalisation for every factor;
- constant images staying exact;
- identity size;
- 1-pixel axes;
- the alpha-fringe proof;
- step and impulse edges up and down, with expected bytes from a float64 model (Pillow gives the same bytes).

Two of these tests were deliberately broken to show they catch a kernel that is not widened.

## Performance

**Where these numbers come from:** a release build of master at commit `2a23dd2`. Its `src/` was last changed in
`a74080a`, which includes all the I/O fixes from review. They were rerun on 24 Dec 2026 at 02:31, one run at a time, with
the 1-minute load average about 1.1 and 12.9 GB of memory free. The first benchmark run (commit `85db444`, before the I/O
fixes) gave the same numbers within a few percent; that run is kept in git history.

Method in `results/BENCH_METHOD.md`. In short:
- **Machine and versions:** Intel Xeon (Sapphire Rapids class) KVM guest, 8 vCPUs, 16 GB. Blood 0.0.21 release build
  (x86-64-v3, AVX2+FMA; overflow and bounds checks stay on) against Python 3.13.5 + Pillow 13.0.0 (zlib 1.3.1).
- **Threads:** **both single-threaded**.
- **Runs:** 1 warm-up, then 5 runs per case, each in a fresh process; medians.
- **Blood measurement:** stage times come from `BLOOD_LANCZOS_TIMING=1` (`timing decode_ms=.. resample_ms=..
  encode_ms=.. write_ms=..` on stderr). Wall time and peak RSS are per process, and `blood profile --bin` covers
  tiny cases.
- **Pillow measurement:** Pillow stages are timed in-process, so its total **excludes** about 45–50 ms of interpreter
  start-up. Its RSS includes about 25 MB of interpreter.
- **Encoders:** Pillow's PNG level is 6. `pkg/image` has no level setting. Output files are within 0.93–1.08× of
  Pillow's sizes, except one screenshot at x4/x5 (1.3×).

| image | factor | output | Blood decode / resample / encode / **total** ms | RSS MB | Pillow decode / resample / encode / **total** ms | RSS MB |
|---|---|---|---|---|---|---|
| icon 16x16 | 5 | 80x80 | 0.0 / 0.1 / 0.4 / **2.2** | 2.8 | 21.0 / 0.1 / 13.7 / **34.9** | 25 |
| screenshot 844x390 | 2 | 1688x780 | 1.3 / 9.3 / 18.1 / **31.8** | 13 | 26.7 / 24.1 / 97.4 / **147.4** | 37 |
| screenshot 844x390 | 5 | 4220x1950 | 1.5 / 45.3 / 125.1 / **179.4** | 61 | 27.6 / 118.2 / 388.9 / **535.3** | 90 |
| screenshot 844x390 | -4 | 211x98 | 1.3 / 2.1 / 0.5 / **6.0** | 3.8 | 27.6 / 4.1 / 15.0 / **46.9** | 28 |
| diagram 1568x1434 | 2 | 3136x2868 | 8.5 / 68.0 / 91.1 / **173.0** | 63 | 45.6 / 162.1 / 268.5 / **477.0** | 110 |
| diagram 1568x1434 | 4 | 6272x5736 | 7.2 / 206.1 / 299.6 / **521.2** | 245 | 46.2 / 540.3 / 1130.3 / **1718.5** | 308 |
| diagram 1568x1434 | 5 | 7840x7170 | 8.5 / 324.6 / 476.1 / **821.9** | 375 | 46.6 / 823.9 / 1820.7 / **2713.3** | 465 |
| diagram 1568x1434 | -2 | 784x717 | 7.5 / 16.6 / 7.0 / **34.3** | 13.5 | 45.9 / 37.7 / 32.5 / **116.2** | 49 |
| 17 MP diagram 2970x5856 | -2 | 1485x2928 | 54.2 / 125.5 / 34.8 / **218.6** | 86 | 203.0 / 299.0 / 131.0 / **635.1** | 207 |
| 17 MP diagram 2970x5856 | -5 | 594x1171 | 52.6 / 102.6 / 7.9 / **165.8** | 72 | 202.4 / 231.2 / 36.6 / **468.0** | 174 |

All 21 cases are in `results/bench_table.md`.
- **Resampling alone:** our resampler takes **0.37–0.52×** Pillow's time on the non-trivial images.
- **End to end:** 0.13–0.36× on those images (0.05–0.06× on the 16x16 icon, where Python start-up dominates Pillow).
- **Biggest stage:** on upscales, `pkg/image`'s PNG encoder is the largest stage.

**Bottleneck found and fixed** (`results/bench_before_after.md`, `results/bench_micro.md`):

| stage | before | after | fix |
|---|---|---|---|
| unpremultiply | slow | 3× faster | branch-free, 4 pixels per step |
| vertical pass | slow | 3× faster | accumulates in registers |
| horizontal pass | slow | 1.7× faster | two pixels in parallel |
| intermediate image | full f32 copy (133 MB on a 1080p ×2) | small ring of rows | removes the page-fault cost |

Effect: the 1080p ×2 resample went from 120.8 to 61.4 ms (`blood bench`). The diagram x4 resample went from 472 to
214 ms, with peak RSS down from 286 to 245 MB. The output stayed **byte-identical**: 424 cases plus 48 random-alpha
images were compared with `scripts/same_output.py`.

## Known limits

- The output is always 8 bits per channel and RGB/RGBA. 16-bit precision is not kept, and grey or palette inputs are
  not written back as grey or palette.
- The output limit is 64 Mi pixels (from `pkg/image`'s encoder). The check assumes RGBA rows, so a large *opaque* output
  that would just fit as RGB is still refused.
- Resampling is done on the stored values (usually sRGB gamma-encoded), not in linear light. Pillow does the same.
- The resampler runs on one thread.
- File names that are not valid UTF-8 are refused as "no such file", because `std.os.args()` replaces bad bytes.
- A symlink input gets its output next to the link, named after the link. If the output name is already a symlink, the
  link is replaced, never its target.
- An invalid `tRNS` is refused. libpng and Pillow would ignore it.

## How it was built

The lead agent wrote `PLAN.md` (the contracts, the decisions, and the tolerance, fixed before any results) and the
resample stub. It then merged and checked the sub-agents' work and wrote this README. The sub-agents were Claude Code
sub-agents, at most 4 at a time:
- **core** (Opus, worktree): `src/resample.blood` and its tests, then the widened-kernel tests.
- **io** (Opus, worktree): CLI, PNG I/O, `main`, end-to-end tests with fakes, then the fixes from review.
- **testdata** (Sonnet): picked and copied the real images, wrote the synthetic generator, the invalid files and the manifest.
- **harness** (Sonnet): the Python scripts for sizes, the Pillow comparison, invalid inputs and benchmarks.
- **analysis** (Opus): the exact float64 model and bit-exact Pillow emulation that explain the gate failures.
- **perf** (Opus, worktree): `src/bench.blood`, the benchmarks, and the resample speed-up.
- **review** (Opus, read-only): an independent review. It found 3 bugs, all fixed with tests: decoding failed above
  4096 chunks, the encoder's row-bytes limit was not checked up front, and a crafted IHDR trapped on overflow. It also
  found spec gaps (trailing data, grey iCCP, the stdout message, tRNS) and gaps in test coverage.

Git is local only, with unsigned commits and no remote.
