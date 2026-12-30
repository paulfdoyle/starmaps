//! Read the pinned reviewed core once; no catalogue files or derived caches are written.
use super::{Star, check_hash, flag, numeric, str_field, text_at, vector};
use anyhow::{Context, Result, ensure};
use arrow_array::{Array, UInt64Array};
use arrow_ipc::reader::FileReader;
use serde::Serialize;
use serde_json::Value;
use sha2::{Digest, Sha256};
use starmaps_core::{colour_bin, dot, icrs_direction};
use std::{
    collections::HashSet,
    fs::{self, File},
    path::{Path, PathBuf},
    sync::Arc,
};

pub const POLICY: &str = "gaia_dr4_static_snr100_flagclear_ruwe14_gof3_unblended_cov_v1";
#[derive(Clone, Debug, Serialize)]
pub struct CoreRecord {
    pub source_id: u64,
    pub ra_deg: f64,
    pub dec_deg: f64,
    pub direction: [f64; 3],
    pub position_pc: [f64; 3],
    pub distance_pc: f64,
    pub formal_sigma_pc: f64,
    pub review_sigma_pc: f64,
    pub parallax_mas: f64,
    pub parallax_error_mas: f64,
    pub tentative_bias_mas: f64,
    pub ra_error_mas: f64,
    pub dec_error_mas: f64,
    pub ra_dec_parallax_correlations: [f64; 3],
    pub g_mag: Option<f64>,
    pub bp_mag: Option<f64>,
    pub rp_mag: Option<f64>,
}
impl CoreRecord {
    fn validate(&self) -> Result<()> {
        let d = icrs_direction(Some(self.ra_deg), Some(self.dec_deg))
            .context("Invalid core direction")?;
        let corrected = self.parallax_mas - self.tentative_bias_mas;
        ensure!(
            self.source_id > 0
                && corrected > 0.
                && self.parallax_error_mas > 0.
                && self.parallax_mas / self.parallax_error_mas >= 100.
                && corrected / self.parallax_error_mas >= 100.,
            "Invalid core parallax/SNR"
        );
        ensure!(
            self.distance_pc > 0.
                && self.formal_sigma_pc > 0.
                && self.review_sigma_pc > 0.
                && (self.distance_pc - 1000. / corrected).abs() < 1e-10
                && (self.formal_sigma_pc - 1000. * self.parallax_error_mas / corrected.powi(2))
                    .abs()
                    < 1e-10,
            "Changed core distance/formal uncertainty"
        );
        ensure!(
            (dot(self.direction, self.direction) - 1.).abs() < 2e-10
                && (0..3).all(|i| (self.direction[i] - d[i]).abs() < 2e-12
                    && (self.position_pc[i] - d[i] * self.distance_pc).abs() < 1e-9),
            "Changed core position"
        );
        let [a, b, c] = self.ra_dec_parallax_correlations;
        ensure!(
            starmaps_catalog::gaia_position_covariance_ok(
                Some(a),
                Some(b),
                Some(c),
                Some(self.ra_error_mas),
                Some(self.dec_error_mas)
            ),
            "Invalid core positional covariance inputs"
        );
        Ok(())
    }
    pub fn star(&self) -> Star {
        Star {id:self.source_id.to_string(),name:String::new(),direction:self.direction,
            position:Some(self.position_pc),distance_pc:Some(self.distance_pc),magnitude:self.g_mag.unwrap_or(f64::INFINITY),
            palette:colour_bin(self.bp_mag.zip(self.rp_mag).map(|(b,r)|b-r),false).unwrap_or(2),
            colour_source:"Gaia BP-RP; illustrative colour".into(),sky_supplement:false,
            magnitude_band:"G".into(),magnitude_source:"Gaia main-source G; preview point sizes do not encode flux".into(),
            astrometry_source:"Gaia reviewed nearby core; tentative-bias-corrected inverse parallax; ICRS J2017.5 TCB".into(),photometry_scope:"unspecified".into()}
    }
    fn fingerprint(&self, hash: &mut Sha256) {
        hash.update(self.source_id.to_le_bytes());
        for v in [
            self.ra_deg,
            self.dec_deg,
            self.distance_pc,
            self.formal_sigma_pc,
            self.review_sigma_pc,
            self.parallax_mas,
            self.parallax_error_mas,
            self.tentative_bias_mas,
            self.ra_error_mas,
            self.dec_error_mas,
        ]
        .into_iter()
        .chain(self.ra_dec_parallax_correlations)
        .chain(self.direction)
        .chain(self.position_pc)
        {
            hash.update(v.to_le_bytes());
        }
        for v in [self.g_mag, self.bp_mag, self.rp_mag] {
            hash.update([u8::from(v.is_some())]);
            if let Some(v) = v {
                hash.update(v.to_le_bytes());
            }
        }
    }
}
#[derive(Clone, Debug, Serialize)]
pub struct CoreProvenance {
    pub rows: usize,
    pub policy: String,
    pub cache: PathBuf,
    pub cache_sha256: String,
    pub normalized_manifest_sha256: String,
    pub membership_sha256: String,
    pub measurements_sha256: String,
    pub measurement_fingerprint_format: String,
    pub distance_range_pc: [f64; 2],
    pub uncertainty_scope: String,
}
#[derive(Debug)]
pub struct NearbyCore {
    pub provenance: CoreProvenance,
    pub records: Vec<CoreRecord>,
}
impl NearbyCore {
    pub fn from_records(
        records: Vec<CoreRecord>,
        mut provenance: CoreProvenance,
    ) -> Result<Arc<Self>> {
        let mut ids = HashSet::new();
        let mut membership = Sha256::new();
        let mut measurements = Sha256::new();
        for r in &records {
            r.validate()?;
            ensure!(ids.insert(r.source_id), "Duplicate core Gaia ID");
            membership.update(format!("{}\n", r.source_id));
            r.fingerprint(&mut measurements);
        }
        ensure!(
            records.len() == provenance.rows
                && format!("{:x}", membership.finalize()) == provenance.membership_sha256,
            "Incomplete core membership"
        );
        provenance.measurements_sha256 = format!("{:x}", measurements.finalize());
        provenance.distance_range_pc = [
            records
                .iter()
                .map(|r| r.distance_pc)
                .fold(f64::INFINITY, f64::min),
            records.iter().map(|r| r.distance_pc).fold(0., f64::max),
        ];
        Ok(Arc::new(Self {
            provenance,
            records,
        }))
    }
}

