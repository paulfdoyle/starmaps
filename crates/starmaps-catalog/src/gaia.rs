//! Bounded-memory normalized Gaia reader. Hipparcos v1 remains independent.
use super::{near, safe_file, sha256_file, unit};
use anyhow::{Context, Result, bail, ensure};
use arrow_array::*;
use arrow_ipc::writer::FileWriter;
use arrow_schema::{DataType, Field, Schema};
use parquet::arrow::arrow_reader::{ParquetRecordBatchReader, ParquetRecordBatchReaderBuilder};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use starmaps_core::{absolute_magnitude, icrs_direction};
use std::{
    collections::{BTreeMap, HashMap},
    fs::{self, File},
    path::Path,
    sync::Arc,
};

const POLICY: &str = "gaia_dr4_static_snr100_flagclear_ruwe14_gof3_unblended_cov_v1";
const RAW: [&str; 23] = [
    "source_id",
    "solution_id",
    "ref_epoch",
    "ra",
    "dec",
    "parallax",
    "parallax_error",
    "parallax_over_error",
    "pmra",
    "pmdec",
    "radial_velocity",
    "phot_g_mean_mag",
    "phot_bp_mean_mag",
    "phot_rp_mean_mag",
    "bp_rp",
    "ruwe",
    "astrometric_params",
    "unreliable_astrometry",
    "unreliable_g_photometry",
    "astrometry_origin",
    "g_photometry_origin",
    "winning_source_id_astro",
    "winning_source_id_phot",
];
const EXTRA: [&str; 10] = [
    "ra_error",
    "dec_error",
    "ra_dec_corr",
    "ra_parallax_corr",
    "dec_parallax_corr",
    "astrometric_gof_al",
    "tentative_parallax_bias",
    "visibility_periods_used",
    "astrometric_sigma5d_max",
    "blended",
];
const REASONS: [&str; 11] = [
    "invalid_direction_or_epoch",
    "invalid_parallax_error_or_snr",
    "flagged_or_unknown_astrometry",
    "non_agis_or_non_6p_solution",
    "winning_identity_mismatch",
    "native_snr_below_100",
    "ruwe_missing_or_above_1_4",
    "gof_missing_or_above_3",
    "blended_or_unknown",
    "missing_or_invalid_position_covariance",
    "missing_bias_or_corrected_snr_below_100",
];

fn col<'a>(b: &'a RecordBatch, name: &str) -> Result<&'a ArrayRef> {
    b.column_by_name(name)
        .with_context(|| format!("Missing {name}"))
}
fn f(b: &RecordBatch, n: &str, i: usize) -> Result<Option<f64>> {
    let a = col(b, n)?;
    if a.is_null(i) {
        return Ok(None);
    }
    if let Some(v) = a.as_any().downcast_ref::<Float64Array>() {
        return Ok(Some(v.value(i)));
    }
    if let Some(v) = a.as_any().downcast_ref::<Float32Array>() {
        return Ok(Some(v.value(i) as f64));
    }
    Ok(integer(b, n, i)?.map(|v| v as f64))
}
fn integer(b: &RecordBatch, n: &str, i: usize) -> Result<Option<i64>> {
    let a = col(b, n)?;
    if a.is_null(i) {
        return Ok(None);
    }
    macro_rules! read {
        ($t:ty) => {
            if let Some(v) = a.as_any().downcast_ref::<$t>() {
                return Ok(Some(v.value(i) as i64));
            }
        };
    }
    read!(Int64Array);
    read!(Int32Array);
    read!(Int16Array);
    read!(Int8Array);
    read!(UInt8Array);
    read!(UInt16Array);
    read!(UInt32Array);
    bail!("Expected exact integer {n}")
}
fn id(b: &RecordBatch, n: &str, i: usize) -> Result<u64> {
    let a = col(b, n)?
        .as_any()
        .downcast_ref::<UInt64Array>()
        .context("Expected uint64 identity")?;
    ensure!(!a.is_null(i), "Null identity");
    Ok(a.value(i))
}
fn s<'a>(b: &'a RecordBatch, n: &str, i: usize) -> Result<&'a str> {
    let a = col(b, n)?
        .as_any()
        .downcast_ref::<StringArray>()
        .context("Expected UTF8")?;
    ensure!(!a.is_null(i), "Null required text {n}");
    Ok(a.value(i))
}
fn boolean(b: &RecordBatch, n: &str, i: usize) -> Result<Option<bool>> {
    let a = col(b, n)?
        .as_any()
        .downcast_ref::<BooleanArray>()
        .context("Expected boolean")?;
    Ok((!a.is_null(i)).then(|| a.value(i)))
}
fn reader(path: &Path) -> Result<(Arc<Schema>, ParquetRecordBatchReader)> {
    let builder = ParquetRecordBatchReaderBuilder::try_new(File::open(path)?)?;
    let schema = builder.schema().clone();
    Ok((schema, builder.with_batch_size(8192).build()?))
}

