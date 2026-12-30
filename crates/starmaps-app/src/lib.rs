//! Native catalogue IO and bounded scenes. No Python process is used by this crate.
pub mod gaia_core;
pub mod sky_layers;
pub mod science_fiction;
pub mod mars_drive;
pub mod mars_mobility;
pub mod mars_soil;
pub mod mars_regolith;
pub mod mars_effects;
pub mod mars_surface;
pub mod earth_sky;
pub mod sky_time;
pub mod gc_selection;
mod galaxy_layers;
pub mod galaxy_updates;
pub mod galaxy_view;
pub mod galaxy_density;
pub mod galaxy_overlay;
pub mod density_display;
pub mod properties;
pub mod distance_quality;
pub mod quality_worker;
pub mod young;
pub mod maser;
pub mod catalogue_maps;
pub mod gaia_light;
pub mod extragalactic;
pub mod extragalactic_catalogue;
pub mod extragalactic_unified;
pub mod extragalactic_structure;
pub mod extragalactic_text;
pub mod extragalactic_camera;
pub mod extragalactic_model;
pub mod extragalactic_milky_way;
pub mod extragalactic_nearby;
pub mod extragalactic_planets;
pub mod extragalactic_surface;
pub mod extragalactic_mesh;
use anyhow::{Context, Result, ensure};
use arrow_array::{
    Array, BooleanArray, Float32Array, Float64Array, Int64Array, RecordBatch, StringArray,
    UInt64Array,
};
use arrow_ipc::reader::FileReader;
use flate2::read::GzDecoder;
pub use galaxy_layers::GalaxyLayers;
use parquet::arrow::arrow_reader::ParquetRecordBatchReaderBuilder;
use serde::Serialize;
use serde_json::Value;
use starmaps_catalog::sha256_file;
use starmaps_core::{Camera, STAR_COLOURS, colour_bin, dot, icrs_direction, spectral_class};
use std::{
    collections::HashMap,
    fs::{self, File},
    io::Read,
    path::{Path, PathBuf},
};
mod vbs;
pub use vbs::SupplementSummary;

pub const SOURCES: [(&str, &str); 3] = [
    ("legacy", "Bright star catalogue"),
    ("hipparcos-1997", "Hipparcos"),
    ("gaia-dr4", "Gaia · bright / nearby"),
];
pub mod launch_diagnostics;
pub mod sky_publication_cache;
pub mod user_activity;
pub fn repository() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("../..")
        .canonicalize()
        .unwrap()
}

#[derive(Clone, Debug, Serialize)]
pub struct Star {
    pub id: String,
    pub name: String,
    pub direction: [f64; 3],
    pub position: Option<[f64; 3]>,
    pub distance_pc: Option<f64>,
    pub magnitude: f64,
    pub palette: usize,
    pub colour_source: String,
    pub sky_supplement: bool,
    pub magnitude_band: String,
    pub magnitude_source: String,
    pub astrometry_source: String,
    pub photometry_scope: String,
}
#[derive(Debug)]
pub struct Catalogue {
    pub id: String,
    pub band: String,
    pub epoch: String,
    pub stars: Vec<Star>,
    pub source_rows: usize,
    pub sky_eligible: usize,
    pub external_eligible: usize,
    pub supplement: Option<SupplementSummary>,
    pub galaxy: Option<starmaps_catalog::structure::Preview>,
    pub archive: Option<starmaps_catalog::archive::Summary>,
    pub archive_points:Vec<starmaps_catalog::archive::Point>,
    pub galaxy_layers: Option<GalaxyLayers>,
    pub young: Option<young::Layer>,
}

