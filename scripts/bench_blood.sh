#!/bin/sh
# Benchmark the Blood binary (wall time, peak RSS, stage times). See bench_blood.py --help.
# usage: bench_blood.sh BIN [--runs N] [--factors=2,-2] [--no-profile] IMAGE...
exec python3 "$(dirname "$(readlink -f "$0")")/bench_blood.py" "$@"
