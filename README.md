<p align="center">
  <img src="docs/readme-banner.svg" alt="bloody-lanczos: Lanczos3 PNG resizer, written in Blood" width="720">
</p>

# bloody-lanczos

<p>
  <a href="https://blood-lang.org"><img src="docs/badge-blood.svg" alt="Blood 0.0.21" height="20"></a>
  <img src="docs/badge-lanczos.svg" alt="Lanczos3 PNG" height="20">
  <a href="LICENSE"><img src="docs/badge-mit.svg" alt="MIT licence" height="20"></a>
</p>

**a stupidly fast Lanczos3 PNG resizer, written in [Blood](https://blood-lang.org).**

as rust is to robots, blood is to man. and man, apparently, wanted his screenshots bigger.

```
blood_lanczos /absolute/path/photo.png FACTOR      # FACTOR is one of 2 3 4 5 -2 -3 -4 -5
```

`2` doubles width and height, `-2` halves them, and so on. The result is written next to the source as
`photo_x2.png` (or `photo_div2.png`, `photo_x5.png`, ...), and its path is printed on stdout. The source is only ever
read. Running again replaces the tool's earlier output (written to a temporary sibling file, then renamed).

No flags, no config file, no surprises. Two arguments, one algorithm, zero `unsafe`.

## the blood count

Geometric mean of whole-command median times across the 10 default cases, 7 measured rounds in alternating order
after 1 warm-up. Sorted fastest first. Each thread column has its own `1.0x`, and that `1.0x` is the fastest tool
in the column: Blood Fast. Lower is better, and `3.9x` means "took 3.9 times as long".

| implementation | version | 1T | 1T vs fastest | 8T | 8T vs fastest | output (KiB, geomean) | closeness to Pillow (worst max / % >1) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| **Blood Fast** | Blood 0.0.21 | **21.2 ms** | **1.0x** | **12.6 ms** | **1.0x** | 278.8 | 3 / 0.51% |
| Blood balanced | Blood 0.0.21 | 27.1 ms | 1.3x | 14.1 ms | 1.1x | 267.0 | 3 / 0.51% |
| C libvips (upscales use bicubic) | 8.19.0 | 83.3 ms | 3.9x | 69.4 ms | 5.5x | 476.0 | 27 / 4.79% |
| Rust pic-scale | 0.7.18 | 98.6 ms | 4.7x | 100.3 ms | 7.9x | 267.4 | 10 / 0.46% |
| Rust fast_image_resize | 6.2.0 | 105.3 ms | 5.0x | 102.7 ms | 8.1x | 265.9 | 26 / 0.55% |
| Rust image | 0.25.10 | 162.6 ms | 7.7x | 161.1 ms | 12.8x | 247.6 | 28 / 0.51% |
| Pillow (reference) | 13.0.0 | 302.4 ms | 14.3x | 302.8 ms | 24.0x | 262.8 | 0 |
| Zig zignal (not equivalent Lanczos3) | 0.9.1 | 393.9 ms | 18.6x | 393.1 ms | 31.2x | 719.9 | 255 / 17.1% |

Times are whole-command wall time, so PNG decoding and encoding are in the blood too. Read the caveats before you
declare victory on anyone's behalf:

- **The Rust rows are mostly a PNG encoder.** The Rust wrappers share the `image` crate's single-threaded PNG
  encoder. On `syn_photo_640x480` x2, re-encoding the output alone took about 350 ms of a roughly 355 ms
  `fast_image_resize` command, which is why 8 threads barely move the Rust numbers. Those rows measure the whole
  command with that wrapper, not the resizer kernels alone.
- **libvips only downscales with Lanczos3.** Its upscales (x2 and x4) go through `vips_affine` with bicubic
  interpolation, and it does not premultiply alpha.
- **zignal is not equivalent Lanczos3.** Its `.lanczos` is a 2D 6x6 kernel that leaves border pixels unset
  (zero-filled by the wrapper) and drifts far from Pillow. It is timed, and labelled honestly.
- **stb_image_resize2 is excluded** because it has no Lanczos filter.
- **Noise:** the A/A check (`blood_fast` against itself under a second label) had a 2.91% median absolute
  difference (9.33% max). Differences smaller than that are weather, not skill.
- **Pillow** includes about 45-55 ms of Python start-up in its whole-process time.

Machine: Intel Xeon, 8 cores, 15.63 GiB RAM, Debian 13, Linux 6.12.113+, KVM, ext4. Full per-case tables (fastest
first, with `ms` and `vs fastest`), sizes, peak memory and raw data:
[`results/compare/summary.md`](results/compare/summary.md) and
[`results/compare/runs.csv`](results/compare/runs.csv). How to reproduce it, and where to get each third-party
tool: [`bench/compare/README.md`](bench/compare/README.md). Every speed trick tried, kept or drained:
[`OPTIMIZATIONS.md`](OPTIMIZATIONS.md).

## summon it from a fresh clone

You need Blood 0.0.21 ([install it](https://github.com/anomalyco/blood)). If `blood` is not on your PATH, add the
directory that holds it; the installer puts it in `~/.blood/bin`:

```sh
export PATH="$HOME/.blood/bin:$PATH"         # only if blood is not already on PATH
blood check && blood lint && blood test      # 70 Blood tests
blood build -o bin/blood_lanczos             # release (optimised) build
bin/blood_lanczos "$PWD/examples/logo_eof_softalpha.png" 2
blood bench                                  # micro-benchmarks in src/bench.blood
```

It was built by a lead agent running Claude **Opus 5.5** (`claude-opus-5-5`) in T3 Code, which directed Claude Code sub-agents (see
"how it was made"). Sources are in `src/` (`src: "src"` in `package.blood`), because `CLAUDE.md` is a symlink and `blood`
refuses to load a package folder that contains one.

| file | contents |
|---|---|
| `src/resample.blood` | the Lanczos3 core: `resize_rgba` (pure), `resize_rgba_par` (`PoolTasks`), `Plan` + L1-hot 2-row streaming, direct RGB8 widening |
| `src/pngdec.blood` | fast direct strided RGB8 PNG decoder with parallel 2-pass `None`/`Sub` unfilter, zero-residual 8-row mixed `Up`/`Paeth` AVX2 wavefront, SIMD 4-row/single-row fallbacks, and zero-copy multi-IDAT stored inflate |
| `src/pngenc.blood` | parallel striped PNG encoder: fixed `Up` SIMD RGB filtering (with same-row fast path), sync-flushed LZ77 + Dynamic Huffman DEFLATE (`Fast` default, optional `Balanced`), `adler32_combine`, fused opaque pipeline |
| `src/cli.blood` | argument parsing and validation, size rule, output naming, exit codes |
| `src/pngio.blood` | chunk scan (CRC, IHDR, APNG, tRNS, colour chunks), size limits, fallback decode/encode via `pkg/image`, atomic write |
| `src/main.blood` | `run(args) -> u8 needs { Fs, Stdio, Env, Tasks }`, `main()` wiring `PoolTasks`, optional stage timing |
| `src/*_tests.blood` | 70 Blood tests; end-to-end tests run on `std.sys.MemFs` + `Stdio.Capture` + `Tasks.Deterministic` fakes |
| `src/bench.blood` | `blood bench` functions (decode / resample / encode separately, synthetic in-memory images) |
| `scripts/` | Python harness: Pillow comparison, invalid inputs, benchmarks, exact model, test image generator |
| `results/` | the committed reports (`results/opt/` holds the optimisation profile, techniques log, and before/after/Pillow tables) |
| `OPTIMIZATIONS.md` | the ledger of every speed technique tried in rounds 2, 3 and 4, kept or undone, with results |
| `results/opt2/changes.csv` | raw per-commit round-3 ledger data (one row per commit) |
| `results/opt3/changes.csv` | raw per-commit round-4 ledger data (one row per commit) |
| `LICENSE` | MIT licence for this project |

## the reference, and its bloodline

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

## design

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

**speed.** Zero `unsafe` blocks across the entire codebase; all low-level performance helpers are safe Blood using `std.simd` and scoped `@overflow(wrap)` annotations:
- **Multi-core parallelism (`std.tasks.PoolTasks`):** uses all available CPU cores by default (override with `BLOOD_THREADS=1` for single-threaded runs; tiny images `<32 KiB` raw / `<65,536` pixels bypass threading with zero pool overhead). 1-thread and 8-thread runs produce **SHA-256 byte-identical** PNGs.
- **Resampling (`src/resample.blood`):** 4-way unrolled `u8x32` opacity scan (skipped when IHDR color type is 0/2 without `tRNS`), SIMD `u8x16 -> i32x8 -> f32x8` premultiply/widen (direct RGB8 widening without RGBA8 input expansion), 256-bit `f32x8` paired-tap horizontal pass batched 4 source rows at a time, and a fused vertical + unpremultiply pass keeping 8 pixels (`4 × f32x8`) in YMM registers straight to 2-swizzle `u8x16` byte packing.
- **Fused stripe pipeline & parallel PNG encoder (`src/pngenc.blood`):** on large opaque images, each of up to 16 dynamic work-stealing stripes (`std.tasks.par_map_dynamic`) resamples into two L1-hot `ow * 4`-byte rolling row buffers (`std.mem.swap`), filters opaque RGB rows after row 0 with `try_same_row_tag` + fixed `Up` (`filter_rgb_direct` -> `image.png.filter_rgb_bulk_sub`, with full 5-filter scoring on row 0 and RGBA stripes) into a reusable `<=512 KiB` L2-resident chunk buffer, and compresses by default with the `Fast` 2-way `hash4` + 1-way `hash3` + 1-step lazy 32,768-token Dynamic Huffman matcher (set `BLOOD_LANCZOS_COMPRESS=balanced` for the optional smaller-file `Balanced` 15-bit 4-byte hash-chain matcher: depth 6, `max_lazy = 8`, `nice_len = 64`, `max_insert = 16`, 12,288-token blocks) with RFC 1951 sync-flush stitching and associative `adler32_combine`. This eliminates both the full-frame RGBA8 output buffer (144–225 MB on big upscales) and the full-frame filtered raster buffer (108–169 MB).
- **Direct RGB8 PNG decode (`src/pngdec.blood`):** for non-interlaced 8-bit RGB8 inputs without `tRNS`, skips redundant CRC-32 re-checking (already verified by `pngio.scan`), streams stored multi-IDAT files directly into `raw` without a gather copy, inflates compressed streams into `h * (1 + 3*w)` bytes, and unfilters in-place in parallel across `None`/`Sub` restart rows (`unfilter_rgb_inplace_par`) using an 8-row `u8x32` mixed `Up`/`Paeth` diagonal wavefront with a zero-residual copy-above fast path plus 4-row and `i16x8` SIMD fallbacks, avoiding row compaction and RGB8→RGBA8 expansion.
- **Low-level idioms explained:** `@overflow(wrap)` is confined strictly to wrapping SIMD/bit-twiddling/hash/Huffman helpers (keeping outer loop counters non-wrapping so Blood's prover and LLVM eliminate bounds checks); `[0u8; 32]` stack staging arrays in `f32x8_bits` / `store_low_bytes` / `pack_pair16` are zero-cost bitcasts eliminated by LLVM SROA (idiom from Blood's `pkg/image`).

**output size.** Factor `k > 0` gives `n·k`. Factor `−k` gives `max(1, ⌊(2n + k) / 2k⌋)`, i.e. `n/k` rounded to the
nearest integer with halves rounded up, and never below 1 pixel. Examples: 433 → /2 → 217, 16 → /5 → 3, 1 → /5 → 1.

**errors.** Each error gives one line on stderr starting `blood_lanczos: error: `, a non-zero exit code, and no output or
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

## test images

- **Real images:** `testdata/real/` holds 14 **copies** of images from other coding projects (icons, logos with soft
  alpha, UI screenshots, greyscale chart strips, a diagram, a poster, and one 17 MP diagram that is too large for any
  upscale). Each was viewed first, and none shows private material.
- **Git-ignored copies:** the 2 large ones live in `testdata/real/big/`, which is git-ignored, so a fresh clone does
  not have them. `scripts/fetch_real_testdata.sh` checks the sha256 of whatever is present and restores a missing
  file only if you point `REAL_TESTDATA_SRC` at a directory holding the originals; otherwise it reports them missing.
- **Synthetic images:** 44 files in `testdata/synthetic/syn_*`, generated by `scripts/make_synthetic.py`:
  - every colour type and bit depth, plus tRNS variants;
  - Adam7 images;
  - sizes from 1x1 up;
  - alpha fringe tests;
  - colour chunks, tRNS, APNG, and trailing data.

  `--big` also generates the git-ignored 4610-IDAT file.
- **Invalid inputs:** 8 files in `testdata/invalid/`.

`testdata/MANIFEST.md` lists what each file is and its checksum. The tool is only ever run on copies under
`results/tmp/`.

## correctness: the blood test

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

**30 cases fail the gate, and this README does not hide them.** Blood is honest about its spills. Every one is a transparent or palette image, or a tiny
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

**Pixel changes vs baseline (`b581f39`).** Compared with the unoptimised scalar `b581f39` binary, **88 of 457**
cases differ in output pixels (**71 of 440** committed cases excluding the git-ignored `big/` images); the other 369
cases are pixel-identical. The **largest channel difference is 1** (`23,705` of `2,012,457,380` channel values,
`0.00118%`), coming from 1-ULP `.5` rounding ties due to pairwise even/odd `f32x8` horizontal summation and skipping the
opaque `255.0 / 254.99998` division. The Pillow comparison is completely unchanged: the **same 30 misses** out of 457,
worst max abs diff **3**, worst mean **0.7750**.

The Blood tests also check the maths without Pillow:
- kernel values;
- tap windows and normalisation for every factor;
- constant images staying exact;
- identity size;
- 1-pixel axes;
- the alpha-fringe proof;
- step and impulse edges up and down, with expected bytes from a float64 model (Pillow gives the same bytes).

Two of these tests were deliberately broken to show they catch a kernel that is not widened.

## performance against its own past

**Where these numbers come from:** alternating runs (1 warm-up + 5–7 rounds per case, medians, `results/opt/bench_after.md`) comparing the original single-threaded baseline (`b581f39`), the optimized `opt-neon` release build (`blood build -o bin/blood_lanczos`) on **1 thread** (`BLOOD_THREADS=1`) and **8 threads** (default `Balanced` compression, plus optional `BLOOD_LANCZOS_COMPRESS=fast`), and **Pillow 13.0.0** (single-threaded, zlib 1.3.1).

- **Machine and versions:** Intel Xeon (Sapphire/Emerald Rapids class) KVM guest, 8 vCPUs, 16 GB RAM, no swap. Blood 0.0.21 release build (x86-64-v3, AVX2+FMA; overflow and bounds checks on by default; 0 `unsafe`). Optional `--lto thin` adds another ~3–10% on 8-thread upscales; the table below uses plain `blood build`.
- **Threads:** Blood uses `std.tasks.PoolTasks` (shown separately for `1T` and `8T`; **1T and 8T outputs are SHA-256 byte-identical on all 21/21 cases** in both `Balanced` and `Fast` modes). **Pillow runs on 1 thread**; the table reports Pillow's work-only time (`pil_total`, excluding ~45–55 ms of Python start-up) while Blood times are full process wall time (fork to exit).
- **Compression default & optional `Balanced` mode:** Default mode is `Fast` parallel DEFLATE (2-way `hash4` + 1-way `hash3` + 1-step lazy) paired with fixed `Up` filtering on opaque RGB rows after row 0 (`+6.86%` total bytes over the 457 outputs vs round-3 `8c58d80`, worst >100 KiB `+17.03%`). Set `BLOOD_LANCZOS_COMPRESS=balanced` (CLI unchanged) to select the optional smaller-file `Balanced` hash-chain matcher (depth 6, `max_lazy = 8`, `nice_len = 64`, `max_insert = 16`). The historical Round 2 table below shows the earlier `Balanced` (depth 24) vs `Fast` measurements; Round 3 and Round 4 measurements live in [`OPTIMIZATIONS.md`](OPTIMIZATIONS.md) and `results/opt3/`.

| image | factor | output | Old Blood (1T) ms | Bal (1T) ms | Bal (8T) ms | Fast (8T) ms | Pillow work (1T) ms | Bal 1T vs Old | Bal 8T vs Old | Bal 8T vs Pil | Old→Bal 8T RSS MiB | Bal/Old (Bal/Pil) size |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| icon 16x16 | 5 | 80x80 | 3.2 | 3.2 | **3.1** | 3.0 | 51.0 | 1.00× | **1.04×** | **16.4×** | 2.9 → 3.3* | 1.000× (0.972×) |
| screenshot 844x390 | 2 | 1688x780 | 43.6 | 38.6 | **15.1** | 13.9 | 200.6 | 1.13× | **2.90×** | **13.3×** | 13.1 → 12.0 | 1.042× (1.057×) |
| screenshot 844x390 | 4 | 3376x1560 | 205.5 | 128.3 | **36.1** | 26.1 | 513.9 | 1.60× | **5.69×** | **14.2×** | 40.5 → 19.8 | 1.049× (1.361×) |
| screenshot 844x390 | 5 | 4220x1950 | 224.9 | 168.9 | **41.3** | 28.9 | 708.8 | 1.33× | **5.44×** | **17.2×** | 60.7 → 22.4 | 1.066× (1.398×) |
| screenshot 844x390 | -4 | 211x98 | 7.9 | 6.9 | **6.8** | 6.4 | 66.1 | 1.14× | **1.17×** | **9.8×** | 5.5 → 5.6 | 0.980× (0.932×) |
| diagram 1568x1434 | 2 | 3136x2868 | 225.5 | 89.8 | **33.2** | 33.3 | 647.8 | 2.51× | **6.80×** | **19.5×** | 62.9 → 25.3 | 1.004× (0.936×) |
| diagram 1568x1434 | 4 | 6272x5736 | 647.3 | 282.1 | **70.6** | 61.6 | 2188.6 | 2.29× | **9.16×** | **31.0×** | 245.4 → **37.5** | **0.991× (0.968×)** |
| diagram 1568x1434 | 5 | 7840x7170 | 992.5 | 424.6 | **105.4** | 82.6 | 3337.9 | 2.34× | **9.42×** | **31.7×** | 374.7 → **43.6** | **0.997× (0.984×)** |
| diagram 1568x1434 | -2 | 784x717 | 41.5 | 24.6 | **17.7** | 17.0 | 162.8 | 1.69× | **2.34×** | **9.2×** | 13.5 → 15.9 | 1.000× (0.959×) |
| 17 MP diagram 2970x5856 | -2 | 1485x2928 | 271.5 | 128.1 | **71.3** | 73.3 | 780.7 | 2.12× | **3.81×** | **10.9×** | 85.8 → **65.8** | 1.032× (0.974×) |
| 17 MP diagram 2970x5856 | -5 | 594x1171 | 198.5 | 99.6 | **69.5** | 67.0 | 594.9 | 1.99× | **2.86×** | **8.6×** | 71.8 → **62.2** | 1.013× (0.989×) |

\* Icon floor-free RSS measured via `blood profile --bin` on `icon_favicon16.png 4` (`2.91 → 3.30 MiB`); launcher `ru_maxrss` floor is `5.54 MiB`. All 21 cases (including per-stage `decode / resample / encode / write` splits, `Balanced` vs `Fast` 1T/8T times, RSS, and exact byte counts) are in `results/opt/bench_after.md` and `results/opt/bench_after.csv`.

**Per-stage headline summary (Old 1T → Balanced 1T → Balanced 8T, ms):**
- `ui_tab_picker x2`: decode `1.9 → 1.8 → 1.8`, resample `12.9 → 4.2 → 1.3`, encode `24.2 → 28.0 → 6.1`, wall `43.6 → 38.6 → 15.1` (**2.90×**).
- `diagram_sequence_dark x4`: decode `9.8 → 7.5 → 7.5`, resample `258.2 → 81.3 → 14.5`, encode `367.5 → 177.9 → 31.9`, wall `647.3 → 282.1 → 70.6` (**9.16×**; peak RSS `245.4 → 37.5 MiB`, size **0.991×** old / **0.968×** Pillow).
- `oversize_c4_components /2`: decode `66.1 → 48.7 → 45.8`, resample `155.9 → 53.9 → 12.1`, encode `44.4 → 17.1 → 4.5`, wall `271.5 → 128.1 → 71.3` (**3.81×**; peak RSS `85.8 → 65.8 MiB`, size **0.974×** Pillow).

**optimisation log:** every technique tried so far, kept or undone, with its measured effect, is in [`OPTIMIZATIONS.md`](OPTIMIZATIONS.md).

**Techniques summary** (full public Blood codebase survey + catalogue of kept vs rejected experiments in `results/opt/techniques.md`):
- **Helped:** SIMD `u8x16 -> f32x8` premultiply + opaque fast path; 256-bit `f32x8` paired-tap 4-row batched horizontal pass; fused vertical + unpremultiply with 6-tap kernel and 2-swizzle byte packing (`blood bench` 1080p ×2 single-threaded `61.4 → 25.7 ms`); `PoolTasks` multi-core parallelism + `par_map_dynamic(..., 1)` dynamic work-stealing (from `zaydiscold/gyrase`); parallel sync-flushed `Balanced` 4-byte hash-chain + O(1) 3-byte hash + lazy DEFLATE (`adler32_combine`); fused L1-hot 2-row + L2-hot ≤512 KiB chunk streaming; stride-sampled PNG row filtering; direct strided RGB8 PNG decode with 8-row mixed `Up`/`Paeth` AVX2 diagonal wavefront.
- **Did not help (reverted):** Q14/Q7 `i16x16.madd` (`VPMADDWD`) fixed-point resampler (2.5–3.1× slower than 4-way unrolled `f32x8` AVX2 FMA); pre-packed `Vec<simd<f32, 8>>` tap weights (neutral/0.96–1.00× due to 4× larger L1d footprint); aggressive LZ77 miss-skip (negligible speed gain, +1.5% size).

## cross-implementation benchmark

The table at the top of this README comes from `bench/compare/`, a reproducible comparison of the Blood resizer against
other Rust, Zig and C Lanczos3 PNG resizers (plus Pillow as reference), using
only synthetic images and whole-process timing. See
[`bench/compare/README.md`](bench/compare/README.md) for how to obtain the
third-party implementations, set the tool environment variables and rerun it.

- Scripts and wrappers: [`bench/compare/`](bench/compare/)
- Machine/OS/toolchain data: [`results/compare/machine.md`](results/compare/machine.md)
- Final quiet-machine comparison: [`results/compare/summary.md`](results/compare/summary.md),
  raw timings [`results/compare/runs.csv`](results/compare/runs.csv) and
  [`results/compare/build_info.json`](results/compare/build_info.json).
- Earlier partial smoke run (not the final numbers):
  [`results/compare/smoke/summary.md`](results/compare/smoke/summary.md) and
  [`results/compare/smoke/runs.csv`](results/compare/smoke/runs.csv).

Rerun from the repository root (set the tool paths described in `bench/compare/README.md`):

```sh
python3 bench/compare/run_compare.py
python3 bench/compare/machine_info.py
```

Whole-command times include PNG decode and encode. The Rust wrappers share the
`image` crate PNG encoder, and encoding the 1280x960 output alone took about
350 ms, close to the whole Rust command time on that case, so those rows are
not a measure of the resizers alone. libvips upscales use bicubic interpolation,
not Lanczos3. zignal's `.lanczos` is a 2D 6x6 kernel that leaves border pixels
unset and differs strongly from Pillow, so it is not an equivalent Lanczos3.

## known limits (nobody is immortal)

- The output is always 8 bits per channel and RGB/RGBA. 16-bit precision is not kept, and grey or palette inputs are
  not written back as grey or palette.
- The output limit is 64 Mi pixels (from `pkg/image`'s encoder). The check assumes RGBA rows, so a large *opaque* output
  that would just fit as RGB is still refused.
- Resampling is done on the stored values (usually sRGB gamma-encoded), not in linear light. Pillow does the same.
- Single-stream zlib inflation during PNG decode remains single-threaded (~32 ms floor on the 17.4 MP diagram), making
  decode the dominant stage on very large downscales.
- Parallel sync-flushed DEFLATE (`Fast` default with fixed `Up` filtering on opaque RGB rows after row 0) adds
  `+6.86%` total bytes over the 457 outputs vs round-3 `8c58d80` (worst >100 KiB `+17.03%` on `ui_tab_picker x2`;
  set `BLOOD_LANCZOS_COMPRESS=balanced` for smaller files with the hash-chain matcher). Outside the >100 KiB set,
  some small synthetic patterns grow more (`syn_greya16 x5` 2.23×). See [`OPTIMIZATIONS.md`](OPTIMIZATIONS.md) for
  full Round 2–4 size and timing details.
- File names that are not valid UTF-8 are refused as "no such file", because `std.os.args()` replaces bad bytes.
- A symlink input gets its output next to the link, named after the link. If the output name is already a symlink, the
  link is replaced, never its target.
- An invalid `tRNS` is refused. libpng and Pillow would ignore it.

## how it was made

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

Commits are unsigned. Write with blood, and you will experience that blood is spirit.

## licence

This project is licensed under the MIT License. See [`LICENSE`](LICENSE).

Pillow's reference materials in `docs/reference/` stay under Pillow's MIT-CMU licence; the full notice is in
[`docs/reference/LICENSE-Pillow`](docs/reference/LICENSE-Pillow).