fn str_field<'a>(v: &'a Value, key: &str) -> Result<&'a str> {
    v[key].as_str().with_context(|| format!("Missing {key}"))
}
fn number(v: &Value, key: &str) -> Option<f64> {
    v[key].as_f64().filter(|n| n.is_finite())
}
fn text_at(batch: &RecordBatch, field: &str, row: usize) -> Result<Option<String>> {
    let a = batch
        .column_by_name(field)
        .context("Missing text field")?
        .as_any()
        .downcast_ref::<StringArray>()
        .context("Expected text")?;
    Ok((!a.is_null(row)).then(|| a.value(row).to_owned()))
}
fn numeric(batch: &RecordBatch, field: &str, row: usize) -> Result<Option<f64>> {
    let a = batch
        .column_by_name(field)
        .with_context(|| format!("Missing {field}"))?;
    if a.is_null(row) {
        return Ok(None);
    }
    let value = if let Some(v) = a.as_any().downcast_ref::<Float64Array>() {
        v.value(row)
    } else if let Some(v) = a.as_any().downcast_ref::<Float32Array>() {
        v.value(row) as f64
    } else {
        anyhow::bail!("Expected native float {field}");
    };
    ensure!(value.is_finite(), "Nonfinite {field}");
    Ok(Some(value))
}
fn flag(batch: &RecordBatch, field: &str, row: usize) -> Result<bool> {
    let a = batch
        .column_by_name(field)
        .context("Missing eligibility")?
        .as_any()
        .downcast_ref::<BooleanArray>()
        .context("Expected bool")?;
    ensure!(!a.is_null(row), "Null eligibility");
    Ok(a.value(row))
}
fn vector(batch: &RecordBatch, prefix: &str, suffix: &str, row: usize) -> Result<Option<[f64; 3]>> {
    let mut result = [0.0; 3];
    for (i, axis) in ["x", "y", "z"].iter().enumerate() {
        let Some(v) = numeric(batch, &format!("{prefix}{axis}{suffix}"), row)? else {
            return Ok(None);
        };
        result[i] = v;
    }
    Ok(Some(result))
}
fn check_hash(path: &Path, expected: &str) -> Result<()> {
    ensure!(
        sha256_file(path)? == expected,
        "Integrity check failed: {}",
        path.display()
    );
    Ok(())
}

fn native_hip_colours(source: &Value, manifest: &Value) -> Result<HashMap<u64, (usize, String)>> {
    let info = &manifest["tables"]["source_measurements"];
    let path = Path::new(str_field(source, "normalized")?).join(str_field(info, "file")?);
    check_hash(&path, str_field(info, "sha256")?)?;
    let reader = ParquetRecordBatchReaderBuilder::try_new(File::open(path)?)?
        .with_batch_size(8192)
        .build()?;
    let mut colours = HashMap::new();
    for batch in reader {
        let b = batch?;
        let ids = b
            .column_by_name("HIP")
            .context("Missing HIP")?
            .as_any()
            .downcast_ref::<Int64Array>()
            .context("Expected integer HIP")?;
        for i in 0..b.num_rows() {
            let spectrum = text_at(&b, "SpType", i)?.unwrap_or_default();
            let (palette, provenance) = if let Some(kind) = spectral_class(&spectrum) {
                (kind, format!("Hipparcos SpType: {spectrum}"))
            } else if let Some(kind) = colour_bin(numeric(&b, "B-V", i)?, true) {
                (kind, "Hipparcos B-V: illustrative colour".into())
            } else {
                (2, "Colour unavailable; neutral fallback".into())
            };
            ensure!(
                colours
                    .insert(ids.value(i) as u64, (palette, provenance))
                    .is_none(),
                "Duplicate HIP"
            );
        }
    }
    ensure!(
        colours.len() == source["rows"].as_u64().unwrap_or(0) as usize,
        "Incomplete Hipparcos colour table"
    );
    Ok(colours)
}

