//! Lossless native-row young-tracer publication -> individual-star Rust scene.
use crate::{Catalogue, check_hash, flag, galaxy_catalogue, numeric, text_at};
use anyhow::{Context, Result, ensure};
use arrow_array::{Array, Int64Array};
use parquet::arrow::arrow_reader::ParquetRecordBatchReaderBuilder;
use serde::{Deserialize, Serialize};
use starmaps_catalog::structure::{Preview, PreviewRecord, PreviewSummary, SamplingProgress};
use starmaps_core::{ICRS_TO_GALACTIC, dot, icrs_direction};
use std::{
    collections::BTreeMap,
    fs::{self, File},
    path::{Path, PathBuf},
};

pub const PROFILES: [(&str, &str); 5] = [
    (
        "younger_hot_candidates",
        "Hotter tracers · lower temperature proxy >15,000 K",
    ),
    (
        "nearby_ob_candidates",
        "Broader hot candidates · native O/B/A classes",
    ),
    (
        "parallax_snr10",
        "Hot candidates · corrected parallax S/N ≥10",
    ),
    (
        "model_age_upper_200myr",
        "Hot candidates · model-age upper bound ≤200 Myr",
    ),
    (
        "next_best_parameters",
        "Next-best hot parameters · comparison only",
    ),
];
pub fn default_cache() -> PathBuf {
    crate::repository().join("data/processed/candidates/gaia-young-layer/v1")
}
pub fn profile_index(name: &str) -> Result<usize> {
    PROFILES
        .iter()
        .position(|(id, _)| *id == name)
        .context("Unknown young-star profile")
}
#[derive(Debug, Deserialize, Serialize)]
pub struct Summary {
    pub format: String,
    pub status: String,
    pub catalogue: String,
    pub frame: String,
    pub epoch: String,
    pub distance_unit: String,
    pub source_id_type: String,
    pub full_ap_hot_rows: usize,
    pub enriched_parent_rows: usize,
    pub parent_sky_only_rows: usize,
    pub rows: usize,
    pub columns_preserved: usize,
    pub profiles: BTreeMap<String, usize>,
    pub file: String,
    pub sha256: String,
    pub selection_file: String,
    pub selection_sha256: String,
    pub parent_manifest: String,
    pub parent_manifest_sha256: String,
    pub native_verification: String,
    pub native_verification_sha256: String,
}
#[derive(Debug, Serialize)]
pub struct Measurement {
    pub profiles: [bool; 5],
    pub temperature_k: f64,
    pub temperature_uncertainty_k: f64,
    pub gravity: f64,
    pub gravity_uncertainty: Option<f64>,
    pub extinction_g_mag: Option<f64>,
    pub extinction_g_uncertainty_mag: Option<f64>,
    pub age_gyr: Option<f64>,
    pub age_lower_gyr: Option<f64>,
    pub age_upper_gyr: Option<f64>,
    pub tentative_parallax_bias_mas: Option<f64>,
    pub corrected_parallax_snr: Option<f64>,
    pub native_type: String,
    pub hot_flag: String,
}
#[derive(Debug)]
pub struct Layer {
    pub summary: Summary,
    pub measurements: Vec<Measurement>,
}

