//! Shared PNG I/O and output-size rule for the Rust comparison wrappers.
//!
//! Every wrapper has the CLI `<wrapper> INPUT.png FACTOR OUTPUT.png` and does the
//! whole job in one process: read PNG, decode, resize with Lanczos3, encode PNG,
//! write OUTPUT.png. The output-size rule is the same as `blood_lanczos`
//! (`src/cli.blood`): k>0 gives n*k; -k gives max(1, floor((2n+k)/(2k))).

use std::fs::File;
use std::io::BufWriter;
use std::path::Path;

use image::codecs::png::{CompressionType, FilterType as PngFilterType, PngEncoder};
use image::{ExtendedColorType, ImageEncoder, RgbaImage};

pub fn parse_args() -> Result<(String, String, String), String> {
    let args: Vec<String> = std::env::args().collect();
    if args.len() != 4 {
        return Err(format!("usage: {} INPUT.png FACTOR OUTPUT.png", args[0]));
    }
    Ok((args[1].clone(), args[2].clone(), args[3].clone()))
}

pub fn output_dims(w: u32, h: u32, factor: &str) -> Result<(u32, u32), String> {
    let k: i32 = match factor {
        "2" => 2,
        "3" => 3,
        "4" => 4,
        "5" => 5,
        "-2" => -2,
        "-3" => -3,
        "-4" => -4,
        "-5" => -5,
        _ => return Err(format!("invalid factor '{factor}'")),
    };
    let k_abs = k.unsigned_abs() as u64;
    if k > 0 {
        let ow = (w as u64)
            .checked_mul(k_abs)
            .and_then(|v| u32::try_from(v).ok())
            .ok_or_else(|| "output width overflow".to_string())?;
        let oh = (h as u64)
            .checked_mul(k_abs)
            .and_then(|v| u32::try_from(v).ok())
            .ok_or_else(|| "output height overflow".to_string())?;
        Ok((ow, oh))
    } else {
        let down = |n: u32| -> u32 {
            let n = n as u64;
            (((2 * n + k_abs) / (2 * k_abs)).max(1)) as u32
        };
        Ok((down(w), down(h)))
    }
}

pub struct DecodedPng {
    pub rgba: RgbaImage,
    /// True when the source PNG had an alpha channel (so the output is RGBA).
    /// RGB sources are encoded as RGB, matching `blood_lanczos`.
    pub had_alpha: bool,
}

pub fn read_png(path: &str) -> Result<DecodedPng, String> {
    let reader = image::ImageReader::open(path)
        .map_err(|e| format!("open {path}: {e}"))?
        .with_guessed_format()
        .map_err(|e| format!("guess format {path}: {e}"))?;
    let img = reader.decode().map_err(|e| format!("decode {path}: {e}"))?;
    let had_alpha = img.color().has_alpha();
    Ok(DecodedPng {
        rgba: img.to_rgba8(),
        had_alpha,
    })
}

/// Encode with the `image` crate's PNG encoder: flate2/miniz_oxide DEFLATE level 6,
/// adaptive per-row PNG filtering. Writes RGB8 when the source had no alpha, RGBA8
/// otherwise.
pub fn write_png(path: &str, rgba: &RgbaImage, had_alpha: bool) -> Result<(), String> {
    let (w, h) = rgba.dimensions();
    let file = File::create(path).map_err(|e| format!("create {path}: {e}"))?;
    let writer = BufWriter::new(file);
    let encoder = PngEncoder::new_with_quality(
        writer,
        CompressionType::Level(6),
        PngFilterType::Adaptive,
    );
    if had_alpha {
        encoder
            .write_image(rgba.as_raw(), w, h, ExtendedColorType::Rgba8)
            .map_err(|e| format!("encode {path}: {e}"))
    } else {
        let mut rgb = Vec::with_capacity(w as usize * h as usize * 3);
        for p in rgba.pixels() {
            rgb.extend_from_slice(&p.0[..3]);
        }
        encoder
            .write_image(&rgb, w, h, ExtendedColorType::Rgb8)
            .map_err(|e| format!("encode {path}: {e}"))
    }
}

pub fn run_with<R>(resize: R) -> Result<(), String>
where
    R: FnOnce(&RgbaImage, u32, u32) -> RgbaImage,
{
    let (input, factor, output) = parse_args()?;
    let decoded = read_png(&input)?;
    let (w, h) = decoded.rgba.dimensions();
    let (ow, oh) = output_dims(w, h, &factor)?;
    let resized = resize(&decoded.rgba, ow, oh);
    write_png(&output, &resized, decoded.had_alpha)
}

/// Keep the path crate used in builds on all platforms.
#[allow(dead_code)]
fn _path_marker(p: &Path) -> bool {
    p.exists()
}
