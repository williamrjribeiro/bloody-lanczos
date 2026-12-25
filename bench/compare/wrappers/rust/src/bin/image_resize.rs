//! image 0.25.10 wrapper: image::imageops::resize with FilterType::Lanczos3.
//!
//! The image crate's sample.rs resize loops are single-threaded (even though the
//! crate can be built with rayon for other operations; this build uses
//! default-features=false, features=["png"]). It filters the four RGBA channels
//! independently without premultiplying alpha; its documentation says the caller
//! must premultiply if they want alpha-correct filtering. PNG I/O uses the same
//! image/png crates as the other Rust wrappers.

use resize_wrappers::run_with;

fn main() {
    if let Err(e) = run_with(|src, out_w, out_h| {
        image::imageops::resize(
            src,
            out_w,
            out_h,
            image::imageops::FilterType::Lanczos3,
        )
    }) {
        eprintln!("image_resize: {e}");
        std::process::exit(1);
    }
}
