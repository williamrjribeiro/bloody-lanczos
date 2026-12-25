//! fast_image_resize 6.2.0 wrapper: Resizer + Convolution(FilterType::Lanczos3).
//!
//! Threads: built with the `rayon` feature. Resizing uses rayon's global pool,
//! so RAYON_NUM_THREADS=1 or 8 controls the resampler threads. PNG decode and
//! encode (image/png crates) are single-threaded. Alpha: ResizeOptions defaults
//! to mul_div_alpha=true, so RGBA is premultiplied before and unpremultiplied
//! after filtering.

use image::RgbaImage;
use resize_wrappers::run_with;

fn main() {
    if let Err(e) = run_with(|src, out_w, out_h| {
        use fast_image_resize as fir;

        let (w, h) = src.dimensions();
        let src_img = fir::images::Image::from_vec_u8(
            w,
            h,
            src.as_raw().clone(),
            fir::PixelType::U8x4,
        )
        .expect("source image");
        let mut dst_img = fir::images::Image::new(out_w, out_h, fir::PixelType::U8x4);
        let mut resizer = fir::Resizer::new();
        let options = fir::ResizeOptions::new().resize_alg(fir::ResizeAlg::Convolution(
            fir::FilterType::Lanczos3,
        ));
        resizer
            .resize(&src_img, &mut dst_img, &options)
            .expect("fast_image_resize failed");
        RgbaImage::from_raw(out_w, out_h, dst_img.into_vec()).expect("output buffer")
    }) {
        eprintln!("fir_resize: {e}");
        std::process::exit(1);
    }
}
