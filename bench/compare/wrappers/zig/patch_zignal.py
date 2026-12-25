#!/usr/bin/env python3
"""Make a temporary Zig 0.17.1-compatible copy of zignal 0.9.1 for the wrapper.

zignal 0.9.1 targets an earlier Zig std API.  The benchmark does not vendor zignal;
run_compare.py copies ZIGNAL_SRC into its build directory and applies these small
compatibility edits (no algorithmic changes):

  * `src/image/metrics.zig`: the old `**` array-repetition operator in one test.
  * `src/meta.zig` + `std.meta.fields(T)` uses: replace the removed helper by a
    tiny `fieldsOf(T)` built from `@typeInfo(T).@\"struct\".field_names/field_types`.
  * `src/color.zig`: `Type.Struct.fields` -> `Type.Struct.field_types`.
  * `src/compression/deflate.zig`: drop the debug-only `std.process.getEnvVarOwned`
    dump hook (removed from std.process in Zig 0.17).

usage: patch_zignal.py SRC_DIR DST_DIR
"""
import os
import re
import shutil
import sys
from pathlib import Path


FIELDS_HELPER = '''

/// Zig 0.17 compatibility: old `std.meta.fields(T)` was removed.
pub const Field = struct {
    name: [:0]const u8,
    type: type,
};

pub fn fieldsOf(comptime T: type) [@typeInfo(T).@"struct".field_names.len]Field {
    const info = @typeInfo(T).@"struct";
    var out: [info.field_names.len]Field = undefined;
    inline for (info.field_names, info.field_types, 0..) |n, t, i| {
        out[i] = .{ .name = n, .type = t };
    }
    return out;
}
'''


def patch_metrics(root: Path) -> None:
    p = root / "src" / "image" / "metrics.zig"
    s = p.read_text()
    old = (
        "    var a_data: [width * height]Pixel = [_]Pixel{.{ .r = 0, .g = 0, .b = 0 }} ** (width * height);\n"
        "    var b_data: [width * height]Pixel = [_]Pixel{.{ .r = 0, .g = 0, .b = 0 }} ** (width * height);\n"
    )
    if old in s:
        new = (
            "    var a_data: [width * height]Pixel = undefined;\n"
            "    var b_data: [width * height]Pixel = undefined;\n"
            "    @memset(&a_data, Pixel{ .r = 0, .g = 0, .b = 0 });\n"
            "    @memset(&b_data, Pixel{ .r = 0, .g = 0, .b = 0 });\n"
        )
        p.write_text(s.replace(old, new))
    elif "var a_data: [width * height]Pixel = undefined;" not in s:
        raise RuntimeError(f"unexpected metrics.zig contents in {p}")


def patch_meta(root: Path) -> None:
    p = root / "src" / "meta.zig"
    s = p.read_text()
    if "pub fn fieldsOf(" not in s:
        if not s.endswith("\n"):
            s += "\n"
        p.write_text(s + FIELDS_HELPER)


def patch_meta_fields(root: Path) -> None:
    for p in sorted((root / "src").rglob("*.zig")):
        s = p.read_text()
        if "std.meta.fields(" not in s:
            continue
        if not re.search(r"(?m)^const meta\s*=\s*@import\([^)]*\);", s):
            rel = os.path.relpath(root / "src" / "meta.zig", p.parent).replace(os.sep, "/")
            imp = f'const meta = @import("{rel}");\n'
            marker = 'const std = @import("std");\n'
            if marker in s:
                s = s.replace(marker, marker + imp, 1)
            else:
                s = imp + s
        s = s.replace("std.meta.fields(", "meta.fieldsOf(")
        p.write_text(s)


def patch_color(root: Path) -> None:
    p = root / "src" / "color.zig"
    s = p.read_text()
    s2 = s.replace("info.fields[0].type", "info.field_types[0]")
    if s2 != s:
        p.write_text(s2)
    elif "info.field_types[0]" not in s:
        raise RuntimeError(f"unexpected color.zig contents in {p}")


def patch_deflate(root: Path) -> None:
    p = root / "src" / "compression" / "deflate.zig"
    s = p.read_text()
    old = (
        "        // Optional header dump for debugging: set env var ZIGNAL_DUMP_DEFLATE_HEADER\n"
        "        var dump = false;\n"
        "        if (std.process.getEnvVarOwned(self.gpa, \"ZIGNAL_DUMP_DEFLATE_HEADER\")) |val| {\n"
        "            dump = val.len > 0;\n"
        "            self.gpa.free(val);\n"
        "        } else |_| {}\n"
    )
    if old in s:
        new = (
            "        // Optional header dump disabled (Zig 0.17 compatibility).\n"
            "        const dump = false;\n"
        )
        p.write_text(s.replace(old, new))
    elif "Optional header dump disabled (Zig 0.17 compatibility)." not in s:
        raise RuntimeError(f"unexpected deflate.zig contents in {p}")


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    src = Path(sys.argv[1]).resolve()
    dst = Path(sys.argv[2]).resolve()
    if not (src / "src" / "root.zig").is_file():
        print(f"error: {src} does not look like zignal (missing src/root.zig)", file=sys.stderr)
        return 1
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns(".git"))
    patch_metrics(dst)
    patch_meta(dst)
    patch_meta_fields(dst)
    patch_color(dst)
    patch_deflate(dst)
    print(f"patched zignal copy: {dst}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
