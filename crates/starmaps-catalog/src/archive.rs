//! Incremental, Gaia-only, Galactocentric spatial LOD from sealed native files.
//! No network, inverse-parallax substitution, synthetic stars or flux weighting.
use super::structure::{Preview, PreviewRecord, PreviewSummary, SamplingProgress};
use super::{safe_file, sha256_file};
use anyhow::{Context, Result, bail, ensure};
use arrow_array::{
    Array, ArrayRef, Float32Array, Float64Array, Int64Array, RecordBatch, StringArray, UInt64Array,
};
use arrow_ipc::{reader::FileReader, writer::FileWriter};
use arrow_schema::{DataType, Field, Schema};
use parquet::arrow::{
    ProjectionMask,
    arrow_reader::{ParquetRecordBatchReader, ParquetRecordBatchReaderBuilder},
};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use starmaps_core::{ICRS_TO_GALACTIC, dot, icrs_direction};
use std::{
    collections::{BTreeMap, HashMap, HashSet},
    fs::{self, File},
    path::{Path, PathBuf},
    sync::Arc,
    time::{SystemTime, UNIX_EPOCH},
};

pub const POLICY: &str = "gaia_dr4_gspphot_ordered_interval_centre_detail_radial_voxel_prefix_v2";
pub const POPULATION_POLICY: &str = "gaia_dr4_gspphot_ordered_interval_global_random_prefix_v1";
pub const QUALITY_POLICY: &str = "gaia_dr4_gspphot_quality_before_centre_voxel_prefix_v1";
pub fn quality_cache_name(filter: crate::distance_quality::Filter) -> Result<String> {
    ensure!(filter.active() && filter.valid(), "Active valid quality filter required");
    Ok(format!("archive-centre-quality-{}", &digest(&serde_json::to_vec(&filter)?)[..16]))
}
pub fn population_policy(policy: &str) -> bool {
    policy == POPULATION_POLICY
}
pub const RADII: [f64; 14] = [
    0.,
    2000.,
    4000.,
    6000.,
    8000.,
    10000.,
    12000.,
    16000.,
    20000.,
    30000.,
    50000.,
    100000.,
    200000.,
    f64::INFINITY,
];
const SOURCE: &[&str] = &[
    "source_id",
    "random_index",
    "ref_epoch",
    "ra",
    "dec",
    "parallax",
    "parallax_error",
    "phot_g_mean_mag",
    "phot_bp_mean_mag",
    "phot_rp_mean_mag",
    "distance_gspphot",
    "classprob_dsc_combmod_star",
    "ra_error",
    "dec_error",
];
const AP: &[&str] = &[
    "source_id",
    "distance_gspphot",
    "distance_gspphot_lower",
    "distance_gspphot_upper",
    "spectraltype_espels",
    "flags_espels_spectraltype",
    "spectraltype_espels_processmode",
];
type Key = (i64, i64, i64, i64);
pub const DETAIL_RADII: [f64; 6] = [2000., 4000., 8000., 16000., 32000., 64000.];
pub fn detail_band(r: f64) -> usize {
    DETAIL_RADII.iter().filter(|edge| r >= **edge).count()
}
pub fn spacing(base: f64, band: usize) -> f64 {
    base * 2f64.powi(band as i32) / 16.
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Entry {
    product: String,
    path: String,
    region: String,
    bytes: u64,
    md5: String,
    url: String,
}
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Proof {
    format: String,
    status: String,
    entry: Entry,
    native_receipt: serde_json::Value,
    pub rows: u64,
    id_min: u64,
    id_max: u64,
    file: String,
    bytes: u64,
    sha256: String,
    native_xml: String,
    all_native_rows_retained: bool,
    #[serde(skip)]
    folder: PathBuf,
}
impl Proof {
    fn path(&self) -> Result<PathBuf> {
        safe_file(&self.folder, &self.file)
    }
}
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Point {
    pub id: u64,
    pub rank: u64,
    pub ra: f64,
    pub dec: f64,
    pub distance: f64,
    pub lower: f64,
    pub upper: f64,
    pub g: Option<f64>,
    pub bp: Option<f64>,
    pub rp: Option<f64>,
    pub parallax: Option<f64>,
    pub parallax_error: Option<f64>,
    pub ra_error: Option<f64>,
    pub dec_error: Option<f64>,
    pub native_type: Option<String>,
    pub type_flag: Option<String>,
    pub type_mode: Option<String>,
    pub region: String,
}
impl Point {
    pub fn position(&self) -> [f64; 3] {
        icrs_direction(Some(self.ra), Some(self.dec))
            .unwrap()
            .map(|x| x * self.distance)
    }
}
pub fn galactocentric(position: [f64; 3]) -> [f64; 3] {
    let mut v = ICRS_TO_GALACTIC.map(|a| dot(a, position));
    v[0] -= 8200.;
    v
}
pub fn radius(position: [f64; 3]) -> f64 {
    let [x, y, z] = galactocentric(position);
    x.hypot(y).hypot(z)
}
pub fn voxel(position: [f64; 3], base: f64) -> Key {
    let v = galactocentric(position);
    let band = detail_band(v[0].hypot(v[1]).hypot(v[2]));
    let size = spacing(base, band);
    (
        band as i64,
        (v[0] / size).floor() as i64,
        (v[1] / size).floor() as i64,
        (v[2] / size).floor() as i64,
    )
}
pub fn key_radius(k: Key, base: f64) -> f64 {
    let size = spacing(base, k.0 as usize);
    ((k.1 as f64 + 0.5) * size)
        .hypot((k.2 as f64 + 0.5) * size)
        .hypot((k.3 as f64 + 0.5) * size)
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Summary {
    pub policy: String,
    #[serde(default)]
    pub quality_filter: Option<crate::distance_quality::Filter>,
    #[serde(default)]
    pub held_quality: u64,
    pub fingerprint: String,
    pub source_rows: u64,
    pub ap_rows: u64,
    pub joined_rows: u64,
    pub ap_only_rows: u64,
    pub valid_3d_rows: u64,
    pub not_star_candidate: u64,
    pub held_no_ap: u64,
    pub held_no_distance: u64,
    pub held_direction: u64,
    pub held_interval: u64,
    pub processed_regions: usize,
    pub ready_regions: usize,
    pub inventory_regions: usize,
    pub point_rows: usize,
    pub occupied_voxels: usize,
    pub voxel_size_pc: f64,
    pub per_voxel: usize,
    pub max_points: usize,
    pub galactocentric_band_parent_rows: Vec<u64>,
    pub galactocentric_band_point_rows: Vec<u64>,
    pub sky_cells: Vec<u64>,
    pub closest_to_centre_pc: Option<f64>,
    pub farthest_from_centre_pc: Option<f64>,
    pub incomplete_footprint: bool,
    pub note: String,
}
impl Summary {
    fn new() -> Self {
        Self{policy:POLICY.into(),quality_filter:None,held_quality:0,fingerprint:String::new(),source_rows:0,ap_rows:0,joined_rows:0,ap_only_rows:0,valid_3d_rows:0,not_star_candidate:0,held_no_ap:0,held_no_distance:0,held_direction:0,held_interval:0,processed_regions:0,ready_regions:0,inventory_regions:0,point_rows:0,occupied_voxels:0,voxel_size_pc:250.,per_voxel:16,max_points:1_000_000,galactocentric_band_parent_rows:vec![0;RADII.len()-1],galactocentric_band_point_rows:vec![0;RADII.len()-1],sky_cells:vec![0;192],closest_to_centre_pc:None,farthest_from_centre_pc:None,incomplete_footprint:true,note:"Gaia DR4 only; native GSP-Phot model medians and p16/p84. Centre-detail spatial LOD, not a census. Spacing is base/16 inside 2 kpc and doubles in radial bands out to base*4 beyond 64 kpc; only sampling changes, never stellar coordinates. N/k expands valid matched sources only inside fully verified processed regions, not unseen Galactic structure. Sun=(-8.2,0,0) kpc is the adopted centre-guide convention.".into()}
    }
}
#[derive(Clone, Debug, Serialize, Deserialize)]
struct State {
    format: String,
    summary: Summary,
    processed: BTreeMap<String, String>,
    evidence: BTreeMap<String, Vec<Proof>>,
    #[serde(default)]
    verified_files: BTreeMap<String, Stamp>,
}
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
struct Stamp {
    bytes: u64,
    modified_ns: u128,
}
fn stamp(path: &Path) -> Result<Stamp> {
    let m = path.metadata()?;
    Ok(Stamp {
        bytes: m.len(),
        modified_ns: m.modified()?.duration_since(UNIX_EPOCH)?.as_nanos(),
    })
}
#[derive(Default)]
struct Cell {
    n: u64,
    points: BTreeMap<(u64, u64), Point>,
}
impl Cell {
    fn offer(&mut self, p: Point, k: usize) {
        if self.points.len() >= k && self.points.last_key_value().is_some_and(|(key, _)| (p.rank, p.id) >= *key) {
            return;
        }
        self.points.insert((p.rank, p.id), p);
        if self.points.len() > k {
            self.points.pop_last();
        }
    }
}
struct Store {
    state: State,
    cells: HashMap<Key, Cell>,
}
pub struct Loaded {
    pub summary: Summary,
    pub preview: Preview,
    pub points: Vec<Point>,
}

fn digest(data: &[u8]) -> String {
    format!("{:x}", Sha256::digest(data))
}
fn state_fingerprint(state: &State) -> Result<String> {
    // Preserve the existing centre cache contract. Different sampling policies
    // must have different identities even with identical processed regions.
    Ok(if state.summary.policy == QUALITY_POLICY {
        digest(&serde_json::to_vec(&(&state.summary.policy, &state.summary.quality_filter, &state.processed))?)
    } else if population_policy(&state.summary.policy) {
        digest(&serde_json::to_vec(&(&state.summary.policy, &state.processed))?)
    } else { digest(&serde_json::to_vec(&state.processed)?) })
}
fn region_span(region: &str) -> Result<(u64, u64)> {
    ensure!((3..=7).contains(&region.len()), "Invalid native sky region");
    let face = u64::from_str_radix(&region[..1], 16)?;
    ensure!(face < 12, "Invalid HEALPix face");
    let level = region.len() - 1;
    let index = face * 4u64.pow(level as u32) + u64::from_str_radix(&region[1..], 4)?;
    let width = 1u64 << (59 - 2 * level);
    Ok((index * width, (index + 1) * width))
}
fn units(schema: &Schema, n: &str, u: &str) -> Result<()> {
    ensure!(
        schema
            .field_with_name(n)?
            .metadata()
            .get("unit")
            .map(String::as_str)
            == Some(u),
        "Wrong native unit {n}; expected {u}"
    );
    Ok(())
}
fn number(b: &RecordBatch, n: &str, i: usize) -> Result<Option<f64>> {
    let a = b.column_by_name(n).context(format!("Missing {n}"))?;
    if a.is_null(i) {
        return Ok(None);
    }
    if let Some(a) = a.as_any().downcast_ref::<Float64Array>() {
        Ok(Some(a.value(i)))
    } else if let Some(a) = a.as_any().downcast_ref::<Float32Array>() {
        Ok(Some(a.value(i) as f64))
    } else {
        bail!("Wrong floating type {n}")
    }
}
fn integer(b: &RecordBatch, n: &str, i: usize) -> Result<u64> {
    let a = b.column_by_name(n).context(format!("Missing {n}"))?;
    ensure!(!a.is_null(i), "Null {n}");
    if let Some(a) = a.as_any().downcast_ref::<Int64Array>() {
        ensure!(a.value(i) >= 0, "Negative {n}");
        Ok(a.value(i) as u64)
    } else if let Some(a) = a.as_any().downcast_ref::<UInt64Array>() {
        Ok(a.value(i))
    } else {
        bail!("Wrong integer type {n}")
    }
}
fn text(b: &RecordBatch, n: &str, i: usize) -> Result<Option<String>> {
    let a = b.column_by_name(n).context(format!("Missing {n}"))?;
    if a.is_null(i) {
        return Ok(None);
    }
    if let Some(a) = a.as_any().downcast_ref::<StringArray>() {
        return Ok(Some(a.value(i).to_owned()));
    }
    if a.as_any().is::<Int64Array>() || a.as_any().is::<UInt64Array>() {
        return Ok(Some(integer(b, n, i)?.to_string()));
    }
    if let Some(a) = a.as_any().downcast_ref::<arrow_array::Int32Array>() {
        return Ok(Some(a.value(i).to_string()));
    }
    if let Some(a) = a.as_any().downcast_ref::<arrow_array::Int16Array>() {
        return Ok(Some(a.value(i).to_string()));
    }
    bail!("Wrong native text/flag {n}")
}

fn reader(
    path: &Path,
    fields: &[&str],
    native: bool,
    batch: usize,
) -> Result<ParquetRecordBatchReader> {
    let b = ParquetRecordBatchReaderBuilder::try_new(File::open(path)?)?;
    let schema = b.schema();
    if native {
        ensure!(
            schema.metadata().get("format").map(String::as_str)
                == Some("starmaps.native-projection.v1")
                && schema.metadata().get("catalogue").map(String::as_str) == Some("Gaia")
                && schema.metadata().get("release").map(String::as_str) == Some("DR4"),
            "Not a native Gaia DR4 projection"
        );
        if fields.contains(&"ra") {
            units(schema, "ra", "deg")?;
            units(schema, "dec", "deg")?;
            units(schema, "parallax", "mas")?;
            units(schema, "parallax_error", "mas")?;
        }
        for n in [
            "distance_gspphot",
            "distance_gspphot_lower",
            "distance_gspphot_upper",
        ] {
            if fields.contains(&n) {
                units(schema, n, "pc")?;
            }
        }
    }
    let indices = fields
        .iter()
        .map(|n| schema.index_of(n))
        .collect::<std::result::Result<Vec<_>, _>>()?;
    let projection = ProjectionMask::roots(b.parquet_schema(), indices);
    Ok(b.with_projection(projection)
        .with_batch_size(batch)
        .build()?)
}
struct Cursor {
    files: Vec<Proof>,
    next: usize,
    reader: Option<ParquetRecordBatchReader>,
    batch: Option<RecordBatch>,
    row: usize,
    previous: Option<u64>,
    file_rows: u64,
    file_min: Option<u64>,
    file_max: Option<u64>,
    total: u64,
    fields: &'static [&'static str],
}
impl Cursor {
    fn new(mut files: Vec<Proof>, fields: &'static [&'static str]) -> Result<Self> {
        files.sort_by_key(|p| p.id_min);
        ensure!(
            files.windows(2).all(|p| p[0].id_max < p[1].id_min),
            "Overlapping file ID ranges"
        );
        let mut s = Self {
            files,
            next: 0,
            reader: None,
            batch: None,
            row: 0,
            previous: None,
            file_rows: 0,
            file_min: None,
            file_max: None,
            total: 0,
            fields,
        };
        s.advance()?;
        Ok(s)
    }
    fn id(&self) -> Result<Option<u64>> {
        self.batch
            .as_ref()
            .map(|b| integer(b, "source_id", self.row))
            .transpose()
    }
    fn n(&self, n: &str) -> Result<Option<f64>> {
        number(self.batch.as_ref().unwrap(), n, self.row)
    }
    fn i(&self, n: &str) -> Result<u64> {
        integer(self.batch.as_ref().unwrap(), n, self.row)
    }
    fn t(&self, n: &str) -> Result<Option<String>> {
        text(self.batch.as_ref().unwrap(), n, self.row)
    }
    fn advance(&mut self) -> Result<()> {
        if self.batch.is_some() {
            self.row += 1;
        }
        loop {
            if let Some(b) = &self.batch {
                if self.row < b.num_rows() {
                    let id = integer(b, "source_id", self.row)?;
                    ensure!(
                        self.previous.is_none_or(|p| id > p),
                        "Duplicate/unordered Gaia ID"
                    );
                    self.previous = Some(id);
                    self.total += 1;
                    self.file_rows += 1;
                    self.file_min.get_or_insert(id);
                    self.file_max = Some(id);
                    return Ok(());
                }
            }
            self.batch = None;
            if let Some(r) = &mut self.reader {
                if let Some(b) = r.next() {
                    self.batch = Some(b?);
                    self.row = 0;
                    continue;
                }
                let p = &self.files[self.next - 1];
                let (lo, hi) = region_span(&p.entry.region)?;
                ensure!(
                    self.file_rows == p.rows
                        && self.file_min == Some(p.id_min)
                        && self.file_max == Some(p.id_max)
                        && p.id_min >= lo
                        && p.id_max < hi,
                    "Incomplete native file/count/ID/region proof"
                );
                self.reader = None;
            }
            if self.next == self.files.len() {
                return Ok(());
            }
            let p = &self.files[self.next];
            let path = p.path()?;
            ensure!(
                path.metadata()?.len() == p.bytes && sha256_file(&path)? == p.sha256,
                "Changed sealed native projection {}",
                path.display()
            );
            ensure!(
                sha256_file(&safe_file(&p.folder, &p.native_xml)?)?
                    == p.native_xml.trim_end_matches(".xml"),
                "Changed original VO metadata"
            );
            let r = reader(&path, self.fields, true, 65536)?;
            self.reader = Some(r);
            self.next += 1;
            self.file_rows = 0;
            self.file_min = None;
            self.file_max = None;
        }
    }
}

