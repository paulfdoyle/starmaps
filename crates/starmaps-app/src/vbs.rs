//! Verified Gaia very-bright astrometry with explicitly labelled Hipparcos V fallback.
use super::*;
use arrow_array::{Int16Array, Int32Array};
use serde::Deserialize;
use std::collections::HashSet;

const PRODUCT: &str = "gaiadr4.bright_source_astrometry";
const ALIAS: &str = "6053808308391810048";
const CANONICAL: &str = "6053808308391809920";

#[derive(Debug, Default, Serialize)]
pub struct SupplementSummary {
    pub native_rows: usize,
    pub distinct_targets: usize,
    pub alias_rows_suppressed: usize,
    pub existing_main_rows_kept: usize,
    pub added_sky_only: usize,
    pub added_ids: Vec<String>,
    pub main_match_ids: Vec<String>,
    pub manifest: String,
}
#[derive(Clone, Deserialize)]
struct Photometry {
    value: f64,
    unit: String,
    band: String,
    source: String,
    source_id: String,
    field: String,
    scope: String,
    statistic: String,
    role: String,
}
#[derive(Clone, Deserialize)]
struct Record {
    source_id: String,
    source_product: String,
    hip_id: String,
    name: String,
    alias_of: Option<String>,
    ra_deg: f64,
    dec_deg: f64,
    ref_epoch_jyear: f64,
    frame: String,
    epoch_scale: String,
    matched_source_id: Option<String>,
    native_parallax_mas: Option<f64>,
    astrometric_params: i64,
    approved_distance_pc: Option<f64>,
    distance_policy: String,
    photometry: Option<Photometry>,
    fallback_spectrum: Option<String>,
    fallback_bv: Option<f64>,
}
#[derive(Deserialize)]
struct Payload {
    format: String,
    version: u32,
    source_product: String,
    frame: String,
    epoch_scale: String,
    units: HashMap<String, String>,
    rows: Vec<Record>,
}

fn integer(batch: &RecordBatch, field: &str, row: usize) -> Result<Option<i64>> {
    let a = batch
        .column_by_name(field)
        .context("Missing native integer")?;
    if a.is_null(row) {
        return Ok(None);
    }
    if let Some(v) = a.as_any().downcast_ref::<Int64Array>() {
        return Ok(Some(v.value(row)));
    }
    if let Some(v) = a.as_any().downcast_ref::<Int32Array>() {
        return Ok(Some(v.value(row) as i64));
    }
    if let Some(v) = a.as_any().downcast_ref::<Int16Array>() {
        return Ok(Some(v.value(row) as i64));
    }
    anyhow::bail!("Expected exact integer {field}")
}

