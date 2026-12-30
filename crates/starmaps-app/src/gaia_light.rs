//! Observed faint-star radiance and explicitly experimental distance images.
use anyhow::{Context, Result, ensure};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::{
    collections::BTreeMap,
    fs,
    path::{Path, PathBuf},
};

pub fn default_cache() -> PathBuf {
    crate::repository().join("datasets/gaia-light-diagnostics/v1")
}
#[derive(Clone, Deserialize, Serialize)]
pub struct Sky {
    pub width: usize,
    pub height: usize,
    pub projection: String,
    pub rgb_file: String,
    pub rgb_sha256: String,
    pub counts_file: String,
    pub counts_sha256: String,
    pub radiance_scale: f64,
    pub native_magnitude_min_exclusive: f64,
}
#[derive(Clone, Deserialize, Serialize)]
pub struct Frame {
    pub id: String,
    pub method: String,
    pub axis: String,
    pub file: String,
    pub sha256: String,
    pub rows_in_frame: f64,
    pub rows_outside_frame: f64,
    pub population_rows: f64,
    pub maximum: f64,
}
#[derive(Deserialize, Serialize)]
pub struct Manifest {
    pub format: String,
    pub status: String,
    pub native_source_rows: u64,
    pub expected_main_rows: u64,
    pub test_subset: bool,
    pub completed_utc: String,
    pub sky: Sky,
    pub diagnostics: Value,
    pub counts: Value,
    pub metrics: Value,
    pub methods: BTreeMap<String, String>,
    pub frames: Vec<Frame>,
}
pub fn load_manifest(cache: &Path) -> Result<Manifest> {
    let m: Manifest = serde_json::from_slice(&fs::read(cache.join("manifest.json"))?)?;
    ensure!(
        m.format == "starmaps.gaia-light.v1" && m.status == "complete" && !m.test_subset,
        "Incomplete or unsupported Gaia light product"
    );
    ensure!(
        m.native_source_rows == 2_000_033_276 && m.expected_main_rows == m.native_source_rows,
        "Incomplete main-source scan"
    );
    let count = |k: &str| m.counts[k].as_u64().unwrap_or(u64::MAX);
    let parts = [
        "usable_parallax",
        "native_distance_fallback",
        "prior_only",
        "invalid_direction",
    ]
    .iter()
    .try_fold(0_u64, |sum, k| sum.checked_add(count(k)))
    .context("Invalid source accounting")?;
    ensure!(
        parts == m.native_source_rows && count("source_rows") == m.native_source_rows,
        "Source accounting mismatch"
    );
    ensure!(
        m.sky.width > 0
            && m.sky.width <= 4096
            && m.sky.height > 0
            && m.sky.height <= 2048
            && m.sky.projection == "galactic-longitude-sin-latitude-south-first"
            && m.sky.native_magnitude_min_exclusive == 6.5
            && m.sky.radiance_scale.is_finite()
            && m.sky.radiance_scale > 0.
            && m.sky.rgb_file == "sky-rgb.f32"
            && m.sky.counts_file == "sky-counts.u64",
        "Invalid sky metadata"
    );
    ensure!(
        m.diagnostics["size"] == 800
            && m.diagnostics["extent_kpc"] == 60.
            && m.frames.len() == 18
            && m.methods.len() == 9,
        "Invalid distance-image metadata"
    );
    ensure!(
        m.methods.keys().all(|k| [
            "native",
            "parallax5",
            "best_near",
            "best_broad",
            "supported",
            "uncertain",
            "fallback",
            "stellar",
            "hybrid"
        ]
        .contains(&k.as_str())),
        "Unknown distance method"
    );
    let mut ids = std::collections::HashSet::new();
    for f in &m.frames {
        ensure!(
            m.methods.contains_key(&f.method)
                && matches!(f.axis.as_str(), "face" | "edge")
                && f.id == format!("{}_{}", f.method, f.axis)
                && f.file == format!("{}.f64", f.id)
                && ids.insert(f.id.clone()),
            "Invalid diagnostic frame path/identity"
        );
        ensure!(
            [
                f.rows_in_frame,
                f.rows_outside_frame,
                f.population_rows,
                f.maximum
            ]
            .iter()
            .all(|v| v.is_finite() && *v >= 0.)
                && (f.rows_in_frame + f.rows_outside_frame - f.population_rows).abs()
                    <= f.population_rows.max(1.) * 1e-9,
            "Invalid diagnostic accounting"
        );
        ensure!(
            m.metrics[&f.method]["rows"]
                .as_f64()
                .is_some_and(|n| (n - f.population_rows).abs() < 0.01),
            "Method/frame count mismatch"
        );
        if matches!(f.method.as_str(), "best_near" | "best_broad" | "hybrid") {
            ensure!(
                (f.population_rows - (m.native_source_rows - count("invalid_direction")) as f64)
                    .abs()
                    < 0.01,
                "All-source diagnostic loses sources"
            );
        }
    }
    Ok(m)
}
pub struct SkyMap {
    pub manifest: Manifest,
    pub rgb: Vec<[f32; 3]>,
}
impl SkyMap {
    pub fn load(cache: &Path) -> Result<Self> {
        let m = load_manifest(cache)?;
        crate::check_hash(&cache.join(&m.sky.rgb_file), &m.sky.rgb_sha256)?;
        let b = fs::read(cache.join(&m.sky.rgb_file))?;
        ensure!(
            b.len() == m.sky.width * m.sky.height * 12,
            "Truncated radiance map"
        );
        let rgb = b
            .chunks_exact(12)
            .map(|p| {
                std::array::from_fn(|i| f32::from_le_bytes(p[i * 4..i * 4 + 4].try_into().unwrap()))
            })
            .collect::<Vec<[f32; 3]>>();
        ensure!(
            rgb.iter().flatten().all(|v| v.is_finite() && *v >= 0.),
            "Invalid radiance"
        );
        crate::check_hash(&cache.join(&m.sky.counts_file), &m.sky.counts_sha256)?;
        let c = fs::read(cache.join(&m.sky.counts_file))?;
        ensure!(
            c.len() == m.sky.width * m.sky.height * 8,
            "Truncated angular counts"
        );
        let sum = c
            .chunks_exact(8)
            .try_fold(0_u64, |sum, b| {
                sum.checked_add(u64::from_le_bytes(b.try_into().unwrap()))
            })
            .context("Count overflow")?;
        ensure!(
            sum + m.counts["invalid_direction"].as_u64().unwrap() == m.native_source_rows,
            "Angular source accounting mismatch"
        );
        Ok(Self { manifest: m, rgb })
    }
    pub fn sample(&self, galactic: [f64; 3]) -> [f64; 3] {
        sample(
            &self.rgb,
            self.manifest.sky.width,
            self.manifest.sky.height,
            galactic,
        )
    }
}
pub fn sample(rgb: &[[f32; 3]], w: usize, h: usize, g: [f64; 3]) -> [f64; 3] {
    let x =
        g[1].atan2(g[0]).rem_euclid(std::f64::consts::TAU) / std::f64::consts::TAU * w as f64 - 0.5;
    let y = ((g[2].clamp(-1., 1.) + 1.) * 0.5 * h as f64 - 0.5).clamp(0., (h - 1) as f64);
    let ix = x.floor() as i64;
    let iy = y.floor() as usize;
    let fx = x - x.floor();
    let fy = y - iy as f64;
    std::array::from_fn(|c| {
        let at = |xx: i64, yy: usize| rgb[yy * w + xx.rem_euclid(w as i64) as usize][c] as f64;
        (at(ix, iy) * (1. - fx) + at(ix + 1, iy) * fx) * (1. - fy)
            + (at(ix, (iy + 1).min(h - 1)) * (1. - fx) + at(ix + 1, (iy + 1).min(h - 1)) * fx) * fy
    })
}
pub fn load_frame(cache: &Path, f: &Frame) -> Result<Vec<f64>> {
    crate::check_hash(&cache.join(&f.file), &f.sha256)?;
    let b = fs::read(cache.join(&f.file))?;
    ensure!(b.len() == 800 * 800 * 8, "Invalid diagnostic raster size");
    let v = b
        .chunks_exact(8)
        .map(|b| f64::from_le_bytes(b.try_into().unwrap()))
        .collect::<Vec<_>>();
    ensure!(
        v.iter().all(|v| v.is_finite() && *v >= 0.),
        "Invalid diagnostic pixel"
    );
    ensure!(
        (v.iter().sum::<f64>() - f.rows_in_frame).abs() <= f.rows_in_frame.max(1.) * 1e-9,
        "Diagnostic raster loses source weight"
    );
    Ok(v)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn angular_sampling_wraps_longitude_and_clamps_poles() {
        let v = vec![[1., 0., 0.], [3., 0., 0.], [5., 0., 0.], [7., 0., 0.]];
        assert_eq!(sample(&v, 2, 2, [1., 0., -1.])[0], 2.);
        assert_eq!(sample(&v, 2, 2, [1., -0., 1.])[0], 6.);
        assert_eq!(sample(&v, 2, 2, [1., 0., 0.])[0], 4.);
    }
}