fn inventory(
    root: &Path,
) -> Result<(BTreeMap<String, Vec<(String, String, u64, String)>>, String)> {
    let folder = root.join("worker-0/transport/manifests");
    let mut result = BTreeMap::<String, Vec<(String, String, u64, String)>>::new();
    let mut hashes = Vec::new();
    for kind in ["source", "ap"] {
        let mut sums = HashMap::new();
        for suffix in ["_MD5SUM.txt", "_data_file_sizes.txt"] {
            let p = folder.join(format!("{kind}-{suffix}"));
            let r: serde_json::Value =
                serde_json::from_slice(&fs::read(p.with_extension("txt.http.json"))?)?;
            ensure!(
                r["sha256"].as_str() == Some(&sha256_file(&p)?),
                "Changed official bulk inventory"
            );
            hashes.push(r["sha256"].as_str().unwrap().to_owned());
        }
        for line in fs::read_to_string(folder.join(format!("{kind}-_MD5SUM.txt")))?.lines() {
            let v = line.split_whitespace().collect::<Vec<_>>();
            ensure!(v.len() == 2, "Bad checksum inventory");
            sums.insert(v[1].to_owned(), v[0].to_owned());
        }
        for line in fs::read_to_string(folder.join(format!("{kind}-_data_file_sizes.txt")))?.lines()
        {
            let v = line.split_whitespace().collect::<Vec<_>>();
            ensure!(v.len() == 2, "Bad size inventory");
            let region = v[0]
                .split("region=")
                .nth(1)
                .and_then(|x| x.split('/').next())
                .context("Missing region")?;
            ensure!(
                region.len() >= 3
                    && region.len() <= 7
                    && region.as_bytes()[1..]
                        .iter()
                        .all(|c| (b'0'..=b'3').contains(c)),
                "Bad Gaia sky region"
            );
            result.entry(region.into()).or_default().push((
                kind.into(),
                v[0].into(),
                v[1].parse()?,
                sums.get(v[0]).context("Missing official checksum")?.clone(),
            ));
        }
    }
    let mut spans = result
        .keys()
        .map(|r| region_span(r))
        .collect::<Result<Vec<_>>>()?;
    spans.sort();
    ensure!(
        spans.first().is_some_and(|s| s.0 == 0)
            && spans.last().is_some_and(|s| s.1 == 12 * (1u64 << 59))
            && spans.windows(2).all(|s| s[0].1 == s[1].0),
        "Official native region cover has gaps/overlaps"
    );
    Ok((result, digest(serde_json::to_string(&hashes)?.as_bytes())))
}
fn discover(root: &Path) -> Result<(BTreeMap<String, Vec<Proof>>, usize, String)> {
    let (official, inventory_hash) = inventory(root)?;
    let mut groups = BTreeMap::<String, Vec<Proof>>::new();
    let mut seen = HashSet::new();
    for worker in [0, 1] {
        let folder = root.join(format!("worker-{worker}/retained"));
        if !folder.exists() {
            continue;
        }
        for p in fs::read_dir(&folder)? {
            let p = p?.path();
            if p.extension().and_then(|s| s.to_str()) != Some("json") {
                continue;
            }
            let mut proof: Proof = serde_json::from_slice(&fs::read(&p)?)?;
            ensure!(
                proof.format == "starmaps.gaia-full-file-projection.v1"
                    && proof.status == "verified"
                    && proof.all_native_rows_retained,
                "Unsealed native file"
            );
            let e = &proof.entry;
            let row = (e.product.clone(), e.path.clone(), e.bytes, e.md5.clone());
            ensure!(
                official.get(&e.region).is_some_and(|g| g.contains(&row)),
                "Projection differs from official inventory"
            );
            let product = if e.product == "source" {
                "GaiaSource"
            } else {
                "Astrophysical_parameters/ApXp"
            };
            ensure!(
                e.url
                    == format!(
                        "https://cdn.gea.esac.esa.int/Gaia/gdr4/{product}/{}",
                        e.path.trim_start_matches("./")
                    ),
                "Wrong native source URL"
            );
            ensure!(
                proof.native_receipt["md5"].as_str() == Some(&e.md5)
                    && proof.native_receipt["entry"]["url"].as_str() == Some(&e.url)
                    && proof.native_receipt["sha256"]
                        .as_str()
                        .is_some_and(|s| s.len() == 64),
                "Missing native verification receipt"
            );
            ensure!(
                seen.insert((e.product.clone(), e.path.clone())),
                "Duplicate official file proof"
            );
            proof.folder = folder.clone();
            groups
                .entry(proof.entry.region.clone())
                .or_default()
                .push(proof);
        }
    }
    groups.retain(|region, p| p.len() == official[region].len());
    for p in groups.values_mut() {
        p.sort_by(|a, b| (&a.entry.product, &a.entry.path).cmp(&(&b.entry.product, &b.entry.path)));
    }
    Ok((groups, official.len(), inventory_hash))
}
fn proof_hash(proofs: &[Proof]) -> Result<String> {
    Ok(digest(&serde_json::to_vec(proofs)?))
}
fn priority(proofs: &[Proof]) -> f64 {
    let mut closest = f64::INFINITY;
    for p in proofs
        .iter()
        .filter(|p| p.entry.product == "source")
        .take(1)
    {
        if let Ok(mut r) = reader(
            &p.folder.join(&p.file),
            &["source_id", "ra", "dec", "distance_gspphot"],
            true,
            64,
        ) {
            if let Some(Ok(b)) = r.next() {
                for i in 0..b.num_rows() {
                    if let (Ok(Some(ra)), Ok(Some(dec)), Ok(Some(d))) = (
                        number(&b, "ra", i),
                        number(&b, "dec", i),
                        number(&b, "distance_gspphot", i),
                    ) {
                        if d > 0. && d.is_finite() {
                            if let Some(v) = icrs_direction(Some(ra), Some(dec)) {
                                closest = closest.min(radius(v.map(|x| x * d)));
                            }
                        }
                    }
                }
            }
        }
    }
    closest
}

