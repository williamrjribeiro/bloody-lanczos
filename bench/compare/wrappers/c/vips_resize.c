/* C wrapper around libvips 8.19.0 for the comparison benchmark.
 *
 * CLI: vips_resize INPUT.png FACTOR OUTPUT.png
 * FACTOR is one of 2 3 4 5 -2 -3 -4 -5, with the same output-size rule as
 * blood_lanczos. The image is loaded with libvips' PNG loader (libpng), resized
 * with vips_resize(..., kernel=VIPS_KERNEL_LANCZOS3), and saved with
 * vips_pngsave at compression level 6 and filter=none (libvips defaults).
 *
 * libvips' resize/reduce operations do NOT premultiply alpha; RGBA straight
 * channels are filtered independently (see libvips resize.c docs). Colour
 * values are stored sRGB values; no colour-space conversion is applied.
 * Threading is controlled by libvips' VIPS_CONCURRENCY environment variable.
 *
 * Only the minimal ABI declarations are used here so the wrapper builds with a
 * C compiler and libvips shared library without needing GLib headers at build
 * time. The enum values below are from libvips 8.19's resample.h/foreign.h.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct _VipsImage VipsImage;

extern int vips_init(const char *argv0);
extern void vips_shutdown(void);
extern void vips_error_exit(const char *fmt, ...) __attribute__((noreturn));
extern VipsImage *vips_image_new_from_file(const char *name, ...);
extern int vips_image_get_width(const VipsImage *image);
extern int vips_image_get_height(const VipsImage *image);
extern int vips_resize(VipsImage *in, VipsImage **out, double scale, ...);
extern int vips_pngsave(VipsImage *in, const char *filename, ...);

#define VIPS_KERNEL_LANCZOS3 5
#define VIPS_FOREIGN_PNG_FILTER_NONE 0x08

static int parse_factor(const char *text, int *up, int *k) {
    if (strcmp(text, "2") == 0) { *up = 1; *k = 2; return 0; }
    if (strcmp(text, "3") == 0) { *up = 1; *k = 3; return 0; }
    if (strcmp(text, "4") == 0) { *up = 1; *k = 4; return 0; }
    if (strcmp(text, "5") == 0) { *up = 1; *k = 5; return 0; }
    if (strcmp(text, "-2") == 0) { *up = 0; *k = 2; return 0; }
    if (strcmp(text, "-3") == 0) { *up = 0; *k = 3; return 0; }
    if (strcmp(text, "-4") == 0) { *up = 0; *k = 4; return 0; }
    if (strcmp(text, "-5") == 0) { *up = 0; *k = 5; return 0; }
    return -1;
}

static long long scaled_dim(int n, int up, int k) {
    if (up) return (long long)n * k;
    long long v = (2LL * n + k) / (2LL * k);
    return v < 1 ? 1 : v;
}

int main(int argc, char **argv) {
    if (argc != 4) {
        fprintf(stderr, "usage: %s INPUT.png FACTOR OUTPUT.png\n", argv[0]);
        return 2;
    }
    int up = 0, k = 0;
    if (parse_factor(argv[2], &up, &k) != 0) {
        fprintf(stderr, "%s: invalid factor '%s'\n", argv[0], argv[2]);
        return 2;
    }
    if (vips_init(argv[0]) != 0) {
        fprintf(stderr, "%s: vips_init failed\n", argv[0]);
        return 1;
    }

    VipsImage *in = vips_image_new_from_file(argv[1], NULL);
    if (!in) vips_error_exit("load failed: %s", argv[1]);
    int in_w = vips_image_get_width(in);
    int in_h = vips_image_get_height(in);
    long long out_w = scaled_dim(in_w, up, k);
    long long out_h = scaled_dim(in_h, up, k);
    double hscale = (double)out_w / (double)in_w;
    double vscale = (double)out_h / (double)in_h;

    VipsImage *out = NULL;
    if (vips_resize(in, &out, hscale, "vscale", vscale,
                    "kernel", VIPS_KERNEL_LANCZOS3, NULL)) {
        vips_error_exit("vips_resize failed");
    }
    if (vips_pngsave(out, argv[3], "compression", 6,
                     "filter", VIPS_FOREIGN_PNG_FILTER_NONE, NULL)) {
        vips_error_exit("vips_pngsave failed");
    }
    vips_shutdown();
    return 0;
}
