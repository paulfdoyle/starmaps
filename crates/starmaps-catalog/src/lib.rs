//! Read and validate normalized Parquet measurements; build a separate Arrow cache.
pub mod distance_quality;

use anyhow::{Context, Result, ensure};
use arrow_array::{
    Array, ArrayRef, BooleanArray, Float64Array, Int64Array, RecordBatch, StringArray, UInt64Array,
};
use arrow_ipc::writer::FileWriter;
use arrow_schema::{DataType, Field, Schema};
use parquet::arrow::arrow_reader::ParquetRecordBatchReaderBuilder;
use serde::Deserialize;
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use starmaps_core::{absolute_magnitude, icrs_direction, inverse_parallax_pc};
use std::{
    collections::{BTreeMap, HashMap, HashSet},
    fs::{self, File},
    io::Read,
    path::{Component, Path},
    sync::Arc,
};

const TABLES: [&str; 6] = [
    "sources",
    "identifiers",
    "astrometry",
    "photometry",
    "distances",
    "source_measurements",
];
const BANDS: [&str; 4] = ["JohnsonV", "HipparcosHp", "TychoBT", "TychoVT"];
mod gaia;
pub use gaia::covariance_ok as gaia_position_covariance_ok;
pub mod structure;
pub mod bulk_progress;
pub mod archive;

#[derive(Deserialize)]
struct TableInfo {
    file: String,
    rows: usize,
    sha256: String,
    bytes: u64,
}

#[derive(Deserialize)]
struct Manifest {
    format: String,
    schema_version: u32,
    status: String,
    rows: usize,
    catalogue: String,
    release: String,
    coordinate_frame: String,
    reference_epoch_jyear: f64,
    distance_policy: String,
    membership_sha256: String,
    tables: BTreeMap<String, TableInfo>,
    ancillary_files: BTreeMap<String, String>,
}

pub fn sha256_file(path: &Path) -> Result<String> {
    let mut file = File::open(path)?;
    let mut hash = Sha256::new();
    let mut buffer = [0u8; 65536];
    loop {
        let n = file.read(&mut buffer)?;
        if n == 0 {
            break;
        }
        hash.update(&buffer[..n]);
    }
    Ok(format!("{:x}", hash.finalize()))
}

fn safe_file(root: &Path, name: &str) -> Result<std::path::PathBuf> {
    ensure!(
        Path::new(name).components().count() == 1
            && matches!(
                Path::new(name).components().next(),
                Some(Component::Normal(_))
            ),
        "Invalid manifest filename"
    );
    Ok(root.join(name))
}

fn text<'a>(batch: &'a RecordBatch, name: &str) -> Result<&'a StringArray> {
    batch
        .column_by_name(name)
        .context(format!("Missing {name}"))?
        .as_any()
        .downcast_ref()
        .context(format!("Expected UTF8 {name}"))
}
fn floats<'a>(batch: &'a RecordBatch, name: &str) -> Result<&'a Float64Array> {
    batch
        .column_by_name(name)
        .context(format!("Missing {name}"))?
        .as_any()
        .downcast_ref()
        .context(format!("Expected float64 {name}"))
}
fn opt_float(batch: &RecordBatch, name: &str, i: usize) -> Result<Option<f64>> {
    let a = floats(batch, name)?;
    Ok((!a.is_null(i)).then(|| a.value(i)))
}
fn opt_text(batch: &RecordBatch, name: &str, i: usize) -> Result<Option<String>> {
    let a = text(batch, name)?;
    Ok((!a.is_null(i)).then(|| a.value(i).to_owned()))
}
fn key(batch: &RecordBatch, i: usize) -> Result<String> {
    opt_text(batch, "source_key", i)?.context("Null source key")
}
fn unit(schema: &Schema, column: &str, expected: &str) -> Result<()> {
    let field = schema.field_with_name(column)?;
    ensure!(
        field.metadata().get("unit").map(String::as_str) == Some(expected),
        "Wrong unit for {column}; expected {expected}"
    );
    Ok(())
}