pub fn load(name: &str, collection: &Path) -> Result<Catalogue> {
    let _activity=user_activity::UserActivity::begin("Loading the selected stellar catalogue");
    if name == "galaxy-preview" {
        let mut c = load_galaxy_live(&repository().join("data/raw/in-progress/gaia-structure-v2"))?;
        c.attach_core(gaia_core::load(collection)?)?;
        return Ok(c);
    }
    let registry: Value = serde_json::from_slice(&fs::read(collection)?)?;
    ensure!(
        registry["format"] == "starmaps.catalogue-collection" && registry["version"] == 1,
        "Unsupported collection"
    );
    let source = registry["sources"]
        .get(name)
        .context("Catalogue not registered")?;
    if name == "legacy" {
        return load_legacy(source);
    }
    ensure!(
        source["kind"] == "arrow-cache" && source["frame"] == "ICRS",
        "Expected verified ICRS cache"
    );
    let normalized = Path::new(str_field(source, "normalized")?);
    let manifest_path = normalized.join("manifest.json");
    check_hash(
        &manifest_path,
        str_field(source, "normalized_manifest_sha256")?,
    )?;
    let path = Path::new(str_field(source, "cache")?).join("stars.arrow");
    check_hash(&path, str_field(source, "cache_sha256")?)?;
    check_hash(
        Path::new(str_field(source, "verification")?),
        str_field(source, "verification_sha256")?,
    )?;
    let manifest: Value = serde_json::from_slice(&fs::read(manifest_path)?)?;
    let gaia = name == "gaia-dr4";
    let colours = if gaia {
        HashMap::new()
    } else {
        native_hip_colours(source, &manifest)?
    };
    let mag_field = if gaia { "phot_g_mean_mag" } else { "v_mag" };
    let reader = FileReader::try_new(File::open(path)?, None)?;
    let schema = reader.schema();
    ensure!(
        schema.metadata().get("frame").map(String::as_str) == Some("ICRS"),
        "Unexpected frame"
    );
    ensure!(
        schema.metadata().get("distance_policy").map(String::as_str)
            == source["distance_policy"].as_str(),
        "Changed distance policy"
    );
    ensure!(
        schema
            .metadata()
            .get("reference_epoch_jyear")
            .context("Missing epoch")?
            .parse::<f64>()?
            == number(source, "reference_epoch_jyear").context("Missing epoch")?,
        "Changed epoch"
    );
    for (field, unit) in [
        ("direction_x", "1"),
        ("direction_y", "1"),
        ("direction_z", "1"),
        ("position_x_pc", "pc"),
        ("position_y_pc", "pc"),
        ("position_z_pc", "pc"),
        ("distance_pc", "pc"),
        (mag_field, "mag"),
    ] {
        ensure!(
            schema
                .field_with_name(field)?
                .metadata()
                .get("unit")
                .map(String::as_str)
                == Some(unit),
            "Wrong unit {field}"
        );
    }
    let mut result = Catalogue {
        id: name.into(),
        band: if gaia { "G" } else { "V" }.into(),
        epoch: format!(
            "J{} {}",
            source["reference_epoch_jyear"],
            str_field(source, "epoch_scale")?
        ),
        stars: Vec::new(),
        source_rows: 0,
        sky_eligible: 0,
        external_eligible: 0,
        supplement: None,
        galaxy: None,
        galaxy_layers: None, archive:None,archive_points:Vec::new(),young:None,
    };
    for batch in reader {
        let b = batch?;
        let ids = b
            .column_by_name("source_numeric_id")
            .context("Missing IDs")?
            .as_any()
            .downcast_ref::<UInt64Array>()
            .context("IDs must be uint64")?;
        for i in 0..b.num_rows() {
            let sky = flag(&b, "sky_eligible", i)?;
            let external = flag(&b, "external_eligible", i)?;
            result.source_rows += 1;
            result.sky_eligible += sky as usize;
            result.external_eligible += external as usize;
            ensure!(!external || sky, "3D row has no sky direction");
            let magnitude = numeric(&b, mag_field, i)?;
            if !external && !(sky && magnitude.is_some_and(|v| v <= 6.5)) {
                continue;
            }
            let Some(magnitude) = magnitude else { continue };
            let direction = vector(&b, "direction_", "", i)?.context("Missing sky direction")?;
            ensure!(
                (dot(direction, direction) - 1.0).abs() < 2e-10,
                "Direction is not a unit vector"
            );
            let distance = if external {
                numeric(&b, "distance_pc", i)?
            } else {
                None
            };
            let position = if external {
                vector(&b, "position_", "_pc", i)?
            } else {
                None
            };
            ensure!(
                !external || (distance.is_some_and(|d| d > 0.0) && position.is_some()),
                "Approved distance missing"
            );
            let id = ids.value(i);
            let (palette, colour_source) = if gaia {
                let colour = numeric(&b, "phot_bp_mean_mag", i)?
                    .zip(numeric(&b, "phot_rp_mean_mag", i)?)
                    .map(|(bp, rp)| bp - rp);
                if let Some(p) = colour_bin(colour, false) {
                    (p, "Gaia BP-RP: illustrative colour".into())
                } else {
                    (2, "Colour unavailable; neutral fallback".into())
                }
            } else {
                colours.get(&id).context("Unmatched HIP colour")?.clone()
            };
            result.stars.push(Star {
                id: id.to_string(),
                name: String::new(),
                direction,
                position,
                distance_pc: distance,
                magnitude,
                palette,
                colour_source,
                sky_supplement: false,
                magnitude_band: if gaia { "G" } else { "V" }.into(),
                magnitude_source: if gaia {
                    "Gaia DR4 phot_g_mean_mag"
                } else {
                    "Hipparcos ESA1997 Vmag"
                }
                .into(),
                astrometry_source: if gaia {
                    "gaiadr4.gaia_source"
                } else {
                    "Hipparcos ESA1997"
                }
                .into(),
                photometry_scope: if gaia {
                    "unspecified".into()
                } else {
                    text_at(&b, "v_scope", i)?.unwrap_or_else(|| "unspecified".into())
                },
            });
        }
    }
    for (key, actual) in [
        ("rows", result.source_rows),
        ("sky_eligible_rows", result.sky_eligible),
        ("external_eligible_rows", result.external_eligible),
    ] {
        ensure!(
            source[key].as_u64() == Some(actual as u64),
            "Incomplete cache {key}: {actual}"
        );
    }
    if gaia {
        if let Some(descriptor) = registry.get("sky_supplements").and_then(|s| s.get(name)) {
            vbs::attach(&mut result, descriptor)?;
        }
    }
    Ok(result)
}

