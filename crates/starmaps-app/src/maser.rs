//! Published radio tracer entries. Never inserted into the Gaia star list.
use anyhow::{Context, Result, ensure};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use starmaps_core::{dot, icrs_direction};
use std::{
    collections::HashSet,
    fs,
    path::{Path, PathBuf},
};

pub fn default_cache() -> PathBuf {
    crate::repository().join("datasets/maser-tracers/processed/v1")
}
#[derive(Clone, Debug, Deserialize, Serialize)]
pub struct Tracer {
    pub id: String,
    pub catalogue: String,
    pub native_row: usize,
    pub name: String,
    pub alias: Option<String>,
    pub ra_hms: String,
    pub dec_dms: String,
    pub ra_deg: f64,
    pub dec_deg: f64,
    pub direction: [f64; 3],
    pub reported_coordinate_frame: String,
    pub coordinate_epoch: Option<f64>,
    pub parallax_mas: Option<f64>,
    pub parallax_error_mas: Option<f64>,
    pub parallax_snr: Option<f64>,
    pub distance_pc: Option<f64>,
    pub lower_pc: Option<f64>,
    pub upper_pc: Option<f64>,
    pub position_icrs_pc: Option<[f64; 3]>,
    pub native_arm: Option<String>,
    pub native_type: Option<String>,
    pub reference_codes: Option<String>,
    pub pmra_cosdec_masyr: Option<f64>,
    pub pmra_error_masyr: Option<f64>,
    pub pmdec_masyr: Option<f64>,
    pub pmdec_error_masyr: Option<f64>,
    pub vlsr_kms: Option<f64>,
    pub vlsr_error_kms: Option<f64>,
    pub publication_doi: String,
}
#[derive(Debug, Deserialize)]
struct Export {
    format: String,
    coordinate_unit: String,
    parallax_unit: String,
    epoch_propagation: bool,
    entries: Vec<Tracer>,
}
#[derive(Debug)]
pub struct Dataset {
    pub manifest: Value,
    pub rows: Vec<Tracer>,
}
pub fn distance(
    parallax: Option<f64>,
    error: Option<f64>,
) -> (Option<f64>, Option<f64>, Option<f64>, Option<f64>) {
    let (Some(p), Some(e)) = (parallax, error) else {
        return (None, None, None, None);
    };
    if !p.is_finite() || !e.is_finite() || p <= 0. || e <= 0. {
        return (None, None, None, None);
    }
    (
        Some(1000. / p),
        Some(1000. / (p + e)),
        (p > e).then(|| 1000. / (p - e)),
        Some(p / e),
    )
}
fn same(a: Option<f64>, b: Option<f64>) -> bool {
    match (a, b) {
        (Some(a), Some(b)) => {
            a.is_finite() && b.is_finite() && (a - b).abs() <= 1e-10 * b.abs().max(1.)
        }
        (None, None) => true,
        _ => false,
    }
}
pub fn load(cache: &Path) -> Result<Dataset> {
    let manifest: Value = serde_json::from_slice(&fs::read(cache.join("manifest.json"))?)?;
    ensure!(
        manifest["format"] == "starmaps.maser-publication.v1"
            && manifest["status"] == "verified"
            && manifest["file"] == "tracers.json",
        "Unsupported radio-tracer publication"
    );
    let path = cache.join("tracers.json");
    ensure!(
        fs::metadata(&path)?.len() < 2 * 1024 * 1024,
        "Radio publication too large"
    );
    crate::check_hash(
        &path,
        manifest["sha256"].as_str().context("Missing radio hash")?,
    )?;
    for (name, count) in [("reid2019", 199), ("vera2020", 99)] {
        ensure!(
            manifest["catalogue_rows"][name] == count,
            "Radio source-count mismatch"
        );
        let native = &manifest["native_files"][name];
        let expected = format!("{name}-native.parquet");
        ensure!(native["file"] == expected, "Unsafe radio native path");
        crate::check_hash(
            &cache.join(expected),
            native["sha256"]
                .as_str()
                .context("Missing native radio hash")?,
        )?;
    }
    let export: Export = serde_json::from_slice(&fs::read(path)?)?;
    ensure!(
        export.format == "starmaps.maser-tracers.v1"
            && export.coordinate_unit == "pc"
            && export.parallax_unit == "mas"
            && !export.epoch_propagation,
        "Unsupported radio units/frame policy"
    );
    ensure!(export.entries.len() == 298, "Incomplete radio publication");
    let mut seen = HashSet::new();
    let mut counts = [0usize; 2];
    for r in &export.entries {
        ensure!(seen.insert(&r.id), "Duplicate radio entry ID");
        let index = match r.catalogue.as_str() {
            "reid2019" => 0,
            "vera2020" => 1,
            _ => anyhow::bail!("Unknown radio catalogue"),
        };
        counts[index] += 1;
        ensure!(
            r.id == format!("{}:{:03}", r.catalogue, r.native_row),
            "Radio row identity mismatch"
        );
        ensure!(
            r.coordinate_epoch.is_none(),
            "Unspecified radio coordinate epoch must remain unknown"
        );
        let direction =
            icrs_direction(Some(r.ra_deg), Some(r.dec_deg)).context("Invalid radio direction")?;
        ensure!(
            direction
                .iter()
                .zip(r.direction)
                .all(|(a, b)| (a - b).abs() < 2e-13),
            "Radio direction conflict"
        );
        let (d, lo, hi, snr) = distance(r.parallax_mas, r.parallax_error_mas);
        ensure!(
            same(d, r.distance_pc)
                && same(lo, r.lower_pc)
                && same(hi, r.upper_pc)
                && same(snr, r.parallax_snr),
            "Radio native parallax conversion conflict"
        );
        match (d, r.position_icrs_pc) {
            (Some(d), Some(p)) => ensure!(
                p.iter()
                    .zip(direction)
                    .all(|(a, b)| (a - d * b).abs() < 1e-6)
                    && same(Some(dot(p, p).sqrt()), Some(d)),
                "Radio XYZ conflict"
            ),
            (None, None) => {}
            _ => anyhow::bail!("Unknown radio distance cannot get XYZ"),
        }
    }
    ensure!(counts == [199, 99], "Radio catalogue membership mismatch");
    Ok(Dataset {
        manifest,
        rows: export.entries,
    })
}
impl Dataset {
    pub fn selected(
        &self,
        catalogue: &str,
        min_snr: f64,
        include_evolved: bool,
        arm: &str,
    ) -> Vec<usize> {
        self.rows
            .iter()
            .enumerate()
            .filter(|(_, r)| {
                r.catalogue == catalogue
                    && r.position_icrs_pc.is_some()
                    && r.parallax_snr.is_some_and(|s| s >= min_snr)
                    && (catalogue != "vera2020"
                        || include_evolved
                        || r.native_type.as_deref() == Some("SFR"))
                    && (arm == "ALL" || r.native_arm.as_deref() == Some(arm))
            })
            .map(|(i, _)| i)
            .collect()
    }
    pub fn audit(&self, catalogue: &str, min_snr: f64, include_evolved: bool, arm: &str) -> Value {
        let indices = self.selected(catalogue, min_snr, include_evolved, arm);
        json!({"enabled":true,"catalogue":catalogue,"native_catalogue_rows":if catalogue=="reid2019"{199}else{99},
            "minimum_parallax_snr":min_snr,"include_evolved_vera_masers":include_evolved,"native_arm_filter":arm,
            "selected_entries":indices.len(),"ids":indices.iter().map(|i|&self.rows[*i].id).collect::<Vec<_>>(),
            "gaia_star_count_unchanged":true,"distance_method":"inverse native radio parallax; transformed reported uncertainty endpoints, not a posterior", 
            "publications_are_alternatives_not_added":true,"publication_sha256":self.manifest["sha256"]})
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn correct_units_asymmetric_endpoints_and_unbounded_error() {
        let (d, lo, hi, snr) = distance(Some(0.1), Some(0.02));
        assert_eq!(d, Some(10000.));
        assert!(same(lo, Some(8333.333333333334)));
        assert_eq!(hi, Some(12500.));
        assert_eq!(snr, Some(5.));
        assert_eq!(distance(Some(0.1), Some(0.2)).2, None);
    }
    #[test]
    fn missing_or_nonphysical_parallax_never_creates_position() {
        for (p, e) in [
            (None, Some(0.1)),
            (Some(-1.), Some(0.1)),
            (Some(0.), Some(0.1)),
            (Some(1.), Some(0.)),
            (Some(f64::NAN), Some(1.)),
        ] {
            assert_eq!(distance(p, e), (None, None, None, None));
        }
    }
    #[test]
    fn publication_type_quality_and_arm_filters_keep_independent_entries() {
        // Synthetic selection fixtures, never exported as scientific measurements.
        let make = |cat: &str, row: usize, typ: &str, snr: f64, xyz: bool| {
            serde_json::from_value::<Tracer>(json!({
                "id": format!("{cat}:{row:03}"), "catalogue":cat,"native_row":row,
                "name":"synthetic shared name","ra_hms":"0 0 0","dec_dms":"0 0 0",
                "ra_deg":0.,"dec_deg":0.,"direction":[1.,0.,0.],
                "reported_coordinate_frame":"synthetic test","native_type":typ,
                "native_arm":if cat=="reid2019"{Some("Loc")}else{None},
                "parallax_snr":snr,"position_icrs_pc":if xyz{Some([1000.,0.,0.])}else{None},
                "publication_doi":"synthetic test"
            }))
            .unwrap()
        };
        let data = Dataset {
            manifest: json!({}),
            rows: vec![
                make("reid2019", 1, "SFR", 8., true),
                make("vera2020", 1, "SFR", 8., true),
                make("vera2020", 2, "AGB", 9., true),
                make("vera2020", 3, "SFR", 3., true),
                make("vera2020", 4, "SFR", 10., false),
            ],
        };
        assert_eq!(data.selected("reid2019", 5., false, "ALL"), vec![0]);
        assert_eq!(data.selected("vera2020", 5., false, "ALL"), vec![1]);
        assert_eq!(data.selected("vera2020", 5., true, "ALL"), vec![1, 2]);
        assert_eq!(data.selected("vera2020", 0., false, "ALL"), vec![1, 3]);
        assert_eq!(data.selected("reid2019", 5., false, "Loc"), vec![0]);
        assert!(data.selected("reid2019", 5., false, "Per").is_empty());
        assert!(data.selected("vera2020", 5., false, "Loc").is_empty());
    }
}
