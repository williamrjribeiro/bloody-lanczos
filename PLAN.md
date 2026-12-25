# plan: Lanczos3 PNG resizer in Blood

Lead notes (24 Dec 2026):
- `blood` was NOT on PATH in the lead's shell; Blood 0.0.21 (`#ecd70744`) was used from its install directory.
- Lead model: Claude Opus 5.5 (`claude-opus-5-5`). Sub-agents: Claude Code sub-agents (Opus 5.5 for Blood code,
  Sonnet 5.6 for scripts/data), each in its own git worktree when it compiles Blood. At most 4 at once.
- `CLAUDE.md` is a symlink, and `blood` refuses to load a package that contains symlinks, so all Blood sources live
  in `src/` (`src: "src"` in `package.blood`).

## Reference

Pillow 13.0.0 (tag `13.0.0`, commit `293218ad059d994baf1777d882911bed6a49704a`), `src/libImaging/Resample.c`
(copied to `docs/reference/Resample.c` for study only, not compiled) and `Image.resize` in `src/PIL/Image.py`.
Licence MIT-CMU (`docs/reference/LICENSE-Pillow`). Pillow 13.0.0 is also installed for python3, so it is the
comparison oracle.

What we take from it (the algorithm, re-expressed, not ported line by line):
- Lanczos kernel `sinc(x) * sinc(x/3)` on `[-3, 3)`, support 3.
- Per axis: `scale = in/out`; `filterscale = max(scale, 1)`; `support = 3 * filterscale` (kernel is widened when
  downscaling, so it anti-aliases). For output index `i`: `center = (i + 0.5) * scale`;
  `xmin = max(0, trunc(center - support + 0.5))`, `xmax = min(in, trunc(center + support + 0.5))`; weight of source
  `x` is `K((x - center + 0.5) / filterscale)`; weights normalised to sum 1.
- RGBA is resized premultiplied (Pillow converts RGBA -> RGBa, resizes, converts back).
- Horizontal pass first, then vertical pass. The intermediate is clipped to `[0, 255]` per channel.
Where we deliberately differ: our intermediate and coefficients are floating point (f32 samples, f64-computed
weights) and only the final result is rounded once; Pillow uses 22-bit fixed-point weights and rounds to 8 bits after
each pass. So small (+-1..2) differences are expected.

## Behaviour decisions (brief left these open)

- Arguments: exactly two. Path must be absolute (starts with `/`) and end in `.png` (case-insensitive) -- the
  content is still checked by signature. Factor is exactly one of the strings `2 3 4 5 -2 -3 -4 -5` (no `+2`, no `02`).
- Output size per axis: factor `k > 0`: `n * k`. Factor `-k`: `max(1, floor((2n + k) / (2k)))`, i.e. `n / k`
  rounded to nearest, halves rounded up, never below 1 pixel.
- Output limit (revised during integration): `image.png_encode` refuses rasters over 67,108,864 pixels
  (`image.MAX_RASTER_PIXELS`) or over 268,435,456 bytes of RGBA rows (`h * (1 + 4w)`), so the tool checks exactly that
  rule (assuming alpha) from IHDR before decoding, overflow-safe. Input limit: `image.Caps.default()` (32,000,000
  pixels); chunk cap raised to file-size/12 so libpng files with many 8 KiB IDATs decode.
- Output name: `<stem>_x<k>.png` / `<stem>_div<k>.png` in the source folder, where `<stem>` is the file name without
  its final `.png` (any case) extension. Written to `<out>.tmp-<pid-or-random>` in the same folder, then renamed;
  the temp file is removed on failure. The source is opened read-only and never written. If the output name equals
  the input name (impossible with the scheme above) we refuse.
- PNG support (decode via `pkg/image`, which yields straight RGBA8):
  - colour types 0 (grey), 2 (RGB), 3 (palette), 4 (grey+alpha), 6 (RGBA), all legal bit depths 1/2/4/8/16,
    tRNS, Adam7 interlaced: SUPPORTED. 16-bit samples are reduced to 8 bits (high byte, libpng-style) before
    resampling: output is always 8 bits per channel.
  - Output colour type: RGB8 if every output pixel is opaque, else RGBA8 (that is what `image.png_encode` writes).
    Greyscale/palette inputs therefore come out as RGB(A); pixels are correct, file may be larger.
  - Animated PNG (`acTL` chunk anywhere before `IEND`): REFUSED with a clear message (we would silently drop frames).
  - Colour metadata `gAMA`, `cHRM`, `sRGB`, `iCCP`, `cICP` are copied to the output unchanged (resampling happens on
    the encoded values, like Pillow), except that `iCCP` is dropped for grey sources (a GRAY profile is invalid in
    the RGB output). Bytes after `IEND` are ignored. An invalid `tRNS` is refused as corrupt. All other ancillary chunks (`tEXt`, `zTXt`, `iTXt`, `pHYs`, `eXIf`, `tIME`,
    `bKGD`, `sBIT`, `hIST`, `sPLT`...) are dropped and the README says so.
  - Corrupt / truncated / bad CRC / not a PNG: refused, exit 1, nothing written.
