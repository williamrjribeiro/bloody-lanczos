#!/bin/sh
# Invalid-input, no-partial-output and source-unchanged checks. See invalid_inputs.py --help.
# usage: invalid_inputs.sh BIN
exec python3 "$(dirname "$(readlink -f "$0")")/invalid_inputs.py" "$@"