pub(super) fn attach(catalogue: &mut Catalogue, descriptor: &Value) -> Result<()> {
    let manifest_path = Path::new(str_field(descriptor, "manifest")?);
    check_hash(manifest_path, str_field(descriptor, "manifest_sha256")?)?;
    let root = manifest_path
        .parent()
        .context("Missing supplement directory")?;
    let manifest: Value = serde_json::from_slice(&fs::read(manifest_path)?)?;
    ensure!(
        manifest["format"] == "starmaps.gaia-vbs-snapshot"
            && manifest["version"] == 2
            && manifest["status"] == "verified_sky_supplement"
            && manifest["source_table"] == PRODUCT,
        "Unsupported/unverified VBS snapshot"
    );
    ensure!(
        manifest["native_rows"] == 49
            && manifest["distinct_targets"] == 48
            && manifest["native_fields"] == 62,
        "Incomplete VBS manifest"
    );
    let files = manifest["files"].as_object().context("Missing VBS files")?;
    for (name, info) in files {
        ensure!(
            Path::new(name).components().count() == 1
                && Path::new(name).file_name().and_then(|n| n.to_str()) == Some(name),
            "Invalid VBS filename"
        );
        let path = root.join(name);
        check_hash(&path, str_field(info, "sha256")?)?;
        ensure!(
            Some(path.metadata()?.len()) == info["bytes"].as_u64(),
            "Truncated VBS file"
        );
    }
    for name in [
        "native.arrow",
        "native.ecsv.gz",
        "full.vot",
        "sky-records.json",
        "hipparcos-native.parquet",
        "lookup.json",
    ] {
        ensure!(files.contains_key(name), "Missing required VBS file {name}");
    }
    let payload: Payload = serde_json::from_slice(&fs::read(root.join("sky-records.json"))?)?;
    ensure!(
        payload.format == "starmaps.sky-supplement"
            && payload.version == 1
            && payload.source_product == PRODUCT
            && payload.frame == "ICRS"
            && payload.epoch_scale == "TCB",
        "Wrong VBS frame/format/epoch scale"
    );
    for (name, unit) in [
        ("ra_deg", "deg"),
        ("dec_deg", "deg"),
        ("ref_epoch_jyear", "yr"),
        ("native_parallax_mas", "mas"),
        ("approved_distance_pc", "pc"),
        ("fallback_bv", "mag"),
    ] {
        ensure!(
            payload.units.get(name).map(String::as_str) == Some(unit),
            "Wrong VBS runtime unit {name}"
        );
    }
    let lookup: Value = serde_json::from_slice(&fs::read(root.join("lookup.json"))?)?;
    let lookup = lookup["rows"]
        .as_object()
        .context("Missing independent VBS identity list")?;
    let rows: HashMap<_, _> = payload
        .rows
        .iter()
        .map(|r| (r.source_id.as_str(), r))
        .collect();
    ensure!(
        rows.len() == 49 && payload.rows.len() == 49 && lookup.len() == 49,
        "Incomplete/duplicate VBS runtime rows"
    );
    ensure!(
        lookup.keys().all(|id| rows.contains_key(id.as_str())),
        "VBS identity membership mismatch"
    );
    let reader = FileReader::try_new(File::open(root.join("native.arrow"))?, None)?;
    let schema = reader.schema();
    ensure!(
        schema.fields().len() == 62
            && schema.metadata().get("frame").map(String::as_str) == Some("ICRS")
            && schema.metadata().get("epoch_scale").map(String::as_str) == Some("TCB"),
        "Native VBS schema mismatch"
    );
    let names: HashMap<_, _> = schema
        .fields()
        .iter()
        .map(|f| (f.name().to_lowercase(), f.name().clone()))
        .collect();
    for (name, unit) in [
        ("ra", "deg"),
        ("dec", "deg"),
        ("ref_epoch", "yr"),
        ("parallax", "mas"),
        ("parallax_error", "mas"),
        ("pmra", "mas / yr"),
        ("pmdec", "mas / yr"),
    ] {
        let name = names.get(name).context("Missing native VBS field")?;
        ensure!(
            schema
                .field_with_name(name)?
                .metadata()
                .get("unit")
                .map(String::as_str)
                == Some(unit),
            "Native VBS unit mismatch {name}"
        );
    }
    let mut seen = HashSet::new();
    for batch in reader {
        let b = batch?;
        for i in 0..b.num_rows() {
            let id = integer(&b, &names["source_id"], i)?
                .context("Null VBS ID")?
                .to_string();
            ensure!(seen.insert(id.clone()), "Duplicate native VBS ID");
            let row = rows
                .get(id.as_str())
                .context("Native VBS row missing from runtime")?;
            for (name, actual) in [
                ("ra", row.ra_deg),
                ("dec", row.dec_deg),
                ("ref_epoch", row.ref_epoch_jyear),
            ] {
                ensure!(
                    numeric(&b, &names[name], i)? == Some(actual),
                    "Native/runtime VBS astrometry mismatch {id} {name}"
                );
            }
            let matched = integer(&b, &names["matched_source_id"], i)?
                .filter(|v| *v > 0)
                .map(|v| v.to_string());
            ensure!(
                row.matched_source_id == matched
                    && row.native_parallax_mas == numeric(&b, &names["parallax"], i)?
                    && Some(row.astrometric_params)
                        == integer(&b, &names["astrometric_params"], i)?,
                "Native VBS measurement changed"
            );
            ensure!(
                lookup[&id]["hip_id"].as_str() == Some(row.hip_id.as_str())
                    && lookup[&id]["name"].as_str() == Some(row.name.as_str()),
                "Wrong VBS/Hipparcos identity"
            );
        }
    }
    ensure!(seen.len() == 49, "Truncated native VBS data");
    // Independently bind each fallback to the retained native Hipparcos row.
    let reader = ParquetRecordBatchReaderBuilder::try_new(File::open(
        root.join("hipparcos-native.parquet"),
    )?)?;
    for name in ["Vmag", "B-V"] {
        ensure!(
            reader
                .schema()
                .field_with_name(name)?
                .metadata()
                .get("unit")
                .map(String::as_str)
                == Some("mag"),
            "Wrong fallback photometry unit"
        );
    }
    let mut hips = HashMap::new();
    for batch in reader.build()? {
        let b = batch?;
        for i in 0..b.num_rows() {
            let hip = integer(&b, "HIP", i)?.context("Null fallback HIP")?;
            ensure!(
                hips.insert(
                    hip,
                    (
                        numeric(&b, "Vmag", i)?,
                        text_at(&b, "SpType", i)?,
                        numeric(&b, "B-V", i)?,
                        text_at(&b, "CombMag", i)?
                    )
                )
                .is_none(),
                "Duplicate fallback HIP"
            );
        }
    }
    ensure!(hips.len() == 48, "Incomplete fallback measurements");
    for row in &payload.rows {
        if row.alias_of.is_some() {
            continue;
        }
        let hip: i64 = row.hip_id.parse()?;
        let (v, spectrum, bv, flag) = hips.get(&hip).context("Missing exact fallback HIP")?;
        let p = row.photometry.as_ref().context("Missing VBS brightness")?;
        let scope = match flag.as_deref() {
            Some("*") => "combined",
            Some("-") => "multiple_uncorrected",
            Some(s) if s.len() == 1 && s.as_bytes()[0].is_ascii_uppercase() => "component",
            _ => "unspecified",
        };
        ensure!(
            *v == Some(p.value)
                && *spectrum == row.fallback_spectrum
                && *bv == row.fallback_bv
                && p.scope == scope,
            "Fallback Hipparcos measurements changed"
        );
    }
    merge(
        catalogue,
        &payload.rows,
        manifest_path.display().to_string(),
    )
}