fn load_legacy(source: &Value) -> Result<Catalogue> {
    let path = Path::new(str_field(source, "path")?);
    check_hash(path, str_field(source, "sha256")?)?;
    let root = repository();
    let bsc_path = root.join("data/raw/heasarc_bsc5p.tdat.gz");
    let meta: Value =
        serde_json::from_slice(&fs::read(root.join("data/raw/heasarc_bsc5p.source.json"))?)?;
    check_hash(&bsc_path, str_field(&meta, "sha256")?)?;
    let mut raw = String::new();
    GzDecoder::new(File::open(bsc_path)?).read_to_string(&mut raw)?;
    let fields: Vec<_> = raw
        .lines()
        .find_map(|s| s.strip_prefix("line[1] = "))
        .context("Missing BSC fields")?
        .split_whitespace()
        .collect();
    let field = |key| {
        fields
            .iter()
            .position(|v| *v == key)
            .context("Missing BSC column")
    };
    let [hr, ra, dec, mag] = [field("hr")?, field("ra")?, field("dec")?, field("vmag")?];
    let mut reference = HashMap::new();
    let block = raw
        .split("<DATA>\n")
        .nth(1)
        .context("Missing BSC data")?
        .split("<END>")
        .next()
        .unwrap();
    for line in block.lines().filter(|s| !s.trim().is_empty()) {
        let v: Vec<_> = line.split('|').collect();
        if let (Ok(id), Ok(r), Ok(d), Ok(m)) = (
            v[hr].trim().parse::<i64>(),
            v[ra].trim().parse::<f64>(),
            v[dec].trim().parse::<f64>(),
            v[mag].trim().parse::<f64>(),
        ) {
            ensure!(
                reference.insert(id, (r, d, m)).is_none(),
                "Duplicate BSC HR"
            );
        }
    }
    let rows: Vec<Value> = serde_json::from_slice(&fs::read(path)?)?;
    let mut result = Catalogue {
        id: "legacy".into(),
        band: "V".into(),
        epoch: "J2000 assumed".into(),
        source_rows: rows.len(),
        stars: Vec::new(),
        sky_eligible: 0,
        external_eligible: 0,
        supplement: None,
        galaxy: None,
        galaxy_layers: None, archive:None,archive_points:Vec::new(),young:None,
    };
    for (index, row) in rows.iter().enumerate() {
        let hip = number(row, "hip").map(|v| v as i64);
        if matches!(hip, Some(99998 | 99999)) {
            continue;
        }
        let hr = number(row, "hr").map(|v| v as i64);
        let mut ra = number(row, "ra_decdeg");
        let mut dec = number(row, "dec_decdeg");
        let mut magnitude = number(row, "mag");
        if magnitude.is_none() {
            if let Some((r, d, m)) = hr
                .and_then(|id| reference.get(&id))
                .filter(|(_, _, m)| *m <= 6.5)
            {
                magnitude = Some(*m);
                if !ra.is_some_and(|v| (0.0..360.0).contains(&v)) {
                    ra = Some(*r);
                }
                if !dec.is_some_and(|v| (-90.0..=90.0).contains(&v)) {
                    dec = Some(*d);
                }
            }
        }
        let (Some(direction), Some(magnitude)) = (icrs_direction(ra, dec), magnitude) else {
            continue;
        };
        let distance = number(row, "dist").filter(|d| *d > 0.0);
        let palette = number(row, "C")
            .filter(|v| (0.0..7.0).contains(v))
            .unwrap_or(2.0) as usize;
        let id = hip.unwrap_or(-hr.unwrap_or(1_000_000 + index as i64));
        let name = row["proper"].as_str().unwrap_or("").to_owned();
        result.stars.push(Star {
            id: id.to_string(),
            name,
            direction,
            position: distance.map(|d| direction.map(|v| v * d)),
            distance_pc: distance,
            magnitude,
            palette,
            colour_source: "Legacy spectral palette".into(),
            sky_supplement: false,
            magnitude_band: "V".into(),
            magnitude_source: "Bright star merged catalogue / pinned BSC recovery".into(),
            astrometry_source: "Bright star catalogue; J2000 assumed".into(),
            photometry_scope: "unspecified".into(),
        });
    }
    result.sky_eligible = result.stars.len();
    result.external_eligible = result.stars.iter().filter(|s| s.position.is_some()).count();
    Ok(result)
}