pub fn load(collection: &Path) -> Result<Arc<NearbyCore>> {
    let registry: Value = serde_json::from_slice(&fs::read(collection)?)?;
    ensure!(
        registry["format"] == "starmaps.catalogue-collection" && registry["version"] == 1,
        "Unsupported collection"
    );
    let source = &registry["sources"]["gaia-dr4"];
    ensure!(
        source["kind"] == "arrow-cache"
            && source["frame"] == "ICRS"
            && source["epoch_scale"] == "TCB"
            && source["reference_epoch_jyear"] == 2017.5
            && source["distance_policy"] == POLICY,
        "Unsupported nearby-core source/policy"
    );
    let manifest = Path::new(str_field(source, "normalized")?).join("manifest.json");
    check_hash(&manifest, str_field(source, "normalized_manifest_sha256")?)?;
    let m: Value = serde_json::from_slice(&fs::read(manifest)?)?;
    ensure!(
        m["distance_policy"] == POLICY
            && m["reviewed_core_rows"] == source["external_eligible_rows"],
        "Core policy/count mismatch"
    );
    let path = Path::new(str_field(source, "cache")?).join("stars.arrow");
    check_hash(&path, str_field(source, "cache_sha256")?)?;
    let verification = Path::new(str_field(source, "verification")?);
    check_hash(verification, str_field(source, "verification_sha256")?)?;
    let v: Value = serde_json::from_slice(&fs::read(verification)?)?;
    ensure!(
        v["status"] == "verified_cross_language_candidate_only"
            && v["external_eligible_rows"] == source["external_eligible_rows"]
            && v["rust_cache_sha256"] == source["cache_sha256"]
            && v["core_membership_sha256"] == m["core_membership_sha256"],
        "Unverified core cache"
    );
    let reader = FileReader::try_new(File::open(&path)?, None)?;
    let schema = reader.schema();
    for (key, value) in [
        ("format", "starmaps.import-cache"),
        ("adapter", "gaia-dr4-reviewed-v1"),
        ("distance_policy", POLICY),
        ("frame", "ICRS"),
        ("epoch_scale", "TCB"),
        ("reference_epoch_jyear", "2017.5"),
        ("propagation", "none"),
    ] {
        ensure!(
            schema.metadata().get(key).map(String::as_str) == Some(value),
            "Changed core schema {key}"
        );
    }
    ensure!(
        schema
            .metadata()
            .get("source_manifest_sha256")
            .map(String::as_str)
            == source["normalized_manifest_sha256"].as_str(),
        "Core manifest mismatch"
    );
    for (name, unit) in [
        ("ra", "deg"),
        ("dec", "deg"),
        ("ref_epoch", "yr"),
        ("distance_pc", "pc"),
        ("linearized_error_pc", "pc"),
        ("review_linearized_error_pc", "pc"),
        ("parallax", "mas"),
        ("parallax_error", "mas"),
        ("tentative_parallax_bias", "mas"),
        ("ra_error", "mas"),
        ("dec_error", "mas"),
        ("ra_dec_corr", "1"),
        ("ra_parallax_corr", "1"),
        ("dec_parallax_corr", "1"),
        ("direction_x", "1"),
        ("direction_y", "1"),
        ("direction_z", "1"),
        ("position_x_pc", "pc"),
        ("position_y_pc", "pc"),
        ("position_z_pc", "pc"),
        ("phot_g_mean_mag", "mag"),
        ("phot_bp_mean_mag", "mag"),
        ("phot_rp_mean_mag", "mag"),
    ] {
        ensure!(
            schema
                .field_with_name(name)?
                .metadata()
                .get("unit")
                .map(String::as_str)
                == Some(unit),
            "Wrong core unit {name}"
        );
    }
    let mut records = Vec::new();
    let mut rows = 0;
    for batch in reader {
        let b = batch?;
        rows += b.num_rows();
        let ids = b
            .column_by_name("source_numeric_id")
            .context("Missing core IDs")?
            .as_any()
            .downcast_ref::<UInt64Array>()
            .context("Core IDs must be uint64")?;
        for i in 0..b.num_rows() {
            let approved = flag(&b, "external_eligible", i)?;
            ensure!(
                approved == flag(&b, "external_core_eligible", i)?,
                "Core eligibility mismatch"
            );
            if !approved {
                continue;
            }
            ensure!(
                !ids.is_null(i)
                    && flag(&b, "sky_eligible", i)?
                    && numeric(&b, "ref_epoch", i)? == Some(2017.5)
                    && text_at(&b, "source_id_text", i)?.as_deref()
                        == Some(&ids.value(i).to_string()),
                "Invalid core identity/epoch"
            );
            let required = |name| {
                numeric(&b, name, i)?.with_context(|| format!("Missing approved-core {name}"))
            };
            records.push(CoreRecord {
                source_id: ids.value(i),
                ra_deg: required("ra")?,
                dec_deg: required("dec")?,
                direction: vector(&b, "direction_", "", i)?.context("Missing core direction")?,
                position_pc: vector(&b, "position_", "_pc", i)?.context("Missing core position")?,
                distance_pc: required("distance_pc")?,
                formal_sigma_pc: required("linearized_error_pc")?,
                review_sigma_pc: required("review_linearized_error_pc")?,
                parallax_mas: required("parallax")?,
                parallax_error_mas: required("parallax_error")?,
                tentative_bias_mas: required("tentative_parallax_bias")?,
                ra_error_mas: required("ra_error")?,
                dec_error_mas: required("dec_error")?,
                ra_dec_parallax_correlations: [
                    required("ra_dec_corr")?,
                    required("ra_parallax_corr")?,
                    required("dec_parallax_corr")?,
                ],
                g_mag: numeric(&b, "phot_g_mean_mag", i)?,
                bp_mag: numeric(&b, "phot_bp_mean_mag", i)?,
                rp_mag: numeric(&b, "phot_rp_mean_mag", i)?,
            });
        }
    }
    ensure!(
        source["rows"].as_u64() == Some(rows as u64),
        "Incomplete Gaia input cache"
    );
    NearbyCore::from_records(records,CoreProvenance {rows:source["external_eligible_rows"].as_u64().context("Missing core row count")? as usize,
        policy:POLICY.into(),cache:path,cache_sha256:str_field(source,"cache_sha256")?.into(),normalized_manifest_sha256:str_field(source,"normalized_manifest_sha256")?.into(),
        membership_sha256:str_field(&m,"core_membership_sha256")?.into(),measurements_sha256:String::new(),distance_range_pc:[0.;2],
        measurement_fingerprint_format:"LE u64 ID; f64 ra,dec,distance,sigma,review_sigma,parallax,parallax_error,bias,ra_error,dec_error,3 correlations,3 direction,3 position; optional G/BP/RP: u8 presence then f64".into(),
        uncertainty_scope:"Formal linearized sigma and native positional covariance inputs; tentative-bias/calibration/model uncertainty omitted".into()})
}