fn merge(catalogue: &mut Catalogue, rows: &[Record], manifest: String) -> Result<()> {
    let mut summary = SupplementSummary {
        native_rows: rows.len(),
        distinct_targets: rows.len() - rows.iter().filter(|r| r.alias_of.is_some()).count(),
        manifest,
        ..Default::default()
    };
    let mut additions = Vec::new();
    for row in rows {
        let id: u64 = row.source_id.parse()?;
        ensure!(
            id > 0 && id.to_string() == row.source_id && row.source_product == PRODUCT,
            "Invalid VBS identity"
        );
        ensure!(
            row.frame == "ICRS" && row.epoch_scale == "TCB" && row.ref_epoch_jyear == 2017.5,
            "Unexpected VBS epoch/frame"
        );
        ensure!(
            row.approved_distance_pc.is_none()
                && row.distance_policy == "sky_only_no_approved_distance_v1",
            "VBS distances are not approved"
        );
        let direction =
            icrs_direction(Some(row.ra_deg), Some(row.dec_deg)).context("Invalid VBS direction")?;
        if let Some(alias) = &row.alias_of {
            ensure!(
                row.source_id == ALIAS
                    && alias == CANONICAL
                    && rows.iter().any(|r| r.source_id == *alias),
                "Unknown/incomplete VBS alias"
            );
            summary.alias_rows_suppressed += 1;
            continue;
        }
        ensure!(
            row.source_id != ALIAS,
            "Documented Acrux alias must not be rendered twice"
        );
        let p = row
            .photometry
            .as_ref()
            .context("Missing VBS fallback brightness")?;
        ensure!(
            p.value.is_finite()
                && p.value <= 6.5
                && p.unit == "mag"
                && p.band == "JohnsonV"
                && p.source == "Hipparcos ESA1997"
                && p.source_id == row.hip_id
                && p.field == "Vmag"
                && p.role == "fallback"
                && p.statistic == "catalogue_value",
            "Unlabelled or invalid VBS photometry fallback"
        );
        let existing = catalogue.stars.iter().find(|s| {
            !s.sky_supplement
                && s.magnitude <= 6.5
                && (s.id == row.source_id || row.matched_source_id.as_ref() == Some(&s.id))
        });
        if let Some(star) = existing {
            ensure!(
                dot(star.direction, direction) > (2.0_f64 / 3600.0).to_radians().cos(),
                "Linked VBS/main directions disagree; review required"
            );
            summary.existing_main_rows_kept += 1;
            summary.main_match_ids.push(star.id.clone());
            continue;
        }
        ensure!(
            !catalogue.stars.iter().any(|s| s.id == row.source_id),
            "VBS ID collision with retained nonbright source"
        );
        ensure!(
            !catalogue
                .stars
                .iter()
                .filter(|s| !s.sky_supplement && s.magnitude <= 6.5)
                .any(|s| dot(s.direction, direction) > (1.0_f64 / 3600.0).to_radians().cos()),
            "Unlinked close VBS/main neighbour requires identity review"
        );
        let kind = row.fallback_spectrum.as_deref().and_then(spectral_class);
        let palette = kind
            .or_else(|| colour_bin(row.fallback_bv, true))
            .unwrap_or(2);
        let colour_source = if kind.is_some() {
            format!(
                "Hipparcos spectral colour fallback: {}",
                row.fallback_spectrum.as_deref().unwrap()
            )
        } else if colour_bin(row.fallback_bv, true).is_some() {
            "Hipparcos B-V colour fallback".into()
        } else {
            "Colour unavailable; neutral fallback".into()
        };
        additions.push(Star {
            id: row.source_id.clone(),
            name: row.name.clone(),
            direction,
            position: None,
            distance_pc: None,
            magnitude: p.value,
            palette,
            colour_source,
            sky_supplement: true,
            magnitude_band: "V".into(),
            magnitude_source: format!(
                "Hipparcos ESA1997 HIP {} Vmag — Johnson V fallback; not Gaia G",
                row.hip_id
            ),
            astrometry_source: format!("{PRODUCT}; ICRS J2017.5 TCB; sky-only"),
            photometry_scope: p.scope.clone(),
        });
        summary.added_ids.push(row.source_id.clone());
    }
    summary.added_sky_only = additions.len();
    catalogue.stars.extend(additions);
    catalogue.supplement = Some(summary);
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn native_decimal_round_trip_preserves_the_original_coordinate_bits() {
        let value: Value = serde_json::from_str("{\"dec\":-29.623035359734054}").unwrap();
        assert_eq!(
            value["dec"].as_f64().unwrap().to_bits(),
            (-29.623035359734054_f64).to_bits()
        );
    }
    fn row(id: &str) -> Record {
        serde_json::from_value(serde_json::json!({"source_id":id,"source_product":PRODUCT,
        "hip_id":"27989","name":"Betelgeuse","alias_of":null,"ra_deg":88.7929,"dec_deg":7.407,
        "ref_epoch_jyear":2017.5,"frame":"ICRS","epoch_scale":"TCB","matched_source_id":null,
        "native_parallax_mas":null,"astrometric_params":3,"approved_distance_pc":null,
        "distance_policy":"sky_only_no_approved_distance_v1","photometry":{"value":0.45,"unit":"mag",
        "band":"JohnsonV","source":"Hipparcos ESA1997","source_id":"27989","field":"Vmag",
        "scope":"unspecified","statistic":"catalogue_value","role":"fallback"},
        "fallback_spectrum":"M2Ib","fallback_bv":1.5})).unwrap()
    }
    fn empty() -> Catalogue {
        Catalogue {
            id: "gaia-dr4".into(),
            band: "G".into(),
            epoch: "J2017.5 TCB".into(),
            stars: vec![],
            source_rows: 0,
            sky_eligible: 0,
            external_eligible: 0,
            supplement: None,
            galaxy: None,
            galaxy_layers: None, archive:None,archive_points:Vec::new(),young:None,
        }
    }
    #[test]
    fn fallback_is_labelled_and_no_native_parallax_grants_3d() {
        let mut c = empty();
        let mut r = row("9007199254740993");
        r.native_parallax_mas = Some(100.0);
        merge(&mut c, &[r], "fixture".into()).unwrap();
        assert_eq!(c.stars[0].palette, 6);
        assert_eq!(c.stars[0].magnitude_band, "V");
        assert!(c.stars[0].magnitude_source.contains("fallback"));
        assert!(c.stars[0].distance_pc.is_none() && c.stars[0].position.is_none());
        assert_eq!(c.scene(true, 1.0, 1).0.len(), 1);
        assert!(c.scene(false, f64::INFINITY, usize::MAX).0.is_empty());
        assert!(c.scene_with_supplement(true, 100.0, 1, false).0.is_empty());
        c.stars[0].distance_pc = Some(1.0);
        c.stars[0].position = Some(c.stars[0].direction);
        assert!(c.scene(false, f64::INFINITY, usize::MAX).0.is_empty());
    }
    #[test]
    fn incorrect_band_or_unapproved_distance_is_rejected() {
        let mut r = row("9");
        r.photometry.as_mut().unwrap().band = "GaiaG".into();
        assert!(merge(&mut empty(), &[r], "x".into()).is_err());
        let mut r = row("9");
        r.approved_distance_pc = Some(10.0);
        assert!(merge(&mut empty(), &[r], "x".into()).is_err());
    }
    #[test]
    fn exact_link_avoids_duplicate_without_removing_main_3d() {
        let mut c = empty();
        merge(&mut c, &[row("1")], "x".into()).unwrap();
        c.stars[0].sky_supplement = false;
        c.stars[0].distance_pc = Some(1.0);
        c.stars[0].position = Some(c.stars[0].direction);
        let mut r = row("2");
        r.matched_source_id = Some("1".into());
        merge(&mut c, &[r], "x".into()).unwrap();
        assert_eq!(c.stars.len(), 1);
        assert_eq!(c.supplement.as_ref().unwrap().existing_main_rows_kept, 1);
        assert_eq!(c.scene(false, 10.0, 10).0.len(), 1);
    }
    #[test]
    fn known_acrux_alias_is_retained_in_counts_but_not_drawn() {
        let a = row(CANONICAL);
        let mut b = row(ALIAS);
        b.alias_of = Some(CANONICAL.into());
        b.photometry = None;
        let mut c = empty();
        merge(&mut c, &[a, b], "x".into()).unwrap();
        assert_eq!(c.stars.len(), 1);
        assert_eq!(c.supplement.as_ref().unwrap().alias_rows_suppressed, 1);
    }
}