- Exit codes: 0 success; 2 usage errors (argument count, relative path, bad factor); 1 everything else (missing file,
  unreadable, not PNG, corrupt, unsupported, too large, write failure). Messages go to stderr, start with
  `blood_lanczos: error: `. On success one line on stdout: the output path.
- Stage timing: if env `BLOOD_LANCZOS_TIMING=1`, print `decode_ms=.. resample_ms=.. encode_ms=.. write_ms=..` to
  stderr (used by the benchmarks to separate codec time from resampling time).
- Threads: the resampler is single-threaded (Pillow's resize is single-threaded too), unless benchmarks show a
  parallel version is worth adding behind the same API.

## Module layout and interfaces (lead-owned contract)

```
src/main.blood        namespace blood_lanczos        main() -> u8: wiring only
src/cli.blood         namespace blood_lanczos.cli    argument parsing/validation, output naming, size rule
src/pngio.blood       namespace blood_lanczos.pngio  chunk scan (support decision, metadata), decode, encode+inject, atomic write
src/resample.blood    namespace blood_lanczos.resample   the Lanczos3 core (pure, no needs)
src/*_tests.blood     tests beside each module
src/bench.blood       pub fn bench_* (synthetic in-memory images; decode / resample / encode separately)
scripts/              python + sh harness (Pillow reference, comparisons, invalid-input checks, benchmarks)
testdata/real/        copies of real images (big ones git-ignored, listed in testdata/MANIFEST.md)
testdata/synthetic/   generated images (labelled synthetic), generator script in scripts/
```

Core API (the only thing other modules call):

```blood
/// Resizes straight-alpha RGBA8 `src` (w*h*4 bytes, row-major) to out_w x out_h with Lanczos3,
/// premultiplied internally. Returns straight-alpha RGBA8, out_w*out_h*4 bytes.
pub fn blood_lanczos.resample.resize_rgba(src: [u8], w: u32, h: u32, out_w: u32, out_h: u32) -> Vec<u8>
    requires w > 0 && h > 0 && out_w > 0 && out_h > 0 && src.len() == w.to_u64() * h.to_u64() * 4
```

## Correctness tolerance (written BEFORE any comparison was run)

Reference output: Pillow 13.0.0, `Image.open(p)` -> RGBA (16-bit sources reduced to 8 bits by high byte, the same
rule as ours) -> `resize((W, H), Image.Resampling.LANCZOS)` (no `reducing_gap`, no box) with the same W, H.
Both outputs are compared in 8-bit premultiplied space: colour `round(c * a / 255)`, alpha as is (straight colour of
nearly transparent pixels is ill-conditioned and fully transparent colour is meaningless).
Per image and factor we report max abs diff, mean abs diff, and % of channel values that differ by more than 1.
Pass requires ALL of: max abs diff <= 3, mean abs diff <= 0.5, and <= 1% of values differ by more than 1.
Also reported (not gated): max/mean diff of straight RGB on pixels opaque in both.
These numbers are not to be loosened after seeing results; any failure is explained instead.

## Work split

| # | Piece | Who | Model |
|---|---|---|---|
| 1 | Resampling core `src/resample*.blood` | sub-agent "core" (worktree) | Opus |
| 2 | CLI + PNG I/O `src/cli*`, `src/pngio*`, `src/main.blood` | sub-agent "io" (worktree) | Opus |
| 3 | Test images: real copies + synthetic generator + manifest | sub-agent "testdata" | Sonnet |
| 4 | Harness: Pillow reference + compare, invalid-input + checksum script, bench scripts | sub-agent "harness" | Sonnet |
| 5 | Benchmarks (`src/bench.blood`, runs) + bottleneck fix | sub-agent "perf" (after 1-4) | Opus |
| 6 | Independent code review | sub-agent "review" (after 5) | Opus |
| - | Integration, merges, commits, README, final runs | lead | Opus |