pub fn load_galaxy(cache: &Path) -> Result<Catalogue> {
    galaxy_catalogue(starmaps_catalog::structure::load_preview(cache)?)
}
pub fn load_galaxy_live(work: &Path) -> Result<Catalogue> {
    galaxy_catalogue(starmaps_catalog::structure::read_completed(work)?)
}
pub fn load_galaxy_archive(cache:&Path)->Result<Catalogue> {
    let data=starmaps_catalog::archive::load(cache)?;
    let mut c=galaxy_catalogue(data.preview)?;c.archive=Some(data.summary);c.archive_points=data.points;Ok(c)
}
fn galaxy_catalogue(preview: starmaps_catalog::structure::Preview) -> Result<Catalogue> {
    let stars = preview
        .records
        .iter()
        .map(|r| {
            let palette =
                colour_bin(r.bp_mag.zip(r.rp_mag).map(|(b, p)| b - p), false).unwrap_or(2);
            Star {
                id: r.source_id.to_string(),
                name: String::new(),
                direction: r.direction,
                position: r.position,
                distance_pc: r.position.map(|_| r.distance_pc),
                magnitude: r.g_mag.unwrap_or(f64::INFINITY),
                palette,
                colour_source: "Gaia BP-RP; illustrative colour".into(),
                sky_supplement: false,
                magnitude_band: "G".into(),
                magnitude_source: "Gaia main-source G; preview point sizes do not encode flux"
                    .into(),
                astrometry_source:
                    "Gaia DR4 ICRS J2017.5 TCB; GSP-Phot model distance and 16th/84th percentiles"
                        .into(),
                photometry_scope: "unspecified".into(),
            }
        })
        .collect();
    Ok(Catalogue {
        id: "galaxy-preview".into(),
        band: "G".into(),
        epoch: "J2017.5 TCB".into(),
        stars,
        source_rows: preview.summary.rows,
        sky_eligible: preview.summary.rows,
        external_eligible: preview.summary.renderable,
        supplement: None,
        galaxy: Some(preview),
        galaxy_layers: None, archive:None,archive_points:Vec::new(),young:None,
    })
}