/// A correlation matrix with unit diagonal is PSD iff its smallest eigenvalue is nonnegative.
pub fn covariance_ok(
    a: Option<f64>,
    b: Option<f64>,
    c: Option<f64>,
    ea: Option<f64>,
    ed: Option<f64>,
) -> bool {
    let (Some(a), Some(b), Some(c), Some(ea), Some(ed)) = (a, b, c, ea, ed) else {
        return false;
    };
    if [a, b, c, ea, ed].iter().any(|v| !v.is_finite())
        || ea <= 0.
        || ed <= 0.
        || [a, b, c].iter().any(|v| v.abs() > 1.)
    {
        return false;
    }
    let p = ((a * a + b * b + c * c) / 3.).sqrt();
    if p == 0. {
        return true;
    }
    let angle = ((a * b * c / (p * p * p)).clamp(-1., 1.)).acos() / 3.;
    1. + 2. * p * (angle + 2. * std::f64::consts::PI / 3.).cos() >= -1e-6
}

fn checks(b: &RecordBatch, i: usize) -> Result<[bool; 11]> {
    let p = f(b, "parallax", i)?;
    let e = f(b, "parallax_error", i)?;
    let sn = f(b, "parallax_over_error", i)?;
    let ratio = p
        .zip(e)
        .filter(|(p, e)| *p > 0. && *e > 0.)
        .map(|(p, e)| p / e);
    let corrected = p
        .zip(f(b, "tentative_parallax_bias", i)?)
        .map(|(p, z)| p - z);
    let corrected_snr = corrected
        .zip(e)
        .filter(|(p, e)| *p > 0. && *e > 0.)
        .map(|(p, e)| p / e);
    let direction = icrs_direction(f(b, "ra", i)?, f(b, "dec", i)?);
    Ok([
        direction.is_some() && f(b, "ref_epoch", i)? == Some(2017.5),
        ratio
            .zip(sn)
            .is_some_and(|(r, s)| (r - s).abs() <= 5e-6 * s.abs()),
        boolean(b, "unreliable_astrometry", i)? == Some(false),
        s(b, "astrometry_origin", i)? == "all_source_astrometry"
            && integer(b, "astrometric_params", i)? == Some(95),
        integer(b, "winning_source_id_astro", i)?
            .is_some_and(|v| v > 0 && v as u64 == id(b, "source_numeric_id", i).unwrap_or(0)),
        ratio.is_some_and(|v| v >= 100.) && sn.is_some_and(|v| v >= 100.),
        f(b, "ruwe", i)?.is_some_and(|v| v > 0. && v <= 1.4),
        f(b, "astrometric_gof_al", i)?.is_some_and(|v| v <= 3.),
        integer(b, "blended", i)? == Some(0),
        covariance_ok(
            f(b, "ra_dec_corr", i)?,
            f(b, "ra_parallax_corr", i)?,
            f(b, "dec_parallax_corr", i)?,
            f(b, "ra_error", i)?,
            f(b, "dec_error", i)?,
        ),
        corrected_snr.is_some_and(|v| v >= 100.),
    ])
}