fn read_rows(
    root: &Path,
    info: &TableInfo,
    name: &str,
    mut consume: impl FnMut(&RecordBatch, usize) -> Result<()>,
) -> Result<()> {
    let reader =
        ParquetRecordBatchReaderBuilder::try_new(File::open(safe_file(root, &info.file)?)?)?;
    let schema = reader.schema();
    for (key, value) in [
        ("format", "starmaps.normalized"),
        ("schema_version", "1"),
        ("table", name),
    ] {
        ensure!(
            schema.metadata().get(key).map(String::as_str) == Some(value),
            "Invalid schema metadata {name}.{key}"
        );
    }
    unit(schema, "source_key", "1")?;
    let required = match name {
        "astrometry" => vec![
            ("ra_deg", "deg"),
            ("dec_deg", "deg"),
            ("reference_epoch_jyear", "yr"),
            ("parallax_mas", "mas"),
            ("parallax_error_mas", "mas"),
            ("pm_ra_cosdec_mas_per_year", "mas/yr"),
            ("pm_dec_mas_per_year", "mas/yr"),
        ],
        "photometry" => vec![("magnitude", "mag"), ("error_mag", "mag")],
        "distances" => {
            ensure!(
                schema.metadata().get("policy").map(String::as_str)
                    == Some("inverse_parallax_snr10_v1"),
                "Unknown distance policy"
            );
            vec![("distance_pc", "pc"), ("linearized_error_pc", "pc")]
        }
        "source_measurements" => {
            ensure!(
                schema.fields().len() == 79,
                "Expected all 78 native measurements"
            );
            for (i, field) in schema.fields().iter().skip(1).enumerate() {
                let metadata: Value = serde_json::from_str(
                    field
                        .metadata()
                        .get("source_metadata_json")
                        .context("Missing native field metadata")?,
                )?;
                ensure!(
                    metadata["source_field"] == format!("H{i}"),
                    "Missing/reordered native field H{i}"
                );
            }
            vec![
                ("RAdeg", "deg"),
                ("DEdeg", "deg"),
                ("Plx", "mas"),
                ("Vmag", "mag"),
            ]
        }
        _ => vec![],
    };
    for (column, expected) in required {
        unit(schema, column, expected)?;
    }
    let mut count = 0;
    for batch in reader.with_batch_size(8192).build()? {
        let batch = batch?;
        for (field, array) in batch.schema().fields().iter().zip(batch.columns()) {
            ensure!(
                field.is_nullable() || array.null_count() == 0,
                "Null in required {}.{}",
                name,
                field.name()
            );
            if let Some(values) = array.as_any().downcast_ref::<Float64Array>() {
                ensure!(
                    values.iter().flatten().all(|v| v.is_finite()),
                    "Nonfinite {}.{}",
                    name,
                    field.name()
                );
            }
        }
        for i in 0..batch.num_rows() {
            consume(&batch, i).with_context(|| format!("{name} row {}", count + i))?;
        }
        count += batch.num_rows();
    }
    ensure!(count == info.rows, "Row count mismatch for {name}");
    Ok(())
}

#[derive(Default)]
struct Astrometry {
    ra: Option<f64>,
    dec: Option<f64>,
    plx: Option<f64>,
    error: Option<f64>,
    extra: [Option<f64>; 6],
}
#[derive(Default)]
struct Distance {
    pc: Option<f64>,
    error: Option<f64>,
    status: String,
}
#[derive(Default)]
struct Photo {
    value: Option<f64>,
    error: Option<f64>,
    scope: String,
    component: Option<String>,
    flag: Option<String>,
    statistic: String,
    source_field: String,
    code: Option<String>,
}
#[derive(Default)]
struct Source {
    id: u64,
    astrometry: Option<Astrometry>,
    distance: Option<Distance>,
    photos: HashMap<String, Photo>,
}

fn near(left: Option<f64>, right: Option<f64>) -> bool {
    match (left, right) {
        (None, None) => true,
        (Some(a), Some(b)) => (a - b).abs() <= 1e-12 * a.abs().max(b.abs()).max(1.0),
        _ => false,
    }
}
fn status(p: Option<f64>, error: Option<f64>) -> &'static str {
    match (p, error) {
        (None, _) => "missing_parallax",
        (Some(p), _) if p <= 0.0 => "nonpositive_parallax",
        (_, None) => "missing_or_invalid_error",
        (_, Some(e)) if e <= 0.0 => "missing_or_invalid_error",
        (Some(p), Some(e)) if p / e < 10.0 => "low_snr",
        _ => "accepted_snr10",
    }
}
fn scope(flag: Option<&str>) -> (&str, Option<&str>) {
    match flag {
        Some("*") => ("combined", None),
        Some("-") => ("multiple_uncorrected", None),
        Some(s) if s.len() == 1 && s.as_bytes()[0].is_ascii_uppercase() => ("component", Some(s)),
        _ => ("unspecified", None),
    }
}

