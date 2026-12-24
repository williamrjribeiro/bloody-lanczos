#!/bin/sh
# Wrapper so the Pillow mock can be passed to the harness as BIN. Test use only.
exec python3 "$(dirname "$(readlink -f "$0")")/mock_tool.py" "$@"
