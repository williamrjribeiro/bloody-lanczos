const std = @import("std");

// Build the Zig/zignal wrapper against a zignal source tree supplied at build time:
//   zig build --release=fast -Dzignal-src=/path/to/zignal-src --prefix /tmp/out
// or set the ZIGNAL_SRC environment variable. Use patch_zignal.py first when the
// source is the unmodified zignal 0.9.1 release and Zig is 0.17.1 or newer.
pub fn build(b: *std.Build) void {
    const target = b.standardTargetOptions(.{});
    const optimize = b.standardOptimizeOption(.{ .preferred_optimize_mode = .fast });

    const zignal_src = b.option(
        []const u8,
        "zignal-src",
        "Path to the zignal source root (the directory containing src/root.zig)",
    ) orelse b.graph.environ_map.get("ZIGNAL_SRC") orelse @panic(
        "pass -Dzignal-src=DIR or set ZIGNAL_SRC to the zignal source root",
    );

    const zignal_root = b.pathJoin(&.{ zignal_src, "src", "root.zig" });
    const zignal_mod = b.createModule(.{
        .root_source_file = .{ .cwd_relative = zignal_root },
        .target = target,
        .optimize = optimize,
    });

    const exe = b.addExecutable(.{
        .name = "zignal_resize",
        .root_module = b.createModule(.{
            .root_source_file = b.path("src/main.zig"),
            .target = target,
            .optimize = optimize,
            .imports = &.{
                .{ .name = "zignal", .module = zignal_mod },
            },
        }),
    });
    b.installArtifact(exe);
}