/// Import normalized measurements into a NEW cache directory, or fail atomically.
pub fn import_catalogue(input: &Path, output: &Path) -> Result<Value> {
    ensure!(
        !output.exists(),
        "Output already exists; choose a new candidate directory"
    );
    let manifest_path = input.join("manifest.json");
    let header: Value = serde_json::from_reader(File::open(&manifest_path)?)?;
    if header["schema_version"] == 2 {
        return gaia::import(input, output);
    }
    let input_checksum = sha256_file(&manifest_path)?;
    let manifest: Manifest = serde_json::from_reader(File::open(&manifest_path)?)?;
    ensure!(
        manifest.format == "starmaps.normalized" && manifest.schema_version == 1,
        "Unsupported normalized format/version"
    );
    ensure!(
        manifest.status == "verified_normalized_candidate_only",
        "Input has not passed normalization verification"
    );
    ensure!(
        manifest.catalogue == "I/239" && manifest.release == "ESA1997",
        "First importer supports Hipparcos ESA1997 only"
    );
    ensure!(
        manifest.coordinate_frame == "ICRS" && manifest.reference_epoch_jyear == 1991.25,
        "Unsupported frame/epoch"
    );
    ensure!(
        manifest.distance_policy == "inverse_parallax_snr10_v1",
        "Unsupported distance policy"
    );
    ensure!(
        manifest.rows == 118218
            && manifest.membership_sha256
                == "28fe5260c7ccdfba96d1167aca50be76e617dfc8d6d6ba4f198a70c6c6cf2793",
        "Incomplete/unexpected Hipparcos identity set"
    );
    ensure!(
        manifest.tables.len() == TABLES.len(),
        "Unexpected table set"
    );
    for name in TABLES {
        let info = manifest
            .tables
            .get(name)
            .context(format!("Missing table {name}"))?;
        let path = safe_file(input, &info.file)?;
        ensure!(
            fs::metadata(&path)?.len() == info.bytes && sha256_file(&path)? == info.sha256,
            "Checksum/size mismatch: {name}"
        );
    }
    for (name, checksum) in &manifest.ancillary_files {
        ensure!(
            sha256_file(&safe_file(input, name)?)? == *checksum,
            "Ancillary checksum mismatch: {name}"
        );
    }
    let mut sources: HashMap<String, Source> = HashMap::new();
    let mut ids = HashSet::new();
    read_rows(input, &manifest.tables["sources"], "sources", |batch, i| {
        let key = key(batch, i)?;
        let id_array = batch
            .column_by_name("source_numeric_id")
            .context("Missing numeric ID")?
            .as_any()
            .downcast_ref::<UInt64Array>()
            .context("Source ID must be uint64")?;
        ensure!(!id_array.is_null(i), "Null source ID");
        let id = id_array.value(i);
        ensure!(id > 0 && ids.insert(id), "Duplicate/invalid source ID");
        ensure!(
            text(batch, "catalogue")?.value(i) == "I/239"
                && text(batch, "release")?.value(i) == "ESA1997"
                && text(batch, "source_table")?.value(i) == "hip_main.dat",
            "Wrong source identity"
        );
        ensure!(
            text(batch, "source_id")?.value(i) == id.to_string()
                && key == format!("hipparcos/1997/HIP/{id}"),
            "Source key/ID mismatch"
        );
        ensure!(
            sources
                .insert(
                    key,
                    Source {
                        id,
                        ..Default::default()
                    }
                )
                .is_none(),
            "Duplicate source key"
        );
        Ok(())
    })?;
    ensure!(sources.len() == manifest.rows, "Incomplete sources");
    let mut sorted: Vec<u64> = ids.into_iter().collect();
    sorted.sort_unstable();
    let canonical = sorted
        .iter()
        .map(|id| format!("{id}\n"))
        .collect::<String>();
    ensure!(
        format!("{:x}", Sha256::digest(canonical.as_bytes())) == manifest.membership_sha256,
        "Actual HIP membership mismatch"
    );
    read_rows(
        input,
        &manifest.tables["astrometry"],
        "astrometry",
        |batch, i| {
            let source = sources
                .get_mut(&key(batch, i)?)
                .context("Orphan astrometry")?;
            ensure!(source.astrometry.is_none(), "Duplicate astrometry");
            ensure!(
                opt_float(batch, "reference_epoch_jyear", i)? == Some(1991.25),
                "Unexpected epoch"
            );
            let a = Astrometry {
                ra: opt_float(batch, "ra_deg", i)?,
                dec: opt_float(batch, "dec_deg", i)?,
                plx: opt_float(batch, "parallax_mas", i)?,
                error: opt_float(batch, "parallax_error_mas", i)?,
                extra: [
                    opt_float(batch, "pm_ra_cosdec_mas_per_year", i)?,
                    opt_float(batch, "pm_dec_mas_per_year", i)?,
                    opt_float(batch, "ra_cosdec_error_mas", i)?,
                    opt_float(batch, "dec_error_mas", i)?,
                    opt_float(batch, "pm_ra_error_mas_per_year", i)?,
                    opt_float(batch, "pm_dec_error_mas_per_year", i)?,
                ],
            };
            ensure!(
                a.ra.is_some() == a.dec.is_some()
                    && (a.ra.is_none() || icrs_direction(a.ra, a.dec).is_some()),
                "Invalid/mixed coordinate pair"
            );
            source.astrometry = Some(a);
            Ok(())
        },
    )?;
    read_rows(
        input,
        &manifest.tables["distances"],
        "distances",
        |batch, i| {
            let source = sources
                .get_mut(&key(batch, i)?)
                .context("Orphan distance")?;
            ensure!(source.distance.is_none(), "Duplicate distance");
            source.distance = Some(Distance {
                pc: opt_float(batch, "distance_pc", i)?,
                error: opt_float(batch, "linearized_error_pc", i)?,
                status: text(batch, "status")?.value(i).to_owned(),
            });
            Ok(())
        },
    )?;
    read_rows(
        input,
        &manifest.tables["photometry"],
        "photometry",
        |batch, i| {
            let source = sources
                .get_mut(&key(batch, i)?)
                .context("Orphan photometry")?;
            let band = text(batch, "band")?.value(i);
            ensure!(BANDS.contains(&band), "Unknown band");
            let photo = Photo {
                value: opt_float(batch, "magnitude", i)?,
                error: opt_float(batch, "error_mag", i)?,
                scope: text(batch, "scope")?.value(i).to_owned(),
                flag: opt_text(batch, "scope_flag", i)?,
                component: opt_text(batch, "component_label", i)?,
                statistic: text(batch, "statistic")?.value(i).to_owned(),
                source_field: text(batch, "source_field")?.value(i).to_owned(),
                code: opt_text(batch, "magnitude_source_code", i)?,
            };
            let (expected, component) = scope(photo.flag.as_deref());
            ensure!(
                photo.scope == expected && photo.component.as_deref() == component,
                "Incorrect component/system scope"
            );
            ensure!(
                source.photos.insert(band.to_owned(), photo).is_none(),
                "Duplicate band"
            );
            Ok(())
        },
    )?;
    let mut identifiers = HashSet::new();
    read_rows(
        input,
        &manifest.tables["identifiers"],
        "identifiers",
        |batch, i| {
            let key = key(batch, i)?;
            ensure!(sources.contains_key(&key), "Orphan identifier");
            ensure!(
                identifiers.insert((
                    key,
                    text(batch, "namespace")?.value(i).to_owned(),
                    text(batch, "value")?.value(i).to_owned()
                )),
                "Duplicate identifier"
            );
            Ok(())
        },
    )?;
    let mut raw_keys = HashSet::new();
    read_rows(
        input,
        &manifest.tables["source_measurements"],
        "source_measurements",
        |batch, i| {
            let key = key(batch, i)?;
            ensure!(raw_keys.insert(key.clone()), "Duplicate native row");
            let source = sources.get(&key).context("Orphan native row")?;
            let a = source
                .astrometry
                .as_ref()
                .context("Missing astrometry row")?;
            for (name, value) in [
                ("RAdeg", a.ra),
                ("DEdeg", a.dec),
                ("Plx", a.plx),
                ("e_Plx", a.error),
            ] {
                ensure!(
                    opt_float(batch, name, i)? == value,
                    "Native astrometry mismatch: {name}"
                );
            }
            for (name, value) in ["pmRA", "pmDE", "e_RAdeg", "e_DEdeg", "e_pmRA", "e_pmDE"]
                .into_iter()
                .zip(a.extra)
            {
                ensure!(
                    opt_float(batch, name, i)? == value,
                    "Native astrometry mismatch: {name}"
                );
            }
            for name in ["HIP", "HIP_repeat"] {
                let column = batch
                    .column_by_name(name)
                    .context("Missing HIP")?
                    .as_any()
                    .downcast_ref::<Int64Array>()
                    .context("Native HIP must be int64")?;
                ensure!(
                    !column.is_null(i) && column.value(i) as u64 == source.id,
                    "Native ID mismatch"
                );
            }
            for (band, value_field, error_field, flag_field, statistic) in [
                ("JohnsonV", "Vmag", None, "CombMag", "catalogue_value"),
                ("HipparcosHp", "Hpmag", Some("e_Hpmag"), "m_Hpmag", "median"),
                ("TychoBT", "BTmag", Some("e_BTmag"), "m_BTmag", "mean"),
                ("TychoVT", "VTmag", Some("e_VTmag"), "m_BTmag", "mean"),
            ] {
                let photo = source.photos.get(band).context("Missing source band")?;
                let error = if let Some(name) = error_field {
                    opt_float(batch, name, i)?
                } else {
                    None
                };
                ensure!(
                    photo.value == opt_float(batch, value_field, i)?
                        && photo.error == error
                        && photo.flag == opt_text(batch, flag_field, i)?
                        && photo.statistic == statistic
                        && photo.source_field == value_field,
                    "Native photometry mismatch: {band}"
                );
                let code = if band == "JohnsonV" {
                    opt_text(batch, "r_Vmag", i)?
                } else {
                    None
                };
                ensure!(photo.code == code, "Photometric source code mismatch");
            }
            for name in ["HIP", "HD", "BD", "CoD", "CPD"] {
                let value = if name == "HIP" || name == "HD" {
                    let array = batch
                        .column_by_name(name)
                        .context("Missing native identifier")?
                        .as_any()
                        .downcast_ref::<Int64Array>()
                        .context("Native numeric identifier must be int64")?;
                    (!array.is_null(i)).then(|| array.value(i).to_string())
                } else {
                    opt_text(batch, name, i)?
                };
                if let Some(value) = value {
                    ensure!(
                        identifiers.remove(&(key.clone(), name.to_owned(), value)),
                        "Missing/changed native identifier"
                    );
                }
            }
            Ok(())
        },
    )?;
    ensure!(
        raw_keys.len() == sources.len() && identifiers.is_empty(),
        "Incomplete raw rows or unexpected identifiers"
    );
    let mut ordered: Vec<_> = sources.into_iter().collect();
    ordered.sort_unstable_by_key(|(_, source)| source.id);
    let mut keys = Vec::new();
    let mut numeric_ids = Vec::new();
    let mut vmag = Vec::new();
    let mut vscope = Vec::new();
    let mut directions = [Vec::new(), Vec::new(), Vec::new()];
    let mut positions = [Vec::new(), Vec::new(), Vec::new()];
    let mut distances = Vec::new();
    let mut absolute_v = Vec::new();
    let mut sky_eligible = Vec::new();
    let mut external_eligible = Vec::new();
    let mut counts = BTreeMap::<String, usize>::new();
    for (key, source) in ordered {
        let a = source.astrometry.context("Missing astrometry")?;
        let d = source.distance.context("Missing distance")?;
        ensure!(source.photos.len() == 4, "Missing bands");
        let v = &source.photos["JohnsonV"];
        let expected = inverse_parallax_pc(a.plx, a.error);
        let expected_error = expected
            .zip(a.error)
            .zip(a.plx)
            .map(|((_, e), p)| 1000.0 * e / (p * p));
        ensure!(
            near(d.pc, expected)
                && near(d.error, expected_error)
                && d.status == status(a.plx, a.error),
            "Distance policy mismatch for {key}"
        );
        let direction = icrs_direction(a.ra, a.dec);
        for axis in 0..3 {
            directions[axis].push(direction.map(|point| point[axis]));
            positions[axis].push(direction.zip(expected).map(|(point, pc)| point[axis] * pc));
        }
        let sky = direction.is_some() && v.value.is_some();
        let external = sky && expected.is_some();
        *counts.entry(d.status).or_default() += 1;
        keys.push(key);
        numeric_ids.push(source.id);
        vmag.push(v.value);
        vscope.push(v.scope.clone());
        distances.push(expected);
        absolute_v.push(absolute_magnitude(v.value, expected));
        sky_eligible.push(sky);
        external_eligible.push(external);
    }
    let mut fields = vec![
        Field::new("source_key", DataType::Utf8, false),
        Field::new("source_numeric_id", DataType::UInt64, false),
    ];
    let mut arrays: Vec<ArrayRef> = vec![
        Arc::new(StringArray::from(keys)),
        Arc::new(UInt64Array::from(numeric_ids)),
    ];
    for (name, values, unit) in [
        ("direction_x", directions[0].clone(), "1"),
        ("direction_y", directions[1].clone(), "1"),
        ("direction_z", directions[2].clone(), "1"),
        ("position_x_pc", positions[0].clone(), "pc"),
        ("position_y_pc", positions[1].clone(), "pc"),
        ("position_z_pc", positions[2].clone(), "pc"),
        ("distance_pc", distances, "pc"),
        ("v_mag", vmag, "mag"),
        ("absolute_v_mag", absolute_v, "mag"),
    ] {
        fields.push(
            Field::new(name, DataType::Float64, true)
                .with_metadata(HashMap::from([("unit".to_owned(), unit.to_owned())])),
        );
        arrays.push(Arc::new(Float64Array::from(values)));
    }
    fields.extend([
        Field::new("v_scope", DataType::Utf8, false),
        Field::new("sky_eligible", DataType::Boolean, false),
        Field::new("external_eligible", DataType::Boolean, false),
    ]);
    let sky_count = sky_eligible.iter().filter(|v| **v).count();
    let external_count = external_eligible.iter().filter(|v| **v).count();
    arrays.extend([
        Arc::new(StringArray::from(vscope)) as ArrayRef,
        Arc::new(BooleanArray::from(sky_eligible)),
        Arc::new(BooleanArray::from(external_eligible)),
    ]);
    let schema = Arc::new(Schema::new_with_metadata(
        fields,
        HashMap::from([
            ("format".to_owned(), "starmaps.import-cache".to_owned()),
            ("schema_version".to_owned(), "1".to_owned()),
            ("frame".to_owned(), "ICRS".to_owned()),
            ("reference_epoch_jyear".to_owned(), "1991.25".to_owned()),
            ("distance_policy".to_owned(), manifest.distance_policy),
        ]),
    ));
    let batch = RecordBatch::try_new(schema.clone(), arrays)?;
    let parent = output
        .parent()
        .filter(|p| !p.as_os_str().is_empty())
        .unwrap_or(Path::new("."));
    fs::create_dir_all(parent)?;
    let stage = tempfile::Builder::new()
        .prefix(".staging-")
        .tempdir_in(parent)?;
    let cache_path = stage.path().join("stars.arrow");
    let mut writer = FileWriter::try_new(File::create(&cache_path)?, &schema)?;
    writer.write(&batch)?;
    writer.finish()?;
    drop(writer);
    ensure!(
        sha256_file(&manifest_path)? == input_checksum,
        "Input manifest changed during import"
    );
    let report = json!({"format":"starmaps.import-cache", "schema_version":1, "status":"verified_import_candidate_only", "runtime_catalog_changed":false,
        "rows":batch.num_rows(), "sky_eligible_rows":sky_count, "external_eligible_rows":external_count,
        "distance_status_counts":counts, "source_manifest_sha256":input_checksum, "cache_sha256":sha256_file(&cache_path)?,
        "importer_version":env!("CARGO_PKG_VERSION"), "importer_binary_sha256":sha256_file(&std::env::current_exe()?)?,
        "frame":"ICRS", "reference_epoch_jyear":1991.25, "band":"JohnsonV", "distance_policy":"inverse_parallax_snr10_v1",
        "limitations":["Native epoch; no propagation or renderer integration.","SNR-screened inverse parallax is not a validated distance posterior.","Source records, not merged physical components; combined flux is never split or summed."]});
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
    fn preserves_large_ids_and_distinguishes_components() {
        let id: u64 = serde_json::from_str("9007199254740993").unwrap();
        assert_eq!(UInt64Array::from(vec![id]).value(0), 9007199254740993);
        assert_eq!(scope(Some("*")), ("combined", None));
        assert_eq!(scope(Some("B")), ("component", Some("B")));
        assert_eq!(scope(None), ("unspecified", None));
    }
    #[test]
    fn forbids_manifest_path_traversal() {
        assert!(safe_file(Path::new("."), "../stars.parquet").is_err());
        assert!(safe_file(Path::new("."), "/tmp/data").is_err());
    }
}
