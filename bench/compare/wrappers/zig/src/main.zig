//! zignal 0.9.1 wrapper: Image(Rgba).resize(..., .lanczos).
//!
//! CLI: zignal_resize INPUT.png FACTOR OUTPUT.png
//! Zignal's resize is single-threaded. Its `.lanczos` path is a 2D 6x6
//! interpolation with f32 weights, no premultiplied alpha, and straight (stored)
//! RGBA values. PNG decoding/encoding uses zignal's own pure-Zig png + deflate
//! code (adaptive row filtering, level 6, default strategy). The wrapper zeroes
//! the destination first because zignal's generic Lanczos path leaves pixels
//! whose 6x6 window crosses the image border untouched (interpolate returns null).

const std = @import("std");
const zignal = @import("zignal");

const Image = zignal.Image;
const Rgb = zignal.Rgb(u8);
const Rgba = zignal.Rgba(u8);

fn outputDim(n: usize, factor: i32) !usize {
    if (factor > 0) return std.math.mul(usize, n, @intCast(factor));
    const k: usize = @intCast(-factor);
    return @max(1, (2 * n + k) / (2 * k));
}

pub fn main(init: std.process.Init) !void {
    const io = init.io;
    const gpa = init.gpa;

    var args = try init.minimal.args.iterateAllocator(gpa);
    defer args.deinit();
    _ = args.skip();
    const input = args.next() orelse return error.Usage;
    const factor_text = args.next() orelse return error.Usage;
    const output = args.next() orelse return error.Usage;
    if (args.next() != null) return error.Usage;

    const factor: i32 = std.fmt.parseInt(i32, factor_text, 10) catch return error.BadFactor;
    if (factor < -5 or factor > 5 or factor == 0 or factor == 1 or factor == -1) {
        return error.BadFactor;
    }

    const bytes = try std.Io.Dir.cwd().readFileAlloc(
        io,
        input,
        gpa,
        .limited(512 * 1024 * 1024),
    );
    defer gpa.free(bytes);

    var src: Image(Rgba) = try zignal.png.loadFromBytes(Rgba, gpa, bytes, .{});
    defer src.deinit(gpa);

    var had_alpha = false;
    for (src.data) |px| {
        if (px.a != 255) {
            had_alpha = true;
            break;
        }
    }

    const out_rows = try outputDim(src.rows, factor);
    const out_cols = try outputDim(src.cols, factor);
    var dst: Image(Rgba) = try .init(gpa, out_rows, out_cols);
    defer dst.deinit(gpa);
    @memset(dst.data, Rgba{ .r = 0, .g = 0, .b = 0, .a = 0 });

    try src.resize(gpa, dst, .lanczos);

    const options: zignal.png.EncodeOptions = .{
        .filter_mode = .adaptive,
        .compression_level = .level_6,
        .compression_strategy = .default,
    };

    if (had_alpha) {
        const encoded = try zignal.png.encode(Rgba, gpa, dst, options);
        defer gpa.free(encoded);
        try std.Io.Dir.cwd().writeFile(io, .{ .sub_path = output, .data = encoded });
    } else {
        var rgb: Image(Rgb) = try dst.convert(Rgb, gpa);
        defer rgb.deinit(gpa);
        const encoded = try zignal.png.encode(Rgb, gpa, rgb, options);
        defer gpa.free(encoded);
        try std.Io.Dir.cwd().writeFile(io, .{ .sub_path = output, .data = encoded });
    }
}
