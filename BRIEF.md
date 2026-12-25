# brief: Lanczos3 PNG resizer in Blood

William's request (24 Dec 2026): "Can you write an png image resizer tool that supports only Lanczos3 algorithm.
The tool accepts only two argument : the image full path, and one of [2,3,4,5,-2,-3,-4,-5] used for the scaling factor.
Negative is for downscaling. It saves next to the original source image. Find an open source and reputable
implementation and write a new version in idiomatic blood lang. then grab some images, probably there's a bunch lying
around your computer from my other coding projects, to run the app for testing for correctness and then performance
benchmarks. Use T3 Code for this and have an agent orchestrators command a fleet of sub-agents for the implementation.
No need for a GitHub repo for now. Just git, no signed commits, no PRs needed."

## Your role (lead / orchestrator)
You orchestrate. Write a short plan (PLAN.md), split the work into pieces, give sub-agents separate pieces, review and
integrate what they return, and commit in sensible steps. Sub-agents can be Claude Code's own sub-agents or separate T3
threads in git worktrees, whichever works for you. A natural split: reference study, PNG input/output, resampling core,
command line, correctness tests, benchmarks, independent code review. Keep at most about 4 sub-agents running at once:
this machine has 8 cores, 16 GB RAM and no swap, and is shared with other work. Avoid several heavy release builds in
parallel. You may use a cheaper Claude model (e.g. Sonnet) for well-specified sub-tasks. Claude models only through
Claude Code. Every agent that writes Blood must read the Blood skill first (see AGENTS.md).

At the start of your work, record in your notes (and later in the README): whether `blood` is on PATH in your shell
(otherwise note where the `blood` binary lives), and which model you are running as (the default is labelled Opus 5.5).

## Behaviour of the tool
- Exactly two arguments: an ABSOLUTE path to a PNG, and one of 2, 3, 4, 5, -2, -3, -4, -5. Anything else (wrong argument
  count, relative path, 1, 0, 6, -1, missing file, not a PNG, corrupt PNG) gives a clear message on stderr, a non-zero
  exit code, and no partial output file.
- 2 doubles width and height; -2 halves them; etc. When a size doesn't divide evenly, use a documented rounding rule,
  with a minimum output size of 1 pixel.
- Lanczos3 only, with the kernel widened when downscaling so it filters (anti-aliases) properly.
- Output goes in the source image's folder. Naming: `photo.png` becomes `photo_x2.png` for factor 2 and
  `photo_div2.png` for factor -2 (similarly _x3, _div5, ...). The source is never modified. Re-running may replace the
  tool's own earlier output, written safely through a temporary file and rename.
- Transparent images must not get dark or coloured fringes: handle alpha correctly (premultiplied alpha).
- Decide and document what happens with greyscale, palette, 16-bit and interlaced PNGs, and with metadata such as colour
  profiles. Support as many as is reasonable; reject the rest clearly rather than producing a wrong image.

## Implementation
- Choose a reputable open source implementation as the reference and read its actual source. Record the project,
  version or commit, file(s) and licence in the README, and follow the licence's attribution terms. Pillow's
  `src/libImaging/Resample.c` is a good suggestion, because Pillow (13.0.0 is installed for python3 here) can also serve
  as the comparison in tests, but you may choose a better one.
- The resampler must be a NEW implementation in idiomatic Blood: not a line-by-line port, not a binding to a C library,
  and not a call to a resize/resample function in Blood's own packages (`pkg/image` has `image.resample`,
  `image.resize` etc.; do not use them for the resizing). Using `pkg/image` for reading and writing PNG is fine if it
  works well; say in the README what you used.
- Follow the skill's idioms, including `needs`/`fails`, tests with fakes where useful, and clean `blood check` and
  `blood lint`.

## Test images
Look in William's other coding projects on the machine (e.g. open-guitar-tabs, scotty, glycerine, amor-de-ganga,
chart-mockups, ogt-xa3.1-shots, solid2-shots, chord-keyframes, tutorial-visual-breakdown, glycerine-player*.png) for a
varied set: small icons, screenshots, large images, transparent ones, greyscale or palette if any exist. COPY them into
the project (e.g. testdata/real/) and work only on the copies. Never run the tool on originals, because it saves beside
its input. Skip personal material (Documents, condo, xlsx, job or finance folders, kids/family material) and anything
showing private data. Keep big images out of git with .gitignore. Generate synthetic images for formats and edge cases
real ones don't cover (palette, greyscale, 16-bit, interlaced, alpha edges, 1px images...), and label them as synthetic.

## Definition of done
1. `blood check`, `blood lint`, `blood test` and a release build all pass from a clean checkout.
2. All eight factors run on the real image set with correct sizes, and the outputs open in an independent decoder
   (e.g. Pillow).
3. Pixels are compared with the reference implementation's Lanczos3 output, reporting the largest and mean difference
   per image and factor. Set the tolerance in writing BEFORE looking at results, and explain any mismatch. Don't loosen
   the tolerance just to pass.
4. Invalid input cases are tested, and source files are confirmed unchanged by checksum.
5. Performance: a release build across several image sizes and factors, with run time and peak memory, compared with
   the reference on the same machine, several runs each, method written down. Separate PNG decode/encode time from
   resampling where possible. `blood profile --bin PATH -- ARGS...` reports wall time and memory; `blood bench` times
   functions (`pub fn bench_*(mut b: std.perf.Bencher) -> u64`); hyperfine is not installed and must not be installed.
   If there's an obvious bottleneck, fix it and show before and after. State threads and versions used so the
   comparison is fair.
6. README with usage, reference and licence, design decisions, correctness results and benchmark results. Work
   committed, unsigned, with a clean tree. No remote.

When you believe everything is done, end your turn with a final report: what each sub-agent did, the reference and
licence, correctness numbers, benchmark table, supported/unsupported PNG types, known limits, binary path and run
command, and the paths of two or three good before/after example images with nothing private. The supervisor will then
verify independently from a fresh clone and may send problems back.
