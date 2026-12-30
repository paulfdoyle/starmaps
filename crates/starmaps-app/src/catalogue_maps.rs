//! Verified full-population count images, independent of the interactive sample.
use anyhow::{Context, Result, ensure};
use serde::{Deserialize, Serialize};
use std::{
    collections::HashSet,
    fs,
    path::{Path, PathBuf},
};

pub fn default_cache() -> PathBuf {
    crate::repository().join("datasets/catalogue-maps/gaia-full-v1")
}
#[derive(Clone, Debug, Deserialize, Serialize)]
pub struct Frame {
    pub id: String,
    pub file: String,
    pub sha256: String,
    pub bytes: u64,
    pub width: usize,
    pub height: usize,
    pub bounds_kpc: [f64; 4],
    pub pixel_width_pc: f64,
    pub axis: usize,
    pub records_in_frame: u64,
    pub records_outside_frame: u64,
    pub maximum_pixel_count: u64,
}
#[derive(Debug, Deserialize, Serialize)]
pub struct Manifest {
    pub format: String,
    pub catalogue_id: String,
    pub parent_rows: u64,
    pub native_source_rows: u64,
    pub completed_utc: String,
    pub units: String,
    pub sun_kpc: [f64; 3],
    pub gc_kpc: [f64; 3],
    pub smoothing: bool,
    pub thinning: bool,
    pub weights: bool,
    pub selection: String,
    pub limits: String,
    pub source_report_sha256: String,
    pub source_verification_sha256: String,
    pub frames: Vec<Frame>,
}
pub struct Dataset {
    pub manifest: Manifest,
    pub counts: Vec<Vec<u64>>,
}
pub fn decode(bytes: &[u8], frame: &Frame, parent: u64) -> Result<Vec<u64>> {
    ensure!(
        frame.width > 0 && frame.height > 0 && frame.width <= 4096 && frame.height <= 4096,
        "Invalid map dimensions"
    );
    ensure!(
        bytes.len() == frame.width * frame.height * 8 && bytes.len() as u64 == frame.bytes,
        "Truncated/oversized count map"
    );
    let counts = bytes
        .chunks_exact(8)
        .map(|b| u64::from_le_bytes(b.try_into().unwrap()))
        .collect::<Vec<_>>();
    let sum = counts
        .iter()
        .try_fold(0_u64, |sum, n| sum.checked_add(*n))
        .context("Map count overflow")?;
    ensure!(
        sum == frame.records_in_frame
            && sum.checked_add(frame.records_outside_frame) == Some(parent),
        "Map parent accounting mismatch"
    );
    ensure!(
        counts.iter().copied().max() == Some(frame.maximum_pixel_count),
        "Map maximum mismatch"
    );
    if frame.id.starts_with("full_") {
        ensure!(frame.records_outside_frame == 0, "Full map loses sources");
    }
    let [x0, x1, y0, y1] = frame.bounds_kpc;
    ensure!(
        frame.bounds_kpc.iter().all(|n| n.is_finite())
            && x1 > x0
            && y1 > y0
            && (1..=2).contains(&frame.axis),
        "Invalid map coordinates"
    );
    ensure!(
        ((x1 - x0) * 1000. / frame.width as f64 - frame.pixel_width_pc).abs() < 1e-8
            && ((y1 - y0) * 1000. / frame.height as f64 - frame.pixel_width_pc).abs() < 1e-8,
        "Map pixel units mismatch"
    );
    Ok(counts)
}
pub fn load(cache: &Path) -> Result<Dataset> {
    let manifest: Manifest = serde_json::from_slice(&fs::read(cache.join("manifest.json"))?)?;
    ensure!(
        manifest.format == "starmaps.full-catalogue-maps.v1"
            && manifest.catalogue_id == "gaia-dr4"
            && manifest.units == "kpc"
            && !manifest.smoothing
            && !manifest.thinning
            && !manifest.weights,
        "Unsupported map provenance or processing"
    );
    ensure!(
        manifest.parent_rows == 975641818
            && manifest.native_source_rows == 2000033276
            && manifest.frames.len() == 4,
        "Incomplete pinned map population"
    );
    ensure!(
        manifest.sun_kpc == [-8.2, 0., 0.] && manifest.gc_kpc == [0.; 3],
        "Map reference-frame mismatch"
    );
    crate::check_hash(
        &cache.join("source-report.json"),
        &manifest.source_report_sha256,
    )?;
    crate::check_hash(
        &cache.join("source-verification.json"),
        &manifest.source_verification_sha256,
    )?;
    let mut ids = HashSet::new();
    let mut counts = Vec::new();
    for f in &manifest.frames {
        ensure!(
            matches!(
                f.id.as_str(),
                "full_face" | "full_edge" | "detail_face" | "detail_edge"
            ) && ids.insert(f.id.clone())
                && f.file == format!("{}.u64", f.id),
            "Invalid/duplicate map path"
        );
        ensure!(f.bytes <= 128 * 1024 * 1024, "Count map too large");
        crate::check_hash(&cache.join(&f.file), &f.sha256)?;
        counts.push(decode(
            &fs::read(cache.join(&f.file))?,
            f,
            manifest.parent_rows,
        )?);
    }
    Ok(Dataset { manifest, counts })
}
pub fn cell(frame: &Frame, x: f64, y: f64) -> Option<(usize, usize, usize)> {
    let [x0, x1, y0, y1] = frame.bounds_kpc;
    if !x.is_finite() || !y.is_finite() || x < x0 || x >= x1 || y < y0 || y >= y1 {
        return None;
    }
    let ix = ((x - x0) / (x1 - x0) * frame.width as f64).floor() as usize;
    let iy = ((y - y0) / (y1 - y0) * frame.height as f64).floor() as usize;
    Some((ix, iy, iy * frame.width + ix))
}
#[cfg(test)]
mod tests {
    use super::*;
    fn frame() -> Frame {
        Frame {
            id: "full_face".into(),
            file: "test".into(),
            sha256: String::new(),
            bytes: 32,
            width: 2,
            height: 2,
            bounds_kpc: [-1., 1., -1., 1.],
            pixel_width_pc: 1000.,
            axis: 1,
            records_in_frame: 10,
            records_outside_frame: 0,
            maximum_pixel_count: 4,
        }
    }
    #[test]
    fn exact_counts_and_half_open_coordinates() {
        let f = frame();
        let b = [1_u64, 2, 3, 4]
            .into_iter()
            .flat_map(u64::to_le_bytes)
            .collect::<Vec<_>>();
        assert_eq!(decode(&b, &f, 10).unwrap(), vec![1, 2, 3, 4]);
        assert_eq!(cell(&f, -1., -1.), Some((0, 0, 0)));
        assert_eq!(cell(&f, 0., 0.), Some((1, 1, 3)));
        assert!(cell(&f, 1., 0.).is_none());
        assert!(cell(&f, 0., f64::NAN).is_none());
    }
    #[test]
    fn missing_bytes_wrong_counts_units_and_full_frame_loss_fail() {
        let b = [1_u64, 2, 3, 4]
            .into_iter()
            .flat_map(u64::to_le_bytes)
            .collect::<Vec<_>>();
        let mut f = frame();
        assert!(decode(&b[..24], &f, 10).is_err());
        assert!(decode(&b, &f, 11).is_err());
        f.pixel_width_pc = 1.;
        assert!(decode(&b, &f, 10).is_err());
        f.pixel_width_pc = 1000.;
        f.records_outside_frame = 1;
        assert!(decode(&b, &f, 11).is_err());
    }
}