fn validate_interval(d: f64, lo: f64, hi: f64) -> Result<()> {
    ensure!(
        d.is_finite() && lo.is_finite() && hi.is_finite() && lo > 0. && lo <= d && d <= hi,
        "Young layer requires ordered native distance percentiles"
    );
    ensure!(d <= 5000., "Young layer exceeds declared nearby volume");
    Ok(())
}
pub fn load(cache: &Path) -> Result<Catalogue> {
    let m: Summary = serde_json::from_slice(&fs::read(cache.join("manifest.json"))?)?;
    ensure!(
        m.format == "starmaps.gaia-young-layer.v1"
            && m.status == "verified"
            && m.catalogue == "gaia-dr4"
            && m.frame == "ICRS"
            && m.epoch == "J2017.5 TCB"
            && m.distance_unit == "pc"
            && m.source_id_type == "int64",
        "Unsupported young publication"
    );
    ensure!(
        m.file == "stars.parquet" && m.selection_file == "selection.json",
        "Unsafe young publication path"
    );
    check_hash(&cache.join(&m.file), &m.sha256)?;
    check_hash(&cache.join(&m.selection_file), &m.selection_sha256)?;
    check_hash(&crate::catalogue_path(&m.parent_manifest), &m.parent_manifest_sha256)?;
    check_hash(
        &crate::catalogue_path(&m.native_verification),
        &m.native_verification_sha256,
    )?;
    let reader = ParquetRecordBatchReaderBuilder::try_new(File::open(cache.join(&m.file))?)?;
    let schema = reader.schema();
    ensure!(
        schema.fields().len() == m.columns_preserved,
        "Young native column count mismatch"
    );
    for (name, unit) in [
        ("s_ra", "deg"),
        ("s_dec", "deg"),
        ("a_distance_gspphot", "pc"),
        ("a_distance_gspphot_lower", "pc"),
        ("a_distance_gspphot_upper", "pc"),
        ("teff_esphs", "K"),
        ("teff_esphs_uncertainty", "K"),
        ("ag_esphs", "mag"),
        ("s_parallax", "mas"),
        ("s_parallax_error", "mas"),
        ("q_age_gspphot", "Gyr"),
    ] {
        ensure!(
            schema
                .field_with_name(name)?
                .metadata()
                .get("unit")
                .map(String::as_str)
                == Some(unit),
            "Young unit mismatch: {name}"
        );
    }
    let mut records = Vec::new();
    let mut measurements = Vec::new();
    let mut counts = [0usize; 5];
    let mut previous = 0i64;
    for batch in reader.with_batch_size(8192).build()? {
        let b = batch?;
        let ids = b
            .column_by_name("source_id")
            .context("Missing Gaia ID")?
            .as_any()
            .downcast_ref::<Int64Array>()
            .context("Gaia IDs must be native int64")?;
        for i in 0..b.num_rows() {
            ensure!(
                !ids.is_null(i) && ids.value(i) > previous,
                "Unsorted/duplicate/nonpositive young Gaia ID"
            );
            previous = ids.value(i);
            let mut profiles = [false; 5];
            for (p, (name, _)) in PROFILES.iter().enumerate() {
                profiles[p] = flag(&b, name, i)?;
                counts[p] += usize::from(profiles[p]);
            }
            ensure!(profiles.iter().any(|v| *v), "Noncandidate in render union");
            let required = |name: &str| -> Result<f64> {
                numeric(&b, name, i)?.with_context(|| format!("Missing {name}"))
            };
            let (ra, dec) = (required("s_ra")?, required("s_dec")?);
            let direction =
                icrs_direction(Some(ra), Some(dec)).context("Invalid young ICRS direction")?;
            ensure!(required("s_ref_epoch")? == 2017.5, "Young epoch mismatch");
            let d = required("a_distance_gspphot")?;
            let lo = required("a_distance_gspphot_lower")?;
            let hi = required("a_distance_gspphot_upper")?;
            validate_interval(d, lo, hi)?;
            let position = direction.map(|v| v * d);
            let mut gal = ICRS_TO_GALACTIC.map(|axis| dot(axis, position));
            gal[0] -= 8200.;
            ensure!(
                gal[2].abs() < 300.,
                "Young layer exceeds declared disc height"
            );
            for (axis, value) in ["x", "y", "z"].iter().zip(gal) {
                let field = format!("galactic_{axis}_pc");
                ensure!(
                    (required(&field)? - value).abs() < 1e-6,
                    "Young position conflict"
                );
            }
            records.push(PreviewRecord {
                source_id: previous as u64,
                // This adapter has no native random_index. The field is unused
                // by young_scene; draw limits use a separate display-only key.
                random_index: 0,
                stratum: "young-candidates".into(),
                ra_deg: ra,
                dec_deg: dec,
                direction,
                distance_pc: d,
                lower_pc: Some(lo),
                upper_pc: Some(hi),
                position: Some(position),
                g_mag: numeric(&b, "s_phot_g_mean_mag", i)?,
                bp_mag: numeric(&b, "s_phot_bp_mean_mag", i)?,
                rp_mag: numeric(&b, "s_phot_rp_mean_mag", i)?,
                parallax_mas: numeric(&b, "s_parallax", i)?,
                parallax_error_mas: numeric(&b, "s_parallax_error", i)?,
                unreliable_astrometry: Some(flag(&b, "s_unreliable_astrometry", i)?),
                model_library: text_at(&b, "q_libname_gspphot", i)?,
                mcmc_spread: numeric(&b, "q_logpost_spread_gspphot", i)?,
                population: m.rows as u64,
                sample_rows: m.rows as u64,
                inclusion_probability: 1.,
                population_weight: 1.,
            });
            measurements.push(Measurement {
                profiles,
                temperature_k: required("teff_esphs")?,
                temperature_uncertainty_k: required("teff_esphs_uncertainty")?,
                gravity: required("logg_esphs")?,
                gravity_uncertainty: numeric(&b, "logg_esphs_uncertainty", i)?,
                extinction_g_mag: numeric(&b, "ag_esphs", i)?,
                extinction_g_uncertainty_mag: numeric(&b, "ag_esphs_uncertainty", i)?,
                age_gyr: numeric(&b, "q_age_gspphot", i)?,
                age_lower_gyr: numeric(&b, "q_age_gspphot_lower", i)?,
                age_upper_gyr: numeric(&b, "q_age_gspphot_upper", i)?,
                tentative_parallax_bias_mas: numeric(&b, "q_tentative_parallax_bias", i)?,
                corrected_parallax_snr: numeric(&b, "corrected_parallax_snr", i)?,
                native_type: text_at(&b, "a_spectraltype_espels", i)?.unwrap_or_default(),
                hot_flag: text_at(&b, "flags_esphs", i)?.context("Missing native hot flag")?,
            });
        }
    }
    ensure!(
        records.len() == m.rows,
        "Young publication row count mismatch"
    );
    for (i, (name, _)) in PROFILES.iter().enumerate() {
        ensure!(
            m.profiles.get(*name) == Some(&counts[i]),
            "Young profile count mismatch: {name}"
        );
    }
    let range = records.iter().fold([f64::INFINITY, 0_f64], |a, r| {
        [a[0].min(r.distance_pc), a[1].max(r.distance_pc)]
    });
    let summary = PreviewSummary {
        rows: m.rows,
        renderable: m.rows,
        held_invalid_interval: 0,
        completed_strata: 0,
        planned_strata: 0,
        sky_cells: 0,
        distance_shells: 0,
        distance_range_pc: range,
        represented_parent_rows: m.rows as u64,
        input_sha256: m.sha256.clone(),
        partial: false,
    };
    // This is a complete declared profile union, not the old sky-cell downloader.
    // No fabricated cell coverage or population correction is attached.
    let preview = Preview {
        strata: Vec::new(),
        summary,
        progress: SamplingProgress {
            coverage_quota: 0,
            final_quota: 0,
            coverage_complete_strata: 0,
            detail_complete_strata: 0,
        },
        records,
        cache: Some(cache.to_owned()),
    };
    let mut c = galaxy_catalogue(preview)?;
    c.young = Some(Layer {
        summary: m,
        measurements,
    });
    Ok(c)
}
impl Catalogue {
    pub fn limit_young_draw(&self, rows: &mut Vec<usize>, budget: usize) {
        let p = self.galaxy.as_ref().expect("Young preview required");
        rows.sort_unstable_by_key(|i| {
            (draw_order(p.records[*i].source_id), p.records[*i].source_id)
        });
        rows.truncate(budget);
    }
    pub fn young_scene(&self, profile: &str) -> Vec<usize> {
        let p = profile_index(profile).expect("Validated young profile");
        self.young
            .as_ref()
            .expect("Young layer required")
            .measurements
            .iter()
            .enumerate()
            .filter(|(_, r)| r.profiles[p])
            .map(|(i, _)| i)
            .collect()
    }
}

/// Stable display ordering only. Never exported as a native measurement or
/// used for scientific membership, statistical maps or population weights.
fn draw_order(id: u64) -> u64 {
    let mut x = id.wrapping_add(0x9e3779b97f4a7c15);
    x = (x ^ (x >> 30)).wrapping_mul(0xbf58476d1ce4e5b9);
    x = (x ^ (x >> 27)).wrapping_mul(0x94d049bb133111eb);
    x ^ (x >> 31)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn no_invented_distance_or_inverted_interval() {
        for (d, lo, hi) in [
            (f64::NAN, 1., 2.),
            (1000., 0., 1100.),
            (1000., 1001., 1100.),
            (5001., 4900., 5100.),
        ] {
            assert!(validate_interval(d, lo, hi).is_err());
        }
        assert!(validate_interval(1000., 950., 1050.).is_ok());
    }
    #[test]
    fn profile_names_are_explicit_and_distinct() {
        for (i, (name, _)) in PROFILES.iter().enumerate() {
            assert_eq!(profile_index(name).unwrap(), i);
        }
        assert!(profile_index("confirmed_young").is_err());
    }
}