impl Store {
    fn empty() -> Self {
        Self {
            state: State {
                format: "starmaps.gaia-archive-render-state.v1".into(),
                summary: Summary::new(),
                processed: BTreeMap::new(),
                evidence: BTreeMap::new(),
                verified_files: BTreeMap::new(),
            },
            cells: HashMap::new(),
        }
    }
    fn len(&self) -> usize {
        self.cells.values().map(|c| c.points.len()).sum()
    }
    fn rebin(&mut self) {
        self.state.summary.voxel_size_pc *= 2.;
        let mut cells = HashMap::<Key, Cell>::new();
        let size = self.state.summary.voxel_size_pc;
        let k = self.state.summary.per_voxel;
        for (_, c) in std::mem::take(&mut self.cells) {
            let first = c.points.first_key_value().unwrap().1;
            let key = voxel(first.position(), size);
            let into = cells.entry(key).or_default();
            into.n += c.n;
            for (_, p) in c.points {
                into.offer(p, k);
            }
        }
        self.cells = cells;
    }
    fn add(&mut self, p: Point) {
        let key = if population_policy(&self.state.summary.policy) {(0,0,0,0)} else {voxel(p.position(), self.state.summary.voxel_size_pc)};
        let c = self.cells.entry(key).or_default();
        c.n += 1;
        c.offer(p, self.state.summary.per_voxel);
    }
    fn region(&mut self, region: &str, proofs: Vec<Proof>) -> Result<()> {
        let mut s = Cursor::new(
            proofs
                .iter()
                .filter(|p| p.entry.product == "source")
                .cloned()
                .collect(),
            SOURCE,
        )?;
        let mut a = Cursor::new(
            proofs
                .iter()
                .filter(|p| p.entry.product == "ap")
                .cloned()
                .collect(),
            AP,
        )?;
        let mut added = 0usize;
        while let Some(id) = s.id()? {
            self.state.summary.source_rows += 1;
            let cell = (id >> 55) as usize;
            ensure!(cell < 192, "Invalid Gaia level-2 ID");
            self.state.summary.sky_cells[cell] += 1;
            while a.id()?.is_some_and(|x| x < id) {
                self.state.summary.ap_only_rows += 1;
                a.advance()?;
            }
            let matched = a.id()? == Some(id);
            if matched {
                self.state.summary.joined_rows += 1;
            }
            let stellar = s
                .n("classprob_dsc_combmod_star")?
                .is_some_and(|p| p.is_finite() && p >= 0.9);
            if !stellar {
                self.state.summary.not_star_candidate += 1;
            } else if !matched {
                self.state.summary.held_no_ap += 1;
            } else {
                let d = a.n("distance_gspphot")?;
                let native = s.n("distance_gspphot")?;
                ensure!(
                    match (d, native) {
                        (None, None) => true,
                        (Some(x), Some(y)) => x == y || (x.is_nan() && y.is_nan()),
                        _ => false,
                    },
                    "Main/AP native distance disagreement for {id}"
                );
                let direction = s
                    .n("ra")?
                    .zip(s.n("dec")?)
                    .and_then(|(ra, dec)| icrs_direction(Some(ra), Some(dec)));
                let interval = d
                    .zip(a.n("distance_gspphot_lower")?)
                    .zip(a.n("distance_gspphot_upper")?);
                if !d.is_some_and(|d| d.is_finite() && d > 0.) {
                    self.state.summary.held_no_distance += 1;
                } else if direction.is_none() {
                    self.state.summary.held_direction += 1;
                } else if !interval.is_some_and(|((d, lo), hi)| {
                    lo.is_finite() && hi.is_finite() && lo > 0. && lo <= d && d <= hi
                }) {
                    self.state.summary.held_interval += 1;
                } else {
                    ensure!(
                        s.n("ref_epoch")? == Some(2017.5),
                        "Unexpected native Gaia reference epoch"
                    );
                    let ((d, lo), hi) = interval.unwrap();
                    let native_parallax=s.n("parallax")?;
                    let native_parallax_error=s.n("parallax_error")?;
                    if self.state.summary.quality_filter.is_some_and(|q|!q.matches_measurements(d,lo,hi,native_parallax,native_parallax_error)) {
                        self.state.summary.held_quality+=1;
                    } else {
                    let position = direction.unwrap().map(|x| x * d);
                    let r = radius(position);
                    ensure!(r.is_finite(), "Nonfinite Galactocentric position");
                    let band = RADII
                        .windows(2)
                        .position(|w| r >= w[0] && r < w[1])
                        .context("Invalid Galactic radius")?;
                    self.state.summary.galactocentric_band_parent_rows[band] += 1;
                    self.state.summary.valid_3d_rows += 1;
                    self.state.summary.closest_to_centre_pc = Some(
                        self.state
                            .summary
                            .closest_to_centre_pc
                            .map_or(r, |x| x.min(r)),
                    );
                    self.state.summary.farthest_from_centre_pc = Some(
                        self.state
                            .summary
                            .farthest_from_centre_pc
                            .map_or(r, |x| x.max(r)),
                    );
                    let rank=s.i("random_index")?;
                    let skip=population_policy(&self.state.summary.policy) && self.cells.get(&(0,0,0,0)).is_some_and(|c|
                        c.points.len()>=self.state.summary.per_voxel && c.points.last_key_value().is_some_and(|(key,_)|(rank,id)>=*key));
                    if skip {
                        // Keep the exact parent count without allocating unused
                        // annotations/photometry for a rank outside the prefix.
                        self.cells.get_mut(&(0,0,0,0)).unwrap().n+=1;
                    } else { self.add(Point {
                        id,
                        rank,
                        ra: s.n("ra")?.unwrap(),
                        dec: s.n("dec")?.unwrap(),
                        distance: d,
                        lower: lo,
                        upper: hi,
                        g: s.n("phot_g_mean_mag")?,
                        bp: s.n("phot_bp_mean_mag")?,
                        rp: s.n("phot_rp_mean_mag")?,
                        parallax: native_parallax,
                        parallax_error: native_parallax_error,
                        ra_error: s.n("ra_error")?,
                        dec_error: s.n("dec_error")?,
                        native_type: a.t("spectraltype_espels")?,
                        type_flag: a.t("flags_espels_spectraltype")?,
                        type_mode: a.t("spectraltype_espels_processmode")?,
                        region: region.into(),
                    }); }
                    }
                    added += 1;
                    if added % 65536 == 0 {
                        while self.len() > self.state.summary.max_points {
                            self.rebin();
                        }
                    }
                }
            }
            if matched {
                a.advance()?;
            }
            s.advance()?;
        }
        while a.id()?.is_some() {
            self.state.summary.ap_only_rows += 1;
            a.advance()?;
        }
        self.state.summary.ap_rows += a.total;
        while self.len() > self.state.summary.max_points {
            self.rebin();
        }
        ensure!(
            s.total
                == proofs
                    .iter()
                    .filter(|p| p.entry.product == "source")
                    .map(|p| p.rows)
                    .sum::<u64>()
                && a.total
                    == proofs
                        .iter()
                        .filter(|p| p.entry.product == "ap")
                        .map(|p| p.rows)
                        .sum::<u64>(),
            "Native region completeness failed"
        );
        for p in &proofs {
            self.state
                .verified_files
                .insert(p.entry.url.clone(), stamp(&p.path()?)?);
        }
        self.state
            .processed
            .insert(region.into(), proof_hash(&proofs)?);
        self.state.evidence.insert(region.into(), proofs);
        Ok(())
    }
}

