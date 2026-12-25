# benchmark method

How the blood was drawn: the method behind the numbers below.

## Machine and versions

- CPU: Intel Xeon (family 6, model 207, i.e. Sapphire/Emerald Rapids class), KVM guest, 8 vCPUs
  (1 thread per core), L1d 48 KiB per core, 16 GB RAM, no swap. Linux 6.12.113+.
- The machine is shared. Benchmarks ran one at a time, with no build or other heavy job running
  alongside. The load average at the start of each run is recorded in `bench_blood.md` /
  `bench_pillow.md` (about 1.0 for the final runs). A first Pillow run made while another 4-core
  job was running (load about 4) was thrown away and repeated.
- Blood 0.0.21 (`#ecd70744`); `pkg/image` from the same release (tag `v0.0.21`, commit
  `37743b769c9addf5c6ed0357caede6d6e8979992`); Debian clang 19.1.7 as Blood's C/LLVM toolchain.
  Release build: `blood build -o bin/blood_lanczos` (optimised by default; Blood keeps integer
  overflow and bounds checks on in release builds). The target is x86-64-v3, so the binary uses
  AVX2 + FMA, not AVX-512.
- Reference: Python 3.13.5, Pillow 13.0.0 (with zlib 1.3.1), numpy 2.5.5 (numpy is used by the
  harness only for 16-bit greyscale inputs, none of which are in the benchmark set).

## Threads

- Blood: single-threaded. The resampler, `pkg/image`'s decoder and encoder all run on the main
  thread; no `std.tasks` pool is used. No multi-threaded resampler was added: see "Not done" below.
- Pillow: `Image.resize` (`ImagingResample`) is single-threaded; decode and encode too.

## What is measured

For every (image, factor) case: 1 untimed warm-up, then 5 timed runs, each in a fresh process.
Medians are reported (minimums are in the CSVs). Inputs are copies under `results/tmp/bench/`
(never the files in `testdata/`), already in the page cache after the warm-up.

Blood (`scripts/bench_blood.sh BIN --runs 5 --factors=2,4,5,-2,-4,-5 IMAGES`):
- **wall / total**: whole process, fork to exit, measured by a minimal `python3 -I -S` launcher.
  It includes process start (~1.7 ms), reading the file and the chunk scan.
- **stages** from `BLOOD_LANCZOS_TIMING=1` (`std.perf.now_ns`):
  - decode: `image.png_decode` to straight RGBA8;
  - resample: `resize_rgba`, which includes premultiply and unpremultiply;
  - encode: `image.png_encode` plus inserting the colour chunks;
  - write: temp file + rename.
- **peak RSS**: the child's `ru_maxrss`. This cannot go below the launcher's own size (5.5 MB
  floor). For cases at the floor, the table uses the peak RSS from `blood profile --bin` (median
  of 5), which has no such floor.

Pillow (`scripts/bench_pillow.py --runs 5 --factors=... IMAGES`), timed inside one worker process
per run:
- decode = `Image.open` + `load()` + `convert("RGBA")`: the same work as Blood's decode, which
  also outputs RGBA8;
- resample = `im.resize((W, H), Image.Resampling.LANCZOS)`, with the same output size rule as
  the tool, no `reducing_gap`. Pillow premultiplies RGBA internally, and that is included;
- encode = `convert("RGB")` when fully opaque (as the tool does), then `save(buf, "PNG")` to
  memory;
- write = temp file + rename.
- total = the sum of those stages. It excludes interpreter start-up, imports and the harness's header scan (process wall
  time minus total is ~45-50 ms; see `wall_ms` in `bench_pillow.csv`), so the total ratio favours Pillow. Peak RSS = the worker's `VmHWM`, which includes the Python
  interpreter itself (~25 MB baseline).

`scripts/bench_table.py` joins the two (`bench_table.md`); ratio = Blood / Pillow.

## Encoder settings

- Pillow: PNG defaults, i.e. zlib `compress_level=6`, default strategy, `optimize=False`. Pillow's
  encoder picks a filter per row (adaptive) for 8-bit RGB/RGBA.
- Blood (`pkg/image` `png.encode`): no compression-level setting. It writes RGB8 when every pixel
  is opaque, else RGBA8. It picks a filter per row with a heuristic, uses a streaming path for
  photo-like images, and compresses with its own deflate (`std.compress.deflate`) into one IDAT.
- Output sizes (`out_bytes` in the CSVs) are comparable. Blood/Pillow is 0.93-1.08 for every
  case except `ui_tab_picker.png` x4/x5 (1.30, 1.31), so Blood's faster encode is not paid for
  with much larger files.

## Image set and factors

| image | size | MP | type | why |
| --- | --- | --- | --- | --- |
| `testdata/real/icon_favicon16.png` | 16x16 | 0.0003 | RGBA, soft alpha | tiny icon: process and fixed costs |
| `testdata/real/ui_tab_picker.png` | 844x390 | 0.33 | RGB | screenshot |
| `testdata/real/diagram_sequence_dark.png` | 1568x1434 | 2.25 | RGB | ~2 MP diagram |
| `testdata/real/big/oversize_c4_components.png` | 2970x5856 | 17.4 | RGB | big image, downscale only |

Factors 2, 4, 5, -2, -4, -5 for every image. The big image's upscales (x2 and up) would exceed the
64 Mi output pixel limit (`image.MAX_RASTER_PIXELS`). The tool refuses them, so the harness skips
them. 21 cases in all.

## Micro-benchmarks

`blood bench` (`src/bench.blood`, results in `bench_micro.md`): synthetic in-memory inputs, decode,
resample and encode timed separately, one benchmark per process, the `blood bench` default sampling.

## Not done

- Multi-threaded resampling. Resample is about 1.9-2.7x faster than Pillow's single-threaded resize on the
  non-trivial images (ratio 0.37-0.52 in the final run),
  and on upscales the PNG encoder (`pkg/image`) is the largest stage. A parallel path would need
  each worker to recompute the horizontal rows at its band edges, plus a deterministic merge. That
  is more code than the remaining gain justifies, so it was skipped and the comparison stays
  1 thread vs 1 thread.
- Hardware counters: `perf` is not installed, so `blood profile` reports `n/a` for counters and
  cannot sample (`--sample`/`--lines`). Hot spots were found with sub-stage micro-benchmarks and
  `blood profile --fn NAME --asm`.

## Final run

The committed `bench_blood*`, `bench_pillow*` and `bench_table.md` come from a rerun on 24 Dec 2026, 02:31, of a release
build of master `2a23dd2` (`src/` last changed in `a74080a`, after all I/O review fixes). Same scripts, images,
factors and run count as above. The two harnesses ran one after the other, with the 1-minute load average about 1.1
during both and about 12.9 GB free. The earlier run (`85db444`) agreed within a few percent.