impl Catalogue {
    pub fn matches_properties(&self,row:usize,p:&properties::Properties,group:&str,hosts:bool)->bool {
        if let Some(y)=&self.young {
            let native=y.measurements[row].native_type.as_str();
            return (group=="ALL" || group==native) && (!hosts || p.get("gaia-dr4",&self.stars[row].id).is_some_and(|t|t.linked_planet_count>0));
        }
        if let Some(point)=self.archive_points.get(row){
            let native=point.native_type.as_deref().filter(|s|!s.is_empty());
            let actual=native.map(|s|if ["O","B","A","F","G","K","M","UCD","AGBC","WD"].contains(&s){s}else{"OTHER"}).unwrap_or("UNKNOWN");
            return (group=="ALL"||actual==group)&&(!hosts||p.get("gaia-dr4",&self.stars[row].id).is_some_and(|t|t.linked_planet_count>0));
        }
        p.matches(&self.id,&self.stars[row].id,group,hosts)
    }
    /// Limit a scientifically filtered candidate set after applying criteria.
    /// Positions and measurements are untouched; this is only a draw budget.
    pub fn limit_filtered(&self,rows:&mut Vec<usize>,sky:bool,budget:usize) {
        if !sky && rows.len()>budget {
            if self.young.is_some(){self.limit_young_draw(rows,budget);return;}
            if self.archive.is_some(){*rows=self.archive_limit(std::mem::take(rows),budget);return;}
            if self.galaxy.is_some() {*rows=self.spatial_budget(std::mem::take(rows),budget);return;}
            rows.sort_unstable_by(|a,b|self.stars[*a].magnitude.total_cmp(&self.stars[*b].magnitude).then_with(||self.stars[*a].id.cmp(&self.stars[*b].id)));
            rows.truncate(budget);
        }
    }
    /// Named catalogues use a Sun-centred radius, then magnitude budgeting.
    /// Galaxy preview delegates to a balanced scene independent of camera scale.
    pub fn scene(&self, sky: bool, radius: f64, budget: usize) -> (Vec<usize>, usize) {
        self.scene_with_supplement(sky, radius, budget, true)
    }
    pub fn scene_with_supplement(
        &self,
        sky: bool,
        radius: f64,
        budget: usize,
        include: bool,
    ) -> (Vec<usize>, usize) {
        if self.galaxy.is_some() {
            return self.galaxy_scene(galaxy_view::DEFAULT_SAMPLE_PER_STRATUM, budget);
        }
        let mut rows: Vec<_> = self
            .stars
            .iter()
            .enumerate()
            .filter(|(_, s)| {
                if sky {
                    s.magnitude <= 6.5 && (include || !s.sky_supplement)
                } else {
                    !s.sky_supplement
                        && s.position.is_some()
                        && s.distance_pc
                            .is_some_and(|d| d.is_finite() && d > 0.0 && d <= radius)
                }
            })
            .map(|(i, _)| i)
            .collect();
        let eligible = rows.len();
        if !sky && rows.len() > budget {
            rows.sort_by(|a, b| {
                self.stars[*a]
                    .magnitude
                    .total_cmp(&self.stars[*b].magnitude)
                    .then_with(|| {
                        self.stars[*a]
                            .id
                            .parse::<i128>()
                            .unwrap()
                            .cmp(&self.stars[*b].id.parse::<i128>().unwrap())
                    })
            });
            rows.truncate(budget);
        }
        (rows, eligible)
    }
    pub fn audit(&self) -> Value {
        self.audit_with_supplement(true)
    }
    pub fn audit_with_supplement(&self, include: bool) -> Value {
        if let Some(y)=&self.young {return serde_json::json!({"catalogue":self.id,"young_layer":y.summary,"loaded_union_rows":self.stars.len(),"all_native_columns_preserved_on_disk":true,"distance_method":"native GSP-Phot median and 16th/84th percentiles","synthetic_stars":0});}
        if let Some(preview) = &self.galaxy {
            let camera = Camera::galaxy_face_on();
            let mut histogram = [0usize; 7];
            for s in &self.stars {
                histogram[s.palette] += 1;
            }
            return serde_json::json!({"catalogue":self.id,"archive":self.archive,"galaxy":preview.summary,"sampling_progress":preview.progress,"cache":preview.cache,"colour_histogram":histogram,
                "galaxy_layers":self.galaxy_layers.as_ref().map(|l|l.summary(self)),"nearby_core":self.core_audit(),
                "overlap_measurements":preview.records.iter().enumerate().filter_map(|(i,r)|self.core_record(i).map(|core|serde_json::json!({"id":r.source_id.to_string(),"display_position_pc":self.stars[i].position,"core":core,"model":r}))).collect::<Vec<_>>(),
                "model_projection_pivot_icrs_pc":starmaps_core::galactic_centre_icrs(),
                "model_points":preview.records.iter().filter_map(|r|r.position.and_then(|p|camera.external_about(p,starmaps_core::galactic_centre_icrs(),[1000.,700.],30000.)).map(|xy|serde_json::json!({"id":r.source_id.to_string(),"xy":xy,"distance_pc":r.distance_pc,"lower_pc":r.lower_pc,"upper_pc":r.upper_pc,"population_weight":r.population_weight}))).collect::<Vec<_>>()});
        }
        let camera = Camera::north_up(84.0, -2.0);
        let mut histogram = [0usize; 7];
        let mut sky = 0usize;
        let points: Vec<_> = self.stars.iter().filter_map(|s| {
            if s.magnitude>6.5 || (!include && s.sky_supplement) {return None;}
            sky+=1; histogram[s.palette]+=1;
            camera.sky(s.direction,[1000.0,700.0],60.0).map(|xy| serde_json::json!({"id":s.id,"xy":xy,
                "magnitude":s.magnitude,"palette":s.palette,"rgb":STAR_COLOURS[s.palette],"direction":s.direction,
                "position":s.position,"distance_pc":s.distance_pc,"colour_source":s.colour_source,
                "sky_supplement":s.sky_supplement,"magnitude_band":s.magnitude_band,
                "magnitude_source":s.magnitude_source,"astrometry_source":s.astrometry_source,
                "photometry_scope":s.photometry_scope}))
        }).collect();
        let (external, eligible) = self.scene(false, 100.0, 200000);
        let external_sample: Vec<_> = external
            .iter()
            .take(32)
            .map(|i| {
                let s = &self.stars[*i];
                serde_json::json!({"id":s.id,"position":s.position,"distance_pc":s.distance_pc,
                "xy":camera.external(s.position.unwrap(),[1000.0,700.0],100.0)})
            })
            .collect();
        serde_json::json!({"catalogue":self.id,"band":self.band,"epoch":self.epoch,"source_rows":self.source_rows,
            "sky_eligible":self.sky_eligible,"external_eligible":self.external_eligible,"bright_sky":sky,
            "colour_histogram":histogram,"orion_camera_forward_points":points,
            "external_100pc_eligible":eligible,"external_sample":external_sample,
            "include_vbs":include,"sky_supplement":self.supplement,
            "supplement_records":self.stars.iter().filter(|s|s.sky_supplement).collect::<Vec<_>>(),
            "supplement_in_external":self.scene(false,f64::INFINITY,usize::MAX).0.iter().filter(|i|self.stars[**i].sky_supplement).count()})
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn distance_holds_and_external_budget_do_not_truncate_bright_sky() {
        let make = |id: &str, d: Option<f64>, m: f64| Star {
            id: id.into(),
            name: String::new(),
            direction: [1.0, 0.0, 0.0],
            position: d.map(|v| [v, 0.0, 0.0]),
            distance_pc: d,
            magnitude: m,
            palette: 6,
            colour_source: "native".into(),
            sky_supplement: false,
            magnitude_band: "G".into(),
            magnitude_source: "native".into(),
            astrometry_source: "native".into(),
            photometry_scope: "unspecified".into(),
        };
        let c = Catalogue {
            id: "fixture".into(),
            band: "G".into(),
            epoch: "native".into(),
            source_rows: 3,
            sky_eligible: 3,
            external_eligible: 2,
            supplement: None,
            galaxy: None,
            galaxy_layers: None, archive:None,archive_points:Vec::new(),young:None,
            stars: vec![
                make("9007199254740993", None, 1.0),
                make("2", Some(2.0), 10.0),
                make("3", Some(100.0), 0.0),
            ],
        };
        assert_eq!(c.scene(true, 1.0, 1).0, vec![0, 2]);
        assert_eq!(c.scene(false, 5.0, 1).0, vec![1]);
        // The same radius controls the named-catalogue camera and membership:
        // zooming out reveals the distant source without a second selection knob.
        assert_eq!(c.scene(false, 100.0, 100).0.len(), 2);
        assert_eq!(c.scene(false, 5.0, 100).0, vec![1]);
        assert_eq!(c.stars[2].position, Some([100.,0.,0.]));
        assert_eq!(c.stars[0].id, "9007199254740993");
        assert!(c.stars[0].position.is_none());
    }
}

pub mod extragalactic_solar;
pub mod native_window;

/// Translate archived Samsung locators at read time, keeping source manifests intact.
pub fn catalogue_path(path: impl AsRef<Path>) -> PathBuf {
    let path = path.as_ref();
    if let Ok(relative) = path.strip_prefix("/Users/paul/src/starmaps") {
        return repository().join(relative);
    }
    let volume = std::env::var_os("STARMAPS_VOLUME")
        .map(PathBuf::from)
        .unwrap_or_else(|| PathBuf::from("/Volumes/STARMAP"));
    if let Ok(relative) = path.strip_prefix("/Volumes/STARMAP/starmaps-data") {
        return volume.join("starmaps-data").join(relative);
    }
    match path.strip_prefix("/Volumes/Samsung_T5/starmaps") {
        Ok(relative) => volume.join("starmaps-data/catalogues").join(relative),
        Err(_) => path.to_owned(),
    }
}