const FLOATS: &[(&str, &str)] = &[
    ("ra_deg", "deg"),
    ("dec_deg", "deg"),
    ("distance_pc", "pc"),
    ("lower_pc", "pc"),
    ("upper_pc", "pc"),
    ("g_mag", "mag"),
    ("bp_mag", "mag"),
    ("rp_mag", "mag"),
    ("parallax_mas", "mas"),
    ("parallax_error_mas", "mas"),
    ("ra_error_mas", "mas"),
    ("dec_error_mas", "mas"),
];
fn batch(store: &Store) -> Result<RecordBatch> {
    let mut keys = store.cells.keys().copied().collect::<Vec<_>>();
    keys.sort_by(|a, b| {
        key_radius(*a, store.state.summary.voxel_size_pc)
            .total_cmp(&key_radius(*b, store.state.summary.voxel_size_pc))
            .then(a.cmp(b))
    });
    let rows = keys
        .iter()
        .flat_map(|k| {
            let c = &store.cells[k];
            c.points
                .values()
                .map(move |p| (p, c.n, c.points.len() as u64))
        })
        .collect::<Vec<_>>();
    let mut fields = Vec::new();
    let mut arrays: Vec<ArrayRef> = Vec::new();
    for (name, values) in [
        ("source_id", rows.iter().map(|r| r.0.id).collect::<Vec<_>>()),
        ("random_index", rows.iter().map(|r| r.0.rank).collect()),
        ("population", rows.iter().map(|r| r.1).collect()),
        ("sample_rows", rows.iter().map(|r| r.2).collect()),
    ] {
        fields.push(Field::new(name, DataType::UInt64, false));
        arrays.push(Arc::new(UInt64Array::from(values)));
    }
    for (j, (name, unit)) in FLOATS.iter().enumerate() {
        let v = rows
            .iter()
            .map(|(p, _, _)| match j {
                0 => Some(p.ra),
                1 => Some(p.dec),
                2 => Some(p.distance),
                3 => Some(p.lower),
                4 => Some(p.upper),
                5 => p.g,
                6 => p.bp,
                7 => p.rp,
                8 => p.parallax,
                9 => p.parallax_error,
                10 => p.ra_error,
                _ => p.dec_error,
            })
            .collect::<Vec<_>>();
        fields.push(
            Field::new(*name, DataType::Float64, true)
                .with_metadata(HashMap::from([("unit".into(), unit.to_string())])),
        );
        arrays.push(Arc::new(Float64Array::from(v)));
    }
    for j in 0..4 {
        let name = ["native_type", "type_flag", "type_mode", "region"][j];
        let values = rows
            .iter()
            .map(|(p, _, _)| match j {
                0 => p.native_type.as_deref(),
                1 => p.type_flag.as_deref(),
                2 => p.type_mode.as_deref(),
                _ => Some(p.region.as_str()),
            })
            .collect::<Vec<_>>();
        fields.push(Field::new(name, DataType::Utf8, true));
        arrays.push(Arc::new(StringArray::from(values)));
    }
    let schema = Schema::new(fields).with_metadata(HashMap::from([
        (
            "format".into(),
            "starmaps.gaia-archive-render-arrow.v1".into(),
        ),
        ("policy".into(), store.state.summary.policy.clone()),
        ("frame".into(), "ICRS".into()),
        ("epoch".into(), "2017.5 TCB".into()),
    ]));
    Ok(RecordBatch::try_new(Arc::new(schema), arrays)?)
}
fn tree_bytes(root: &Path) -> Result<u64> {
    let mut n = 0;
    if root.exists() {
        for e in fs::read_dir(root)? {
            let e = e?;
            if e.file_type()?.is_dir() {
                n += tree_bytes(&e.path())?
            } else {
                n += e.metadata()?.len();
            }
        }
    }
    Ok(n)
}
fn atomic_json(path: &Path, value: &impl Serialize) -> Result<()> {
    let mut t = tempfile::NamedTempFile::new_in(path.parent().unwrap())?;
    serde_json::to_writer(&mut t, value)?;
    t.as_file().sync_all()?;
    t.persist(path)?;
    Ok(())
}
fn read_state(root: &Path) -> Result<Option<(State, RecordBatch)>> {
    let latest = root.join("latest.json");
    if !latest.exists() {
        return Ok(None);
    }
    let pointer: serde_json::Value = serde_json::from_slice(&fs::read(latest)?)?;
    let meta = safe_file(
        root,
        pointer["snapshot"]
            .as_str()
            .context("Missing archive snapshot")?,
    )?;
    ensure!(
        sha256_file(&meta)?
            == pointer["sha256"]
                .as_str()
                .context("Missing snapshot checksum")?,
        "Changed archive rendering manifest"
    );
    let value: serde_json::Value = serde_json::from_slice(&fs::read(meta)?)?;
    let state: State = serde_json::from_value(value["state"].clone())?;
    ensure!(if state.summary.policy==QUALITY_POLICY {state.summary.quality_filter.is_some_and(|q|q.active()&&q.valid())}else{state.summary.quality_filter.is_none()&&state.summary.held_quality==0},"Inconsistent retention-quality metadata");
    ensure!(
        state.format == "starmaps.gaia-archive-render-state.v1" && (state.summary.policy == POLICY || population_policy(&state.summary.policy) || state.summary.policy==QUALITY_POLICY),
        "Unknown archive rendering policy"
    );
    ensure!(
        state.summary.fingerprint == state_fingerprint(&state)?
            && pointer["fingerprint"] == state.summary.fingerprint
            && pointer["point_rows"].as_u64() == Some(state.summary.point_rows as u64)
            && pointer["parent_valid_3d_rows"].as_u64() == Some(state.summary.valid_3d_rows),
        "Inconsistent archive snapshot pointer/population"
    );
    let path = safe_file(
        root,
        value["arrow"].as_str().context("Missing archive Arrow")?,
    )?;
    ensure!(
        sha256_file(&path)?
            == value["arrow_sha256"]
                .as_str()
                .context("Missing Arrow checksum")?,
        "Changed archive point cache"
    );
    let mut r = FileReader::try_new(File::open(path)?, None)?;
    let b = r.next().context("Empty archive point cache")??;
    ensure!(
        r.next().is_none() && b.num_rows() == state.summary.point_rows,
        "Incomplete archive point cache"
    );
    Ok(Some((state, b)))
}
fn restore(state: State, b: &RecordBatch) -> Result<Store> {
    ensure!(
        b.schema().metadata().get("policy").map(String::as_str) == Some(state.summary.policy.as_str()),
        "Wrong point-cache policy"
    );
    for (n, u) in FLOATS {
        units(&b.schema(), n, u)?;
    }
    let mut store = Store {
        state,
        cells: HashMap::new(),
    };
    let mut seen = HashSet::new();
    for i in 0..b.num_rows() {
        let p = Point {
            id: integer(b, "source_id", i)?,
            rank: integer(b, "random_index", i)?,
            ra: number(b, "ra_deg", i)?.context("Missing RA")?,
            dec: number(b, "dec_deg", i)?.context("Missing Dec")?,
            distance: number(b, "distance_pc", i)?.context("Missing median")?,
            lower: number(b, "lower_pc", i)?.context("Missing lower")?,
            upper: number(b, "upper_pc", i)?.context("Missing upper")?,
            g: number(b, "g_mag", i)?,
            bp: number(b, "bp_mag", i)?,
            rp: number(b, "rp_mag", i)?,
            parallax: number(b, "parallax_mas", i)?,
            parallax_error: number(b, "parallax_error_mas", i)?,
            ra_error: number(b, "ra_error_mas", i)?,
            dec_error: number(b, "dec_error_mas", i)?,
            native_type: text(b, "native_type", i)?,
            type_flag: text(b, "type_flag", i)?,
            type_mode: text(b, "type_mode", i)?,
            region: text(b, "region", i)?.context("Missing provenance region")?,
        };
        ensure!(
            seen.insert(p.id)
                && icrs_direction(Some(p.ra), Some(p.dec)).is_some()
                && p.lower > 0.
                && p.lower <= p.distance
                && p.distance <= p.upper
                && p.upper.is_finite(),
            "Invalid/duplicate archive point"
        );
        ensure!(store.state.summary.quality_filter.is_none_or(|q|q.matches(&p)), "Point fails native retention-quality cuts");
        let n = integer(b, "population", i)?;
        let k = integer(b, "sample_rows", i)?;
        ensure!(k > 0 && n >= k, "Invalid spatial sampling counts");
        let key = if population_policy(&store.state.summary.policy) {(0,0,0,0)} else {voxel(p.position(), store.state.summary.voxel_size_pc)};
        let cell = store
            .cells
            .entry(key)
            .or_default();
        ensure!(cell.n == 0 || cell.n == n, "Conflicting voxel populations");
        cell.n = n;
        cell.points.insert((p.rank, p.id), p);
    }
    ensure!(
        store.len() <= store.state.summary.max_points
            && store.cells.len() == store.state.summary.occupied_voxels
            && store.cells.values().map(|c| c.n).sum::<u64>() == store.state.summary.valid_3d_rows,
        "Archive population completeness mismatch"
    );
    let s = &store.state.summary;
    ensure!(
        s.source_rows
            == s.valid_3d_rows
                + s.not_star_candidate
                + s.held_no_ap
                + s.held_no_distance
                + s.held_direction
                + s.held_interval
                + s.held_quality
            && s.ap_rows == s.joined_rows + s.ap_only_rows
            && s.galactocentric_band_parent_rows.iter().sum::<u64>() == s.valid_3d_rows,
        "Archive row accounting mismatch"
    );
    for c in store.cells.values() {
        ensure!(
            c.points.len() == (c.n as usize).min(store.state.summary.per_voxel),
            "Incomplete spatial prefix"
        );
    }
    Ok(store)
}
fn publish(root: &Path, store: &mut Store) -> Result<()> {
    let s = &mut store.state.summary;
    s.point_rows = store.cells.values().map(|c| c.points.len()).sum();
    s.occupied_voxels = store.cells.len();
    s.processed_regions = store.state.processed.len();
    s.incomplete_footprint = s.processed_regions < s.inventory_regions;
    s.galactocentric_band_point_rows.fill(0);
    for c in store.cells.values() {
        for p in c.points.values() {
            let r = radius(p.position());
            if let Some(band) = RADII.windows(2).position(|w| r >= w[0] && r < w[1]) {
                s.galactocentric_band_point_rows[band] += 1;
            }
        }
    }
    store.state.summary.fingerprint = state_fingerprint(&store.state)?;
    let b = batch(store)?;
    let pending = b.get_array_memory_size() as u64 * 2 + 32 * 1024 * 1024;
    let (cap, _) = super::structure::configured_preview_budget()?;
    ensure!(
        tree_bytes(root.parent().unwrap())? + pending <= cap,
        "Archive preview storage cap reached"
    );
    ensure!(
        fs2::available_space(root)? >= (20u64 << 30) + pending,
        "Archive preview free-space reserve reached"
    );
    let stamp = SystemTime::now().duration_since(UNIX_EPOCH)?.as_nanos();
    let arrow = format!("stars-{stamp}.arrow");
    let snapshot = format!("snapshot-{stamp}.json");
    let mut t = tempfile::NamedTempFile::new_in(root)?;
    {
        let mut writer = FileWriter::try_new(&mut t, &b.schema())?;
        writer.write(&b)?;
        writer.finish()?;
    }
    t.as_file().sync_all()?;
    t.persist(root.join(&arrow))?;
    let value = serde_json::json!({"state":store.state,"arrow":arrow,"arrow_sha256":sha256_file(&root.join(&arrow))?});
    atomic_json(&root.join(&snapshot), &value)?;
    let old = fs::read(root.join("latest.json")).ok();
    if let Some(old) = old {
        let old: serde_json::Value = serde_json::from_slice(&old)?;
        atomic_json(&root.join("previous.json"), &old)?;
    }
    atomic_json(
        &root.join("latest.json"),
        &serde_json::json!({"snapshot":snapshot,"sha256":sha256_file(&root.join(&snapshot))?,"fingerprint":store.state.summary.fingerprint,"point_rows":store.state.summary.point_rows,"parent_valid_3d_rows":store.state.summary.valid_3d_rows}),
    )?;
    let mut keep = HashSet::new();
    for name in ["latest.json", "previous.json"] {
        if let Ok(v) = fs::read(root.join(name)) {
            let p: serde_json::Value = serde_json::from_slice(&v)?;
            if let Some(m) = p["snapshot"].as_str() {
                keep.insert(m.to_owned());
                let m: serde_json::Value = serde_json::from_slice(&fs::read(safe_file(root, m)?)?)?;
                if let Some(a) = m["arrow"].as_str() {
                    keep.insert(a.to_owned());
                }
            }
        }
    }
    for entry in fs::read_dir(root)? {
        let p = entry?.path();
        let name = p.file_name().unwrap().to_str().unwrap();
        if (name.starts_with("stars-") && name.ends_with(".arrow")
            || name.starts_with("snapshot-") && name.ends_with(".json"))
            && !keep.contains(name)
        {
            fs::remove_file(p)?;
        }
    }
    Ok(())
}
pub fn fingerprint(root: &Path) -> Result<String> {
    let v: serde_json::Value = serde_json::from_slice(&fs::read(root.join("latest.json"))?)?;
    Ok(v["fingerprint"]
        .as_str()
        .context("Missing archive fingerprint")?
        .into())
}
pub fn update(input: &Path, output: &Path, max_regions: usize) -> Result<Summary> {
    update_policy(input, output, max_regions, POLICY, None)
}
pub fn update_population(input: &Path, output: &Path, max_regions: usize) -> Result<Summary> {
    update_policy(input, output, max_regions, POPULATION_POLICY, None)
}
pub fn update_centre_quality(input:&Path, output:&Path, max_regions:usize, filter:crate::distance_quality::Filter)->Result<Summary> {
    ensure!(filter.active() && filter.valid(), "Active valid retention-quality filter required");
    update_policy(input,output,max_regions,QUALITY_POLICY,Some(filter))
}
fn update_policy(input: &Path, output: &Path, max_regions: usize, policy: &str, quality:Option<crate::distance_quality::Filter>) -> Result<Summary> {
    ensure!(max_regions > 0, "Positive region batch required");
    fs::create_dir_all(output)?;
    let lock = File::create(output.join(".import.lock"))?;
    fs2::FileExt::try_lock_exclusive(&lock)?;
    fs::write(output.join("worker.pid"), std::process::id().to_string())?;
    let (ready, total, inventory_hash) = discover(input)?;
    let mut store = if let Some((state, b)) = read_state(output)? {
        restore(state, &b)?
    } else {
        let mut store = Store::empty();
        if population_policy(policy) {
            let s = &mut store.state.summary;
            s.policy = POPULATION_POLICY.into();
            s.per_voxel = s.max_points;
            s.note = "Gaia DR4 only; native GSP-Phot medians/p16/p84. Exact global first 1,000,000 (random_index,source_id) ranks of eligible matched stars in processed complete regions. No equal spatial quotas. N/k expands that observed parent only; no correction for missing regions, extinction or distance-model bias. Native measurements and uncertainties unchanged.".into();
        }
        if policy==QUALITY_POLICY {
            let s=&mut store.state.summary;
            s.policy=QUALITY_POLICY.into();s.quality_filter=quality;s.max_points=250000;
            s.note="Gaia DR4 only; exact native quality cuts applied before spatial thinning. Counts, voxel N/k and native rank prefixes refer to the qualified parent in processed verified regions. Original measurements/uncertainties preserved; these precision cuts do not certify physical distance accuracy.".into();
        }
        store
    };
    ensure!(store.state.summary.policy == policy, "Output cache uses another sampling policy; choose a separate output directory");
    ensure!(store.state.summary.quality_filter==quality,"Output cache uses another retention-quality filter");
    let inventory_path = output.join("inventory.json");
    if inventory_path.exists() {
        let v: serde_json::Value = serde_json::from_slice(&fs::read(&inventory_path)?)?;
        ensure!(
            v["sha256"] == inventory_hash,
            "Official archive inventory changed"
        );
    } else {
        atomic_json(
            &inventory_path,
            &serde_json::json!({"sha256":inventory_hash}),
        )?;
    }
    let mut stamps_changed = false;
    for (region, hash) in &store.state.processed {
        ensure!(
            ready
                .get(region)
                .is_some_and(|p| proof_hash(p).ok().as_ref() == Some(hash)),
            "Changed/missing processed archive evidence for region {region}"
        );
        for p in &ready[region] {
            let current = stamp(&p.path()?)?;
            if store.state.verified_files.get(&p.entry.url) != Some(&current) {
                ensure!(
                    current.bytes == p.bytes && sha256_file(&p.path()?)? == p.sha256,
                    "Changed processed native file {}",
                    p.file
                );
                store
                    .state
                    .verified_files
                    .insert(p.entry.url.clone(), current);
                stamps_changed = true;
            }
        }
    }
    store.state.summary.ready_regions = ready.len();
    store.state.summary.inventory_regions = total;
    let mut queue = ready
        .iter()
        .filter(|(r, _)| !store.state.processed.contains_key(*r))
        .map(|(r, p)| (if population_policy(policy)||quality.is_some(){p.iter().map(|p|p.bytes).sum::<u64>() as f64}else{priority(p)}, r.clone()))
        .collect::<Vec<_>>();
    queue.sort_by(|a, b| a.0.total_cmp(&b.0).then(a.1.cmp(&b.1)));
    if population_policy(policy) || quality.is_some() {
        // Processing order only, not a row quota: visit distinct native sky
        // cells early, then retain one global random prefix of every row read.
        let mut groups=BTreeMap::<u64,Vec<(f64,String)>>::new();
        for item in queue {groups.entry(region_span(&item.1)?.0>>55).or_default().push(item);}
        let mut groups=groups.into_iter().collect::<Vec<_>>();
        groups.sort_by_key(|(cell,_)|(store.state.summary.sky_cells[*cell as usize],*cell));
        let groups=groups.into_iter().map(|(_,rows)|rows).collect::<Vec<_>>();
        queue=(0..groups.iter().map(Vec::len).max().unwrap_or(0)).flat_map(|i|groups.iter().filter_map(move|g|g.get(i).cloned())).collect();
    }
    let mut changed = stamps_changed;
    for (_, region) in queue.into_iter().take(max_regions) {
        eprintln!("Importing verified native region {region} · {}",if population_policy(policy){"population sky-spread scheduling"}else{"centre-out scheduling"});
        store.region(&region, ready[&region].clone())?;
        changed = true;
    }
    if changed {
        publish(output, &mut store)?;
    }
    Ok(store.state.summary)
}
pub fn load(root: &Path) -> Result<Loaded> {
    let (state, b) = read_state(root)?
        .context("No verified bulk rendering cache yet; run starmaps-catalog import-archive")?;
    let store = restore(state, &b)?;
    let summary = store.state.summary.clone();
    let mut records = Vec::new();
    let mut points = Vec::new();
    let mut keys = store.cells.keys().copied().collect::<Vec<_>>();
    keys.sort_by(|a, b| {
        key_radius(*a, summary.voxel_size_pc)
            .total_cmp(&key_radius(*b, summary.voxel_size_pc))
            .then(a.cmp(b))
    });
    for key in keys {
        let c = &store.cells[&key];
        let k = c.points.len() as u64;
        for p in c.points.values() {
            let position = p.position();
            records.push(PreviewRecord {
                source_id: p.id,
                random_index: p.rank,
                stratum: if population_policy(&summary.policy) {"global-random-prefix".into()} else {format!("gc:{},{},{},{}", key.0, key.1, key.2, key.3)},
                ra_deg: p.ra,
                dec_deg: p.dec,
                direction: icrs_direction(Some(p.ra), Some(p.dec)).unwrap(),
                distance_pc: p.distance,
                lower_pc: Some(p.lower),
                upper_pc: Some(p.upper),
                position: Some(position),
                g_mag: p.g,
                bp_mag: p.bp,
                rp_mag: p.rp,
                parallax_mas: p.parallax,
                parallax_error_mas: p.parallax_error,
                unreliable_astrometry: None,
                model_library: None,
                mcmc_spread: None,
                population: c.n,
                sample_rows: k,
                inclusion_probability: k as f64 / c.n as f64,
                population_weight: c.n as f64 / k as f64,
            });
            points.push(p.clone());
        }
    }
    let min = records
        .iter()
        .map(|r| r.distance_pc)
        .fold(f64::INFINITY, f64::min);
    let max = records.iter().map(|r| r.distance_pc).fold(0., f64::max);
    let preview = Preview {
        strata: Vec::new(),
        summary: PreviewSummary {
            rows: records.len(),
            renderable: records.len(),
            held_invalid_interval: summary.held_interval as usize,
            completed_strata: summary.occupied_voxels,
            planned_strata: summary.occupied_voxels,
            sky_cells: summary.sky_cells.iter().filter(|n| **n > 0).count(),
            distance_shells: summary
                .galactocentric_band_parent_rows
                .iter()
                .filter(|n| **n > 0)
                .count(),
            distance_range_pc: [min, max],
            represented_parent_rows: summary.valid_3d_rows,
            input_sha256: summary.fingerprint.clone(),
            partial: summary.incomplete_footprint,
        },
        progress: SamplingProgress {
            coverage_quota: summary.per_voxel as u64,
            final_quota: summary.per_voxel as u64,
            coverage_complete_strata: summary.occupied_voxels,
            detail_complete_strata: summary.occupied_voxels,
        },
        records,
        cache: Some(root.into()),
    };
    Ok(Loaded {
        summary,
        preview,
        points,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use parquet::arrow::ArrowWriter;
    use starmaps_core::galactic_to_icrs;
    fn point(id: u64, rank: u64, x: f64) -> Point {
        let v = galactic_to_icrs([8200. + x, 100., 100.]);
        let d = v[0].hypot(v[1]).hypot(v[2]);
        Point {
            id,
            rank,
            ra: v[1].atan2(v[0]).to_degrees().rem_euclid(360.),
            dec: v[2].atan2(v[0].hypot(v[1])).to_degrees(),
            distance: d,
            lower: d * 0.9,
            upper: d * 1.1,
            g: Some(12.),
            bp: Some(13.),
            rp: Some(11.),
            parallax: Some(-0.02),
            parallax_error: Some(0.1),
            ra_error: Some(0.2),
            dec_error: None,
            native_type: Some("K".into()),
            type_flag: Some("3".into()),
            type_mode: None,
            region: "000".into(),
        }
    }
    #[test]
    fn population_prefix_is_global_order_independent_and_distinct_from_centre_policy() {
        let all = (0..100).map(|i| point(9007199254740993+i, (i*37)%101, i as f64*700.)).collect::<Vec<_>>();
        let mut expected = all.clone();
        expected.sort_by_key(|p| (p.rank,p.id));
        let mut stores = Vec::new();
        for reverse in [false,true] {
            let mut store = Store::empty();
            store.state.summary.policy=POPULATION_POLICY.into();
            store.state.summary.per_voxel=7;
            store.state.summary.max_points=7;
            let mut rows=all.clone();if reverse {rows.reverse();}
            for p in rows {store.add(p);}
            assert_eq!(store.cells.len(),1);
            let cell=store.cells.values().next().unwrap();
            assert_eq!(cell.n,100);
            assert_eq!(cell.points.values().map(|p|p.id).collect::<Vec<_>>(),expected[..7].iter().map(|p|p.id).collect::<Vec<_>>());
            for p in cell.points.values(){let native=all.iter().find(|q|q.id==p.id).unwrap();assert_eq!(p.position(),native.position());assert_eq!(p.lower,native.lower);}
            let mut centre=store.state.clone();centre.summary.policy=POLICY.into();
            assert_ne!(state_fingerprint(&store.state).unwrap(),state_fingerprint(&centre).unwrap());
            stores.push(store);
        }
        assert_eq!(stores[0].cells.values().next().unwrap().points.keys().collect::<Vec<_>>(),stores[1].cells.values().next().unwrap().points.keys().collect::<Vec<_>>());
    }
    #[test]
    fn coordinates_and_priority_are_centred_on_galaxy_not_sun() {
        assert!((radius([0.; 3]) - 8200.).abs() < 1e-8);
        assert!(radius(galactic_to_icrs([8200., 0., 0.])) < 1e-8);
        assert!(key_radius((0, 0, 0, 0), 250.) < key_radius(voxel([0.; 3], 250.), 250.));
        assert!(spacing(250., detail_band(10.)) < spacing(250., detail_band(8200.)));
    }
    #[test]
    fn coarsening_preserves_exact_random_prefixes_counts_and_positions() {
        let all = (0..100)
            .map(|i| point(9007199254740993 + i, (i * 37) % 101, i as f64 * 7.))
            .collect::<Vec<_>>();
        let mut store = Store::empty();
        store.state.summary.per_voxel = 2;
        for p in &all {
            store.add(p.clone());
        }
        store.rebin();
        let size = store.state.summary.voxel_size_pc;
        let mut expected = HashMap::<Key, Vec<&Point>>::new();
        for p in &all {
            expected
                .entry(voxel(p.position(), size))
                .or_default()
                .push(p);
        }
        assert_eq!(store.cells.values().map(|c| c.n).sum::<u64>(), 100);
        for (key, mut group) in expected {
            group.sort_by_key(|p| (p.rank, p.id));
            let c = &store.cells[&key];
            assert_eq!(
                c.points.keys().copied().collect::<Vec<_>>(),
                group
                    .iter()
                    .take(2)
                    .map(|p| (p.rank, p.id))
                    .collect::<Vec<_>>()
            );
            for p in c.points.values() {
                let original = all.iter().find(|q| q.id == p.id).unwrap();
                assert_eq!(p.position(), original.position());
                assert_eq!(p.lower, original.lower);
            }
        }
    }
    #[test]
    fn arrow_roundtrip_preserves_large_ids_negative_parallax_and_intervals() {
        let mut store = Store::empty();
        let p = point(9007199254740993, 5, 10.);
        store.add(p.clone());
        store.state.summary.valid_3d_rows = 1;
        store.state.summary.source_rows = 1;
        store.state.summary.ap_rows = 1;
        store.state.summary.joined_rows = 1;
        store.state.summary.galactocentric_band_parent_rows[0] = 1;
        store.state.summary.point_rows = 1;
        store.state.summary.occupied_voxels = 1;
        let restored = restore(store.state.clone(), &batch(&store).unwrap()).unwrap();
        let q = restored
            .cells
            .values()
            .next()
            .unwrap()
            .points
            .values()
            .next()
            .unwrap();
        assert_eq!(q.id, p.id);
        assert_eq!(q.parallax, Some(-0.02));
        assert_eq!(q.parallax_error, p.parallax_error);
        assert_eq!(q.distance, p.distance);
        assert_eq!(q.lower, p.lower);
        assert_eq!(q.upper, p.upper);
        assert_eq!(q.dec_error, None);
        assert_eq!(q.type_flag, p.type_flag);
    }
    fn fixture(folder: &Path, kind: &str, ids: Vec<u64>, bad_unit: bool, duplicate: bool) -> Proof {
        fs::create_dir_all(folder).unwrap();
        let fields = if kind == "source" { SOURCE } else { AP };
        let mut schema = Vec::new();
        let mut arrays: Vec<ArrayRef> = Vec::new();
        for &n in fields {
            let (ty, a): (DataType, ArrayRef) = if n == "source_id" {
                let mut v = ids.clone();
                if duplicate {
                    v[1] = v[0];
                }
                (DataType::UInt64, Arc::new(UInt64Array::from(v)))
            } else if n == "random_index" {
                (
                    DataType::UInt64,
                    Arc::new(UInt64Array::from((0..ids.len() as u64).collect::<Vec<_>>())),
                )
            } else if n.starts_with("spectraltype") || n == "flags_espels_spectraltype" {
                (
                    DataType::Utf8,
                    Arc::new(StringArray::from(vec!["K"; ids.len()])),
                )
            } else {
                let v = ids
                    .iter()
                    .map(|id| match n {
                        "ra" => 266.,
                        "dec" => -29.,
                        "ref_epoch" => 2017.5,
                        "classprob_dsc_combmod_star" => {
                            if id % 5 == 2 {
                                0.1
                            } else {
                                0.99
                            }
                        }
                        "distance_gspphot" => 8000.,
                        "distance_gspphot_lower" => {
                            if id % 5 == 0 {
                                9000.
                            } else {
                                7000.
                            }
                        }
                        "distance_gspphot_upper" => 9000.,
                        _ => 0.1,
                    })
                    .collect::<Vec<_>>();
                (DataType::Float64, Arc::new(Float64Array::from(v)))
            };
            let unit = if n == "ra" || n == "dec" {
                "deg"
            } else if n.starts_with("distance_") {
                if bad_unit && n.ends_with("lower") {
                    "kpc"
                } else {
                    "pc"
                }
            } else {
                "mas"
            };
            schema.push(
                Field::new(n, ty, true)
                    .with_metadata(HashMap::from([("unit".into(), unit.into())])),
            );
            arrays.push(a);
        }
        let schema = Arc::new(Schema::new(schema).with_metadata(HashMap::from([
            ("format".into(), "starmaps.native-projection.v1".into()),
            ("catalogue".into(), "Gaia".into()),
            ("release".into(), "DR4".into()),
        ])));
        let path = folder.join(format!("{kind}.parquet"));
        let mut w =
            ArrowWriter::try_new(File::create(&path).unwrap(), schema.clone(), None).unwrap();
        w.write(&RecordBatch::try_new(schema, arrays).unwrap())
            .unwrap();
        w.close().unwrap();
        let xml = b"<isolated-test-fixture/>";
        let xml_name = format!("{}.xml", digest(xml));
        fs::write(folder.join(&xml_name), xml).unwrap();
        Proof {
            format: "starmaps.gaia-full-file-projection.v1".into(),
            status: "verified".into(),
            entry: Entry {
                product: kind.into(),
                path: String::new(),
                region: "000".into(),
                bytes: 0,
                md5: String::new(),
                url: kind.into(),
            },
            native_receipt: serde_json::Value::Null,
            rows: ids.len() as u64,
            id_min: *ids.first().unwrap(),
            id_max: if duplicate {
                ids[0]
            } else {
                *ids.last().unwrap()
            },
            file: format!("{kind}.parquet"),
            bytes: path.metadata().unwrap().len(),
            sha256: sha256_file(&path).unwrap(),
            native_xml: xml_name,
            all_native_rows_retained: true,
            folder: folder.into(),
        }
    }
    #[test]
    fn population_native_join_roundtrip_preserves_counts_and_filtered_prefix() {
        let t=tempfile::tempdir().unwrap();
        let base=9007199254740993;
        let ids=(base..base+100).collect::<Vec<_>>();
        let source=fixture(t.path(),"source",ids.clone(),false,false);
        let ap=fixture(t.path(),"ap",ids.clone(),false,false);
        let mut store=Store::empty();
        store.state.summary.policy=POPULATION_POLICY.into();
        store.state.summary.per_voxel=7;store.state.summary.max_points=7;
        store.region("000",vec![source,ap]).unwrap();
        let expected=ids.iter().copied().filter(|id|id%5!=0 && id%5!=2).collect::<Vec<_>>();
        assert_eq!(store.state.summary.valid_3d_rows,expected.len() as u64);
        assert_eq!(store.cells[&(0,0,0,0)].n,expected.len() as u64);
        store.state.summary.point_rows=7;store.state.summary.occupied_voxels=1;
        let restored=restore(store.state.clone(),&batch(&store).unwrap()).unwrap();
        assert_eq!(restored.cells[&(0,0,0,0)].points.values().map(|p|p.id).collect::<Vec<_>>(),expected[..7]);
        assert_eq!(restored.cells[&(0,0,0,0)].n,expected.len() as u64);
    }
    #[test]
    fn exact_join_accounts_for_orphans_holds_and_all_rows() {
        let t = tempfile::tempdir().unwrap();
        let base = 9007199254740993;
        let source = fixture(
            t.path(),
            "source",
            vec![base, base + 2, base + 4],
            false,
            false,
        );
        let ap = fixture(
            t.path(),
            "ap",
            vec![base, base + 1, base + 2, base + 4],
            false,
            false,
        );
        let mut store = Store::empty();
        store.region("000", vec![source, ap]).unwrap();
        let s = &store.state.summary;
        assert_eq!(s.source_rows, 3);
        assert_eq!(s.ap_rows, 4);
        assert_eq!(s.joined_rows, 3);
        assert_eq!(s.ap_only_rows, 1);
        assert_eq!(
            s.source_rows,
            s.valid_3d_rows
                + s.not_star_candidate
                + s.held_no_distance
                + s.held_direction
                + s.held_interval
                + s.held_no_ap
        );
        assert_eq!(s.valid_3d_rows, 1);
        assert_eq!(s.held_interval, 1);
        assert_eq!(s.not_star_candidate, 1);
    }
    #[test]
    fn wrong_units_duplicate_ids_and_changed_bytes_are_rejected() {
        for mode in 0..3 {
            let t = tempfile::tempdir().unwrap();
            let base = 9007199254740993;
            let source = fixture(t.path(), "source", vec![base, base + 2], false, mode == 1);
            let ap = fixture(t.path(), "ap", vec![base, base + 2], mode == 0, false);
            if mode == 2 {
                fs::write(source.path().unwrap(), b"changed native bytes").unwrap();
            }
            assert!(Store::empty().region("000", vec![source, ap]).is_err());
        }
    }
}