#[cfg(test)]
pub(crate) fn fixture_record(id: u64, distance: f64) -> CoreRecord {
    CoreRecord {
        source_id: id,
        ra_deg: 0.,
        dec_deg: 0.,
        direction: [1., 0., 0.],
        position_pc: [distance, 0., 0.],
        distance_pc: distance,
        formal_sigma_pc: 1000. * 0.01 / (1000. / distance).powi(2),
        review_sigma_pc: 0.001,
        parallax_mas: 1000. / distance,
        parallax_error_mas: 0.01,
        tentative_bias_mas: 0.,
        ra_error_mas: 0.1,
        dec_error_mas: 0.2,
        ra_dec_parallax_correlations: [0.1, 0.2, 0.3],
        g_mag: Some(6.),
        bp_mag: Some(6.5),
        rp_mag: Some(5.5),
    }
}
#[cfg(test)]
pub(crate) fn fixture_core(records: Vec<CoreRecord>) -> Result<Arc<NearbyCore>> {
    let mut membership = Sha256::new();
    for r in &records {
        membership.update(format!("{}\n", r.source_id));
    }
    let p = CoreProvenance {
        rows: records.len(),
        policy: POLICY.into(),
        cache: PathBuf::from("fixture"),
        cache_sha256: "fixture".into(),
        normalized_manifest_sha256: "fixture".into(),
        membership_sha256: format!("{:x}", membership.finalize()),
        measurements_sha256: String::new(),
        measurement_fingerprint_format: String::new(),
        distance_range_pc: [0.; 2],
        uncertainty_scope: "formal only".into(),
    };
    NearbyCore::from_records(records, p)
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn invalid_distance_uncertainty_identity_and_covariance_are_rejected() {
        let a = fixture_record(9007199254740993, 10.);
        assert!(fixture_core(vec![a.clone()]).is_ok());
        assert!(fixture_core(vec![a.clone(), a.clone()]).is_err());
        let mut bad = a.clone();
        bad.formal_sigma_pc = 0.;
        assert!(fixture_core(vec![bad]).is_err());
        let mut bad = a.clone();
        bad.position_pc[0] = 100.;
        assert!(fixture_core(vec![bad]).is_err());
        let mut bad = a;
        bad.ra_dec_parallax_correlations = [0.99, 0.99, -0.99];
        assert!(fixture_core(vec![bad]).is_err());
    }
    #[test]
    fn original_review_uncertainty_is_retained_in_measurement_fingerprint() {
        let a = fixture_record(9007199254740993, 10.);
        let mut b = a.clone();
        b.review_sigma_pc *= 1.00001;
        let first = fixture_core(vec![a]).unwrap();
        let next = fixture_core(vec![b]).unwrap();
        assert_ne!(
            first.provenance.measurements_sha256,
            next.provenance.measurements_sha256
        );
        assert_eq!(
            first.provenance.membership_sha256,
            next.provenance.membership_sha256
        );
    }
}