struct Members {
    reader: ParquetRecordBatchReader,
    batch: Option<RecordBatch>,
    i: usize,
    count: usize,
}
impl Members {
    fn next(&mut self) -> Result<Option<(u64, String, String)>> {
        while self.batch.as_ref().is_none_or(|b| self.i >= b.num_rows()) {
            let Some(b) = self.reader.next() else {
                return Ok(None);
            };
            self.batch = Some(b?);
            self.i = 0;
        }
        let b = self.batch.as_ref().unwrap();
        let i = self.i;
        self.i += 1;
        self.count += 1;
        Ok(Some((
            id(b, "source_numeric_id", i)?,
            s(b, "sample", i)?.to_owned(),
            s(b, "partition", i)?.to_owned(),
        )))
    }
}

pub(super) fn import(input: &Path, output: &Path) -> Result<Value> {
    ensure!(!output.exists(), "Output already exists");
    let manifest_path = input.join("manifest.json");
    let checksum = sha256_file(&manifest_path)?;
    let m: Value = serde_json::from_reader(File::open(&manifest_path)?)?;
    ensure!(
        m["format"] == "starmaps.normalized"
            && m["schema_version"] == 2
            && m["adapter"] == "gaia-dr4-reviewed-v1"
            && m["status"] == "verified_normalized_candidate_only"
            && m["catalogue"] == "Gaia"
            && m["release"] == "DR4",
        "Unsupported Gaia normalized adapter"
    );
    ensure!(
        m["coordinate_frame"] == "ICRS"
            && m["reference_epoch_jyear"] == 2017.5
            && m["epoch_scale"] == "TCB"
            && m["distance_policy"] == POLICY,
        "Unsupported Gaia frame/epoch/policy"
    );
    for (name, info) in m["files"].as_object().context("Missing files")? {
        let path = safe_file(input, name)?;
        ensure!(
            fs::metadata(&path)?.len() == info["bytes"].as_u64().context("Invalid byte count")?
                && sha256_file(&path)? == info["sha256"].as_str().context("Missing checksum")?,
            "Checksum/size mismatch: {name}"
        );
    }
    for name in [
        "records.parquet",
        "memberships.parquet",
        "review_core_ids.txt",
        "source_manifest.json",
        "source_partitions.json",
        "policy.json",
        "review_report.json",
    ] {
        ensure!(
            m["files"].get(name).is_some(),
            "Missing required input {name}"
        );
    }
    ensure!(
        sha256_file(&input.join("source_manifest.json"))? == m["source_snapshot_manifest_sha256"],
        "Source manifest binding mismatch"
    );
    let raw: Value = serde_json::from_reader(File::open(input.join("source_manifest.json"))?)?;
    ensure!(
        raw["table"] == "gaiadr4.gaia_source"
            && raw["status"] == "verified_bounded_selections_candidate_only",
        "Unverified source snapshot"
    );
    ensure!(
        sha256_file(&input.join("source_partitions.json"))?
            == raw["files"]["queries-and-jobs.json"]["sha256"],
        "Source partition binding mismatch"
    );
    let jobs: Value = serde_json::from_reader(File::open(input.join("source_partitions.json"))?)?;
    let mut partitions = HashMap::new();
    for p in jobs["partitions"]
        .as_array()
        .context("Missing partition plan")?
    {
        partitions.insert(
            p["id"].as_str().context("Invalid partition ID")?.to_owned(),
            p.clone(),
        );
    }
    let (schema, mut records) = reader(&input.join("records.parquet"))?;
    let policy: Value = serde_json::from_reader(File::open(input.join("policy.json"))?)?;
    let schema_policy: Value = serde_json::from_str(
        schema
            .metadata()
            .get("policy_json")
            .context("Missing policy provenance")?,
    )?;
    ensure!(
        policy == schema_policy
            && policy["id"] == POLICY
            && policy["minimum_native_snr"] == 100
            && policy["minimum_bias_corrected_snr"] == 100
            && policy["maximum_ruwe"] == 1.4
            && policy["maximum_gof_al"] == 3
            && policy["blended"] == 0
            && policy["correlation_psd_tolerance"] == 1e-6,
        "Unknown/changed quality policy"
    );
    ensure!(
        sha256_file(&input.join("review_report.json"))? == m["review_report_sha256"],
        "Review report binding mismatch"
    );
    let review: Value = serde_json::from_reader(File::open(input.join("review_report.json"))?)?;
    ensure!(
        review["policy"] == policy
            && review["source_manifest_sha256"] == m["source_snapshot_manifest_sha256"]
            && review["eligible_nearby_rows"] == m["reviewed_core_rows"],
        "Review provenance mismatch"
    );
    for (key, value) in [
        ("format", "starmaps.normalized"),
        ("schema_version", "2"),
        ("table", "records"),
        ("adapter", "gaia-dr4-reviewed-v1"),
        ("frame", "ICRS"),
        ("epoch_scale", "TCB"),
        ("distance_policy", POLICY),
    ] {
        ensure!(
            schema.metadata().get(key).map(String::as_str) == Some(value),
            "Invalid Gaia schema metadata {key}"
        );
    }
    ensure!(
        schema.fields().len() == 48,
        "Incomplete/extra Gaia record columns"
    );
    for name in RAW.into_iter().chain(EXTRA) {
        let expected = match name {
            "ref_epoch" => "yr",
            "ra" | "dec" => "deg",
            "parallax"
            | "parallax_error"
            | "ra_error"
            | "dec_error"
            | "tentative_parallax_bias"
            | "astrometric_sigma5d_max" => "mas",
            "pmra" | "pmdec" => "mas / yr",
            "radial_velocity" => "km / s",
            "phot_g_mean_mag" | "phot_bp_mean_mag" | "phot_rp_mean_mag" | "bp_rp" => "mag",
            _ => "1",
        };
        unit(&schema, name, expected)?;
        let field = schema.field_with_name(name)?;
        ensure!(
            field.metadata().get("source_field").map(String::as_str) == Some(name)
                && field.metadata().contains_key("source_metadata_json"),
            "Missing native field provenance {name}"
        );
    }
    unit(&schema, "distance_pc", "pc")?;
    unit(&schema, "linearized_error_pc", "pc")?;
    let mut fields = schema
        .fields()
        .iter()
        .map(|f| f.as_ref().clone())
        .collect::<Vec<_>>();
    for (name, unit) in [
        ("direction_x", "1"),
        ("direction_y", "1"),
        ("direction_z", "1"),
        ("position_x_pc", "pc"),
        ("position_y_pc", "pc"),
        ("position_z_pc", "pc"),
        ("absolute_g_mag", "mag"),
    ] {
        fields.push(
            Field::new(name, DataType::Float64, true)
                .with_metadata(HashMap::from([("unit".into(), unit.into())])),
        );
    }
    fields.extend([
        Field::new("sky_eligible", DataType::Boolean, false),
        Field::new("external_eligible", DataType::Boolean, false),
    ]);
    let mut metadata = schema.metadata().clone();
    metadata.insert("format", "starmaps.import-cache");
    metadata.insert("table", "stars");
    metadata.insert("reference_epoch_jyear", "2017.5");
    metadata.insert("source_manifest_sha256", checksum.clone());
    let cache_schema = Arc::new(Schema::new_with_metadata(fields, metadata));
    let parent = output
        .parent()
        .filter(|p| !p.as_os_str().is_empty())
        .unwrap_or(Path::new("."));
    fs::create_dir_all(parent)?;
    let stage = tempfile::Builder::new()
        .prefix(".staging-")
        .tempdir_in(parent)?;
    let cache = stage.path().join("stars.arrow");
    let mut writer = FileWriter::try_new(File::create(&cache)?, &cache_schema)?;
    let (member_schema, member_reader) = reader(&input.join("memberships.parquet"))?;
    ensure!(
        member_schema.metadata().get("table").map(String::as_str) == Some("memberships")
            && member_schema.fields().len() == 3,
        "Invalid membership schema"
    );
    for n in ["source_numeric_id", "sample", "partition"] {
        unit(&member_schema, n, "1")?;
    }
    let mut members = Members {
        reader: member_reader,
        batch: None,
        i: 0,
        count: 0,
    };
    let mut member = members.next()?;
    let mut rows = 0;
    let mut core = 0;
    let mut sky_count = 0;
    let mut diagnostics = 0;
    let mut previous = 0;
    let mut sample_counts = BTreeMap::<String, usize>::new();
    let mut part_counts = BTreeMap::<String, usize>::new();
    let mut membership_hash = Sha256::new();
    let mut core_hash = Sha256::new();
    for batch in &mut records {
        let batch = batch?;
        for (field, array) in batch.schema().fields().iter().zip(batch.columns()) {
            ensure!(
                field.is_nullable() || array.null_count() == 0,
                "Null required {}",
                field.name()
            );
            if let Some(a) = array.as_any().downcast_ref::<Float64Array>() {
                ensure!(
                    a.iter().flatten().all(|v| v.is_finite()),
                    "Nonfinite native value"
                );
            }
            if let Some(a) = array.as_any().downcast_ref::<Float32Array>() {
                ensure!(
                    a.iter().flatten().all(|v| v.is_finite()),
                    "Nonfinite native value"
                );
            }
        }
        let mut dirs = [Vec::new(), Vec::new(), Vec::new()];
        let mut pos = [Vec::new(), Vec::new(), Vec::new()];
        let mut abs = Vec::new();
        let mut sky = Vec::new();
        let mut ext = Vec::new();
        for i in 0..batch.num_rows() {
            let sid = id(&batch, "source_numeric_id", i)?;
            ensure!(
                sid > previous && sid <= i64::MAX as u64,
                "Duplicate, unordered or invalid Gaia identity"
            );
            previous = sid;
            ensure!(
                integer(&batch, "source_id", i)? == Some(sid as i64)
                    && s(&batch, "source_id_text", i)? == sid.to_string()
                    && s(&batch, "source_key", i)? == format!("gaia/DR4/source_id/{sid}"),
                "Gaia identity mismatch"
            );
            ensure!(
                s(&batch, "catalogue", i)? == "Gaia"
                    && s(&batch, "release", i)? == "DR4"
                    && s(&batch, "source_table", i)? == "gaiadr4.gaia_source",
                "Wrong catalogue identity"
            );
            ensure!(
                f(&batch, "ref_epoch", i)? == Some(2017.5),
                "Unexpected Gaia epoch"
            );
            let in_sky = boolean(&batch, "in_sky_sample", i)? == Some(true);
            let nearby = boolean(&batch, "in_nearby_sample", i)? == Some(true);
            let mut observed = [false, false];
            while member.as_ref().is_some_and(|v| v.0 == sid) {
                let (_, sample, part) = member.as_ref().unwrap();
                let index = match sample.as_str() {
                    "sky" => 0,
                    "nearby" => 1,
                    _ => bail!("Unknown sample"),
                };
                ensure!(!observed[index], "Duplicate sample membership");
                observed[index] = true;
                let p = partitions.get(part).context("Unknown source partition")?;
                ensure!(
                    p["sample"] == *sample && p["axis"] == "source_id",
                    "Wrong partition sample/axis"
                );
                let lo = p["bounds"][0].as_u64().context("Invalid exact ID bound")?;
                let hi = p["bounds"][1].as_u64().context("Invalid exact ID bound")?;
                ensure!(sid >= lo && sid < hi, "Source violates input partition");
                if index == 0 {
                    ensure!(
                        f(&batch, "phot_g_mean_mag", i)?.is_some_and(|v| v <= 12.),
                        "Wrong sky sample selection"
                    );
                } else {
                    ensure!(
                        f(&batch, "parallax", i)?.is_some_and(|v| v >= 10.)
                            && f(&batch, "parallax_over_error", i)?.is_some_and(|v| v >= 10.),
                        "Wrong nearby selection"
                    );
                }
                *sample_counts.entry(sample.clone()).or_default() += 1;
                *part_counts.entry(part.clone()).or_default() += 1;
                member = members.next()?;
            }
            ensure!(
                observed == [in_sky, nearby] && observed.iter().any(|v| *v),
                "Missing/incorrect sample membership"
            );
            let has_diag = boolean(&batch, "has_diagnostics", i)? == Some(true);
            diagnostics += usize::from(has_diag);
            if !has_diag {
                for n in EXTRA {
                    ensure!(col(&batch, n)?.is_null(i), "Unattributed diagnostic value");
                }
            }
            let checks = checks(&batch, i)?;
            let accepted = nearby && checks.iter().all(|v| *v);
            let reason_mask = checks
                .iter()
                .enumerate()
                .fold(0i64, |m, (bit, v)| if *v { m } else { m | (1 << bit) });
            if nearby {
                let label = checks
                    .iter()
                    .position(|v| !*v)
                    .map(|j| REASONS[j])
                    .unwrap_or("core_static_3d");
                ensure!(
                    s(&batch, "review_disposition", i)? == label
                        && integer(&batch, "review_reason_mask", i)? == Some(reason_mask),
                    "Quality disposition/reasons mismatch"
                );
            } else {
                ensure!(
                    s(&batch, "review_disposition", i)? == "not_reviewed_for_3d"
                        && integer(&batch, "review_reason_mask", i)?.is_none(),
                    "Unreviewed source marked as reviewed"
                );
            }
            ensure!(
                boolean(&batch, "external_core_eligible", i)? == Some(accepted),
                "Core policy eligibility mismatch"
            );
            let corrected = f(&batch, "parallax", i)?
                .zip(f(&batch, "tentative_parallax_bias", i)?)
                .map(|(p, z)| p - z);
            let distance = accepted.then(|| 1000. / corrected.unwrap());
            let error = accepted.then(|| {
                1000. * f(&batch, "parallax_error", i).unwrap().unwrap()
                    / corrected.unwrap().powi(2)
            });
            ensure!(
                near(f(&batch, "distance_pc", i)?, distance)
                    && near(f(&batch, "linearized_error_pc", i)?, error),
                "Gaia distance policy mismatch for {sid}: distance {:?}/{distance:?}, sigma {:?}/{error:?}",
                f(&batch, "distance_pc", i)?,
                f(&batch, "linearized_error_pc", i)?
            );
            let direction = icrs_direction(f(&batch, "ra", i)?, f(&batch, "dec", i)?);
            for axis in 0..3 {
                dirs[axis].push(direction.map(|v| v[axis]));
                pos[axis].push(direction.zip(distance).map(|(v, d)| v[axis] * d));
            }
            let g = f(&batch, "phot_g_mean_mag", i)?;
            abs.push(
                if boolean(&batch, "unreliable_g_photometry", i)? == Some(false) {
                    absolute_magnitude(g, distance)
                } else {
                    None
                },
            );
            let sky_ok = direction.is_some() && g.is_some();
            sky.push(sky_ok);
            ext.push(accepted && direction.is_some());
            sky_count += usize::from(sky_ok);
            membership_hash.update(format!("{sid}\n").as_bytes());
            if accepted {
                core += 1;
                core_hash.update(format!("{sid}\n").as_bytes());
            }
            rows += 1;
        }
        let mut arrays = batch.columns().to_vec();
        for values in dirs.into_iter().chain(pos).chain([abs]) {
            arrays.push(Arc::new(Float64Array::from(values)) as ArrayRef);
        }
        arrays.push(Arc::new(BooleanArray::from(sky)));
        arrays.push(Arc::new(BooleanArray::from(ext)));
        writer.write(&RecordBatch::try_new(cache_schema.clone(), arrays)?)?;
    }
    writer.finish()?;
    drop(writer);
    ensure!(
        member.is_none() && members.next()?.is_none(),
        "Orphan membership rows"
    );
    ensure!(
        rows as u64 == m["rows"].as_u64().context("Missing row count")?
            && core as u64
                == m["reviewed_core_rows"]
                    .as_u64()
                    .context("Missing core count")?
            && diagnostics as u64
                == m["diagnostic_rows"]
                    .as_u64()
                    .context("Missing diagnostic count")?,
        "Source/core/diagnostic count mismatch"
    );
    ensure!(
        format!("{:x}", membership_hash.finalize()) == m["membership_sha256"],
        "Source membership hash mismatch"
    );
    let core_digest = format!("{:x}", core_hash.finalize());
    ensure!(
        core_digest == m["core_membership_sha256"]
            && core_digest == sha256_file(&input.join("review_core_ids.txt"))?,
        "Reviewed core membership mismatch"
    );
    for sample in ["sky", "nearby"] {
        ensure!(
            sample_counts.get(sample).copied().unwrap_or(0) as u64
                == m["sample_rows"][sample]
                    .as_u64()
                    .context("Missing sample count")?,
            "Incomplete sample membership"
        );
    }
    for (name, p) in partitions {
        ensure!(
            part_counts.get(&name).copied().unwrap_or(0) as u64
                == p["expected_rows"]
                    .as_u64()
                    .context("Invalid planned count")?,
            "Incomplete original partition"
        );
    }
    ensure!(
        sha256_file(&manifest_path)? == checksum,
        "Manifest changed during import"
    );
    let report = json!({"format":"starmaps.import-cache","schema_version":2,"adapter":"gaia-dr4-reviewed-v1","catalogue":"Gaia","release":"DR4",
        "status":"verified_import_candidate_only","rows":rows,"sky_eligible_rows":sky_count,"external_eligible_rows":core,
        "sample_rows":sample_counts,"diagnostic_rows":diagnostics,"source_manifest_sha256":checksum,"cache_sha256":sha256_file(&cache)?,
        "core_membership_sha256":core_digest,"frame":"ICRS","reference_epoch_jyear":2017.5,"epoch_scale":"TCB","band":"GaiaG",
        "distance_policy":POLICY,"runtime_catalog_changed":false,"importer_binary_sha256":sha256_file(&std::env::current_exe()?)?,
        "limitations":["Static native epoch; no propagation or renderer activation.","All normalized native values retained in cache; G is not Johnson V.","Formal errors exclude tentative-bias/calibration/model uncertainty."]});
    fs::write(
        stage.path().join("verification.json"),
        serde_json::to_string_pretty(&report)? + "\n",
    )?;
    fs::rename(stage.path(), output)?;
    Ok(report)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn correlation_psd_is_checked_not_just_individual_bounds() {
        assert!(covariance_ok(
            Some(0.),
            Some(0.),
            Some(0.),
            Some(1.),
            Some(1.)
        ));
        assert!(!covariance_ok(
            Some(0.9),
            Some(0.9),
            Some(-0.9),
            Some(1.),
            Some(1.)
        ));
        assert!(!covariance_ok(None, Some(0.), Some(0.), Some(1.), Some(1.)));
        assert!(!covariance_ok(
            Some(0.),
            Some(0.),
            Some(0.),
            Some(0.),
            Some(1.)
        ));
    }
}
