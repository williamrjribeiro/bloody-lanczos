//! pic-scale 0.7.18 wrapper: Scaler::new(ResamplingFunction::Lanczos3).
//!
//! Threads: pic-scale's default features enable its `threading` feature (novtb
//! pool). The wrapper reads BENCH_THREADS (default 1): 1 -> ThreadingPolicy::Single,
//! n>1 -> ThreadingPolicy::Fixed(n). RGBA is resampled by
//! plan_rgba_resampling(..., premultiply_alpha=true), so alpha is premultiplied
//! before and unpremultiplied after. PNG decode/encode are single-threaded.

use image::RgbaImage;
use pic_scale::{
    ImageSize, ImageStore, ImageStoreMut, ResamplingFunction, Scaler,
    ThreadingPolicy,
};
use resize_wrappers::run_with;

fn main() {
    let threads: usize = std::env::var("BENCH_THREADS")
        .ok()
        .and_then(|s| s.parse().ok())
        .unwrap_or(1)
        .max(1);

    if let Err(e) = run_with(|src, out_w, out_h| {
        let (w, h) = src.dimensions();
        let mut scaler = Scaler::new(ResamplingFunction::Lanczos3);
        scaler.set_threading_policy(if threads <= 1 {
            ThreadingPolicy::Single
        } else {
            ThreadingPolicy::Fixed(threads)
        });
        let src_store =
            ImageStore::<u8, 4>::from_slice(src.as_raw(), w as usize, h as usize).expect("source");
        let mut dst_store = ImageStoreMut::<u8, 4>::alloc(out_w as usize, out_h as usize);
        let plan = scaler
            .plan_rgba_resampling(
                ImageSize::new(w as usize, h as usize),
                ImageSize::new(out_w as usize, out_h as usize),
                true,
            )
            .expect("plan");
        plan.resample(&src_store, &mut dst_store).expect("resample");
        RgbaImage::from_raw(out_w, out_h, dst_store.as_bytes().to_vec()).expect("output buffer")
    }) {
        eprintln!("picscale_resize: {e}");
        std::process::exit(1);
    }
}
