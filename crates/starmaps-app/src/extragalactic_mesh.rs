//! Verified, registered photo-driven galaxy surfaces. Depth is illustrative.
use anyhow::{Result, ensure};
use flate2::read::GzDecoder;
use serde::{Deserialize, Serialize};
use std::{
    fs,
    io::Read,
    path::{Component, Path, PathBuf},
};

#[derive(Clone, Debug, Default, Deserialize, Serialize)]
pub struct Asset {
    pub path: String,
    pub sha256: String,
    pub segments: Option<u32>,
    pub vertices: Option<u32>,
}
#[derive(Clone, Debug, Default, Deserialize, Serialize)]
pub struct TextureAsset {
    pub path: String,
    pub sha256: String,
    pub width: u32,
    pub height: u32,
    pub rgb_path: String,
    pub rgb_sha256: String,
}
#[derive(Clone, Debug, Default, Deserialize, Serialize)]
pub struct Specification {
    pub version: u32,
    pub method: String,
    pub source_observation_id: String,
    pub source_image_sha256: String,
    pub texture: TextureAsset,
    pub preview: Asset,
    pub detail: Asset,
    pub layers: u32,
    pub credit: String,
    pub license_url: String,
    pub license_label: String,
    pub processing: String,
    pub assumptions: String,
}
#[derive(Clone, Debug)]
pub struct Grid {
    pub segments: usize,
    pub positions: Vec<[f64; 3]>,
    pub thickness: Vec<f64>,
}
impl Grid {
    pub fn from_bytes(bytes: &[u8]) -> Result<Self> {
        ensure!(bytes.len() <= 2 * 1024 * 1024, "Model grid too large");
        let mut decoded = Vec::new();
        GzDecoder::new(bytes)
            .take((20 + 129 * 129 * 8 + 1) as u64)
            .read_to_end(&mut decoded)?;
        ensure!(
            decoded.len() >= 20 && &decoded[..8] == b"GMSH2\0\0\0",
            "Invalid model grid header"
        );
        let segments = u32::from_le_bytes(decoded[8..12].try_into()?) as usize;
        let count = u32::from_le_bytes(decoded[12..16].try_into()?) as usize;
        let bound = f32::from_le_bytes(decoded[16..20].try_into()?) as f64;
        ensure!(
            (4..=128).contains(&segments) && count == (segments + 1) * (segments + 1),
            "Invalid model grid dimensions"
        );
        ensure!(
            bound.is_finite() && bound > 0. && bound < 128. && decoded.len() == 20 + count * 8,
            "Invalid model extent or payload"
        );
        let mut positions = Vec::with_capacity(count);
        let mut thickness = Vec::with_capacity(count);
        for value in decoded[20..].chunks_exact(8) {
            positions.push(std::array::from_fn(|k| {
                i16::from_le_bytes([value[k * 2], value[k * 2 + 1]]) as f64 / 32767. * bound
            }));
            let height = i16::from_le_bytes([value[6], value[7]]) as f64 / 32767. * bound;
            ensure!((0. ..=2.).contains(&height), "Invalid model thickness");
            thickness.push(height);
        }
        Ok(Self {
            segments,
            positions,
            thickness,
        })
    }
}
pub struct Guide {
    pub spec: Specification,
    pub preview: Grid,
    pub preview_rgba: Vec<u8>,
}
pub struct Prepared {
    pub grid: Grid,
    pub rgba: Vec<u8>,
    pub size: [usize; 2],
}

pub fn model_path(root: &Path, relative: &str) -> Result<PathBuf> {
    let path = Path::new(relative);
    ensure!(
        path.starts_with("models")
            && path.components().all(|c| matches!(c, Component::Normal(_)))
            && path.extension().is_some_and(|e| e == "png" || e == "gmesh"),
        "Unsafe model asset path"
    );
    let canonical = root.join(path).canonicalize()?;
    ensure!(
        canonical.starts_with(root.join("models").canonicalize()?),
        "Model asset escaped collection"
    );
    Ok(canonical)
}
fn checked(root: &Path, asset: &Asset) -> Result<Vec<u8>> {
    let path = model_path(root, &asset.path)?;
    ensure!(
        fs::metadata(&path)?.len() <= 3 * 1024 * 1024,
        "Model asset exceeds cap"
    );
    let bytes = fs::read(path)?;
    ensure!(
        crate::extragalactic::hash(&bytes) == asset.sha256,
        "Model asset checksum mismatch"
    );
    Ok(bytes)
}
fn texture(root: &Path, spec: &Specification, size: Option<u32>) -> Result<Prepared> {
    let t = &spec.texture;
    ensure!(
        (1..=1024).contains(&t.width) && (1..=1024).contains(&t.height),
        "Model texture too large"
    );
    let alpha = checked(
        root,
        &Asset {
            path: t.path.clone(),
            sha256: t.sha256.clone(),
            ..Default::default()
        },
    )?;
    let alpha = image::load_from_memory_with_format(&alpha, image::ImageFormat::Png)?.into_luma8();
    ensure!(
        (alpha.width(), alpha.height()) == (t.width, t.height),
        "Model mask dimensions mismatch"
    );
    let path = crate::extragalactic::image_path(root, &t.rgb_path)?;
    ensure!(
        fs::metadata(&path)?.len() <= 4 * 1024 * 1024,
        "Model source JPEG exceeds cap"
    );
    let bytes = fs::read(path)?;
    ensure!(
        crate::extragalactic::hash(&bytes) == t.rgb_sha256
            && t.rgb_sha256 == spec.source_image_sha256,
        "Model source JPEG checksum mismatch"
    );
    let mut rgba = image::load_from_memory_with_format(&bytes, image::ImageFormat::Jpeg)?
        .resize_exact(t.width, t.height, image::imageops::FilterType::Lanczos3)
        .into_rgba8();
    for (pixel, mask) in rgba.pixels_mut().zip(alpha.pixels()) {
        pixel.0[3] = mask.0[0];
    }
    let rgba = if let Some(size) = size {
        image::imageops::resize(&rgba, size, size, image::imageops::FilterType::Triangle)
    } else {
        rgba
    };
    let grid = Grid::from_bytes(&checked(
        root,
        if size.is_some() {
            &spec.preview
        } else {
            &spec.detail
        },
    )?)?;
    let dimensions = [rgba.width() as usize, rgba.height() as usize];
    Ok(Prepared {
        grid,
        rgba: rgba.into_raw(),
        size: dimensions,
    })
}
pub fn load(root: &Path, spec: &Specification) -> Result<Guide> {
    ensure!(
        spec.version == 2 && spec.layers == 3 && spec.method == "image-mesh-v2",
        "Unsupported image model"
    );
    ensure!(
        !spec.credit.is_empty() && !spec.license_url.is_empty(),
        "Model attribution missing"
    );
    checked(root, &spec.detail)?;
    let prepared = texture(root, spec, Some(crate::extragalactic::THUMB_SIZE))?;
    Ok(Guide {
        spec: spec.clone(),
        preview: prepared.grid,
        preview_rgba: prepared.rgba,
    })
}
pub fn detail(root: &Path, spec: &Specification) -> Result<Prepared> {
    texture(root, spec, None)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn malformed_or_oversized_meshes_fail_closed() {
        assert!(Grid::from_bytes(&[0; 24]).is_err());
        assert!(Grid::from_bytes(&vec![0; 2 * 1024 * 1024 + 1]).is_err());
        assert!(model_path(Path::new("."), "models/../../Cargo.toml").is_err());
    }
}
