//! Complete verified catalogue centres; native Mpc distance coordinates, no models.
use crate::extragalactic_text::NativeText;
#[path = "extragalactic_lazy.rs"]
mod lazy;
use anyhow::{Context, Result, ensure};
use arrow_array::{
    Array, Float64Array, RecordBatch, StringArray, UInt8Array, UInt16Array, UInt64Array,
};
use arrow_ipc::reader::FileReader;
pub use lazy::HotRow;
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use starmaps_core::{Camera, icrs_direction};
use std::sync::atomic::{AtomicBool, Ordering};
use std::{
    collections::{HashMap, HashSet},
    fs::{self, File},
    io::Read,
    path::{Path, PathBuf},
};

pub const SKY: u16 = 1;
pub const DIST: u16 = 2;
pub const UNRELIABLE: u16 = 4;
pub const UNRESOLVED: u16 = 8;
pub const ERROR: u16 = 16;
pub const QUALITY_UNKNOWN: u16 = 32;
pub const BASIS: &str =
    "Native catalogue-distance coordinates · Mpc · luminosity distance is not comoving separation";
pub const METHODS: [&str; 5] = [
    "Unspecified/native method",
    "Distance-based",
    "Spectroscopic redshift",
    "Photometric redshift",
    "Other redshift/native method",
];

#[derive(Clone, Debug, Deserialize, Serialize)]
pub struct Part {
    pub path: PathBuf,
    pub sha256: String,
    pub bytes: u64,
    pub rows: usize,
    pub source_parquet: PathBuf,
    pub source_parquet_sha256: String,
}
#[derive(Clone, Debug, Deserialize, Serialize)]
pub struct Source {
    pub source: String,
    pub label: String,
    pub parts: Vec<Part>,
    pub records: usize,
    pub galaxy_records: usize,
    pub target_records: usize,
}
impl Source {
    pub fn generation(&self) -> String {
        self.parts
            .iter()
            .map(|p| p.sha256.as_str())
            .collect::<String>()
    }
}
#[derive(Clone, Debug, Deserialize)]
pub struct Index {
    pub format: String,
    pub fingerprint: String,
    pub collections: Vec<Source>,
}
pub fn default_index() -> PathBuf {
    crate::repository().join("datasets/extragalactic-render/index.json")
}
pub fn index(path: &Path) -> Result<Index> {
    let bytes = fs::read(path).context("Run scripts/publish_galaxy_catalogues.py")?;
    ensure!(
        bytes.len() < 8 * 1024 * 1024,
        "Catalogue index exceeds metadata budget"
    );
    let mut result: Index = serde_json::from_slice(&bytes)?;
    ensure!(
        result.format == "starmaps.galaxy-render-index.v1",
        "Unknown galaxy render format"
    );
    let sga = crate::repository().join("datasets/sga-2020/render-source.json");
    if sga.exists() {
        let source: Source = serde_json::from_slice(&fs::read(sga)?)?;
        ensure!(source.source=="sga"&&source.records==383620,"Incomplete SGA source");
        if !result.collections.iter().any(|s|s.source=="sga"){
            result.fingerprint.push_str(&source.generation());
            result.collections.push(source);
        }
    }
    for part in result.collections.iter_mut().flat_map(|source| &mut source.parts) {
        part.path = crate::catalogue_path(&part.path);
        part.source_parquet = crate::catalogue_path(&part.source_parquet);
    }
    Ok(result)
}
#[derive(Clone, Debug)]
pub struct Row {
    pub id: NativeText,
    pub name: NativeText,
    pub aliases: NativeText,
    pub source_row: u64,
    pub ra: f64,
    pub dec: f64,
    pub distance: f64,
    pub error: f64,
    pub lower: f64,
    pub upper: f64,
    pub redshift: f64,
    pub redshift_error: f64,
    pub magnitude: f64,
    pub flags: u16,
    pub kind: u8,
    pub method: u8,
    pub native_type: u16,
    pub native_method: u16,
}
impl Row {
    pub fn direction(&self) -> Option<[f64; 3]> {
        icrs_direction(Some(self.ra), Some(self.dec))
    }
    pub fn position(&self) -> Option<[f64; 3]> {
        (self.flags & (SKY | DIST | UNRESOLVED) == SKY | DIST)
            .then(|| self.direction().unwrap().map(|v| v * self.distance))
    }
    pub fn label(&self) -> String {
        if self.flags & UNRESOLVED != 0 {
            format!(
                "Unresolved source row {} · native ID {}",
                self.source_row, self.id
            )
        } else if !self.name.is_empty() && self.name != "-" {
            format!("{} · {}", self.name, self.id)
        } else {
            self.id.to_string()
        }
    }
}
pub struct Data {
    pub source: Source,
    pub rows: Vec<Row>,
    pub types: Vec<String>,
    pub methods: Vec<String>,
    pub max_distance: f64,
    lazy: Option<lazy::Store>,
}
impl Data {
    pub fn len(&self) -> usize {
        self.lazy.as_ref().map_or(self.rows.len(), |s| s.hot.len())
    }
    pub fn is_lazy(&self) -> bool {
        self.lazy.is_some()
    }
    pub fn hot(&self, i: usize) -> Option<HotRow> {
        if let Some(store) = &self.lazy {
            store.hot.get(i).copied()
        } else {
            self.rows.get(i).map(HotRow::from)
        }
    }
    pub fn cached_row(&self, i: usize) -> Option<Row> {
        self.lazy
            .as_ref()
            .map_or_else(|| self.rows.get(i).cloned(), |s| s.cached_row(i))
    }
    pub fn row(&self, i: usize) -> Result<Row> {
        if let Some(store) = &self.lazy {
            store.row(i)
        } else {
            self.rows
                .get(i)
                .cloned()
                .context("Galaxy row outside catalogue")
        }
    }
    pub fn find_source_row(&self, locator: u64) -> Option<usize> {
        if let Some(s) = &self.lazy {
            s.hot.iter().position(|r| r.source_row == locator)
        } else {
            self.rows.iter().position(|r| r.source_row == locator)
        }
    }
    pub fn find_label(&self, query: &str) -> Result<Option<usize>> {
        let _activity=crate::user_activity::UserActivity::begin("Finding the requested catalogue object");
        if let Some(s) = &self.lazy {
            s.find_label(query)
        } else {
            Ok(self.rows.iter().position(|r| {
                label_matches(&r.id, query)
                    || label_matches(&r.name, query)
                    || r.aliases.split('|').any(|a| label_matches(a, query))
            }))
        }
    }
    pub fn memory_audit(&self) -> serde_json::Value {
        if let Some(s) = &self.lazy {
            s.audit()
        } else {
            serde_json::json!({"lazy_details":false,"resident_records":self.rows.len(),"row_struct_bytes":self.rows.capacity()*std::mem::size_of::<Row>()})
        }
    }
    pub fn estimated_resident_bytes(&self)->usize {
        if self.is_lazy() {
            self.len()*std::mem::size_of::<HotRow>()+lazy::PAGE_BUDGET+512*1024
        } else {
            self.rows.capacity()*std::mem::size_of::<Row>()+self.rows.iter().map(|r|r.id.len()+r.name.len()+r.aliases.len()).sum::<usize>()
        }
    }
}
fn column<'a, T: Array + 'static>(batch: &'a RecordBatch, name: &str) -> Result<&'a T> {
    batch
        .column_by_name(name)
        .with_context(|| format!("Missing {name}"))?
        .as_any()
        .downcast_ref::<T>()
        .with_context(|| format!("Wrong display type for {name}"))
}
fn text(array: &StringArray, i: usize) -> &str {
    if array.is_null(i) { "" } else { array.value(i) }
}
// Dense native file locators use a bit each. Unexpected sparse locators are
// still preserved and checked exactly, without allocating a huge hash table.
struct Locators {
    dense: Vec<u64>,
    bound: u64,
    sparse: HashSet<u64>,
}
impl Locators {
    fn new(rows: usize) -> Self {
        Self {
            dense: vec![0; rows / 64 + 1],
            bound: rows as u64,
            sparse: HashSet::new(),
        }
    }
    fn insert(&mut self, value: u64) -> bool {
        if value > self.bound {
            return self.sparse.insert(value);
        }
        let word = &mut self.dense[value as usize / 64];
        let bit = 1u64 << (value % 64);
        let fresh = *word & bit == 0;
        *word |= bit;
        fresh
    }
}
fn intern(value: &str, labels: &mut Vec<String>, lookup: &mut HashMap<String, u16>) -> Result<u16> {
    if let Some(&v) = lookup.get(value) {
        return Ok(v);
    }
    ensure!(
        labels.len() < u16::MAX as usize,
        "Too many native label codes"
    );
    let code = labels.len() as u16;
    labels.push(value.into());
    lookup.insert(value.into(), code);
    Ok(code)
}
fn check_cancel(cancel: Option<&AtomicBool>) -> Result<()> {
    ensure!(
        !cancel.is_some_and(|c| c.load(Ordering::Relaxed)),
        "Catalogue operation cancelled"
    );
    Ok(())
}
fn open_verified(
    part: &Part,
    source: &Source,
    cancel: Option<&AtomicBool>,
) -> Result<FileReader<File>> {
    crate::launch_diagnostics::event("catalogue_stat",Some(&part.path));
    ensure!(
        fs::metadata(&part.path)?.len() == part.bytes && part.bytes < 2 * 1024 * 1024 * 1024,
        "Render cache size changed"
    );
    crate::launch_diagnostics::event("catalogue_open_start",Some(&part.path));
    let mut file = File::open(&part.path)?;
    crate::launch_diagnostics::event("catalogue_opened",Some(&part.path));
    let mut digest = Sha256::new();
    let mut buf = vec![0; 4 * 1024 * 1024];
    loop {
        let n = file.read(&mut buf)?;
        if n == 0 {
            break;
        }
        check_cancel(cancel)?;
        digest.update(&buf[..n]);
    }
    ensure!(
        format!("{:x}", digest.finalize()) == part.sha256,
        "Galaxy render cache checksum mismatch"
    );
    crate::launch_diagnostics::event("catalogue_sha256_verified",Some(&part.path));
    let reader = FileReader::try_new(file, None)?;
    ensure!(
        reader.schema().metadata().get("format").map(String::as_str)
            == Some("starmaps.galaxy-render.v1"),
        "Unknown galaxy part schema"
    );
    ensure!(
        reader.schema().metadata().get("native_parquet_sha256")
            == Some(&part.source_parquet_sha256),
        "Galaxy source provenance mismatch"
    );
    ensure!(
        reader.schema().metadata().get("source") == Some(&source.source),
        "Galaxy source catalogue mismatch"
    );
    for (name, unit) in [
        ("ra_deg", "deg"),
        ("dec_deg", "deg"),
        ("distance_mpc", "Mpc"),
        ("error_mpc", "Mpc"),
        ("lower_mpc", "Mpc"),
        ("upper_mpc", "Mpc"),
        ("redshift", "dimensionless"),
        ("redshift_error", "dimensionless"),
        ("magnitude", "mag"),
    ] {
        ensure!(
            reader
                .schema()
                .field_with_name(name)?
                .metadata()
                .get("display_unit")
                .map(String::as_str)
                == Some(unit),
            "Galaxy display unit mismatch for {name}"
        );
    }
    Ok(reader)
}
pub fn load_for_view(source: &Source, cancel: &AtomicBool) -> Result<Data> {
    let _activity=crate::user_activity::UserActivity::begin("Loading the selected galaxy catalogue");
    if source.source == "glade" && source.records >= 5_000_000 {
        load_lazy(source, Some(cancel))
    } else {
        load_inner(source, Some(cancel))
    }
}
pub fn load_lazy(source: &Source, cancel: Option<&AtomicBool>) -> Result<Data> {
    lazy::load(source, cancel)
}
pub fn select_for_view(data: &Data, filter: &Filter, cancel: &AtomicBool) -> Result<Selection> {
    let _activity=crate::user_activity::UserActivity::begin("Filtering the selected galaxy catalogue");
    if let Some(store) = &data.lazy {
        store.select(filter, cancel)
    } else {
        check_cancel(Some(cancel))?;
        Ok(select(data, filter))
    }
}
pub fn load(source: &Source) -> Result<Data> {
    load_inner(source, None)
}
fn load_inner(source: &Source, cancel: Option<&AtomicBool>) -> Result<Data> {
    ensure!(
        source.records <= 30_000_000 && source.parts.len() <= 256,
        "Catalogue exceeds current renderer bounds"
    );
    let mut result = Data {
        source: source.clone(),
        rows: Vec::with_capacity(source.records),
        types: Vec::new(),
        methods: Vec::new(),
        max_distance: 1.,
        lazy: None,
    };
    let (mut type_lookup, mut method_lookup) = (HashMap::new(), HashMap::new());
    let mut locators = Locators::new(source.records);
    for part in &source.parts {
        let reader = open_verified(part, source, cancel)?;
        let before = result.rows.len();
        for batch in reader {
            check_cancel(cancel)?;
            let batch = batch?;
            let flags = column::<UInt16Array>(&batch, "flags")?;
            let rows = column::<UInt64Array>(&batch, "source_row")?;
            let floats = [
                "ra_deg",
                "dec_deg",
                "distance_mpc",
                "error_mpc",
                "lower_mpc",
                "upper_mpc",
                "redshift",
                "redshift_error",
                "magnitude",
            ]
            .into_iter()
            .map(|name| column::<Float64Array>(&batch, name))
            .collect::<Result<Vec<_>>>()?;
            let texts = [
                "native_id",
                "native_name",
                "native_aliases",
                "native_type",
                "native_method",
            ]
            .into_iter()
            .map(|name| column::<StringArray>(&batch, name))
            .collect::<Result<Vec<_>>>()?;
            let kinds = column::<UInt8Array>(&batch, "kind")?;
            let methods = column::<UInt8Array>(&batch, "method")?;
            for i in 0..batch.num_rows() {
                let number = |j: usize| {
                    if floats[j].is_null(i) {
                        f64::NAN
                    } else {
                        floats[j].value(i)
                    }
                };
                let row = Row {
                    id: text(texts[0], i).into(),
                    name: text(texts[1], i).into(),
                    aliases: text(texts[2], i).into(),
                    source_row: rows.value(i),
                    ra: number(0),
                    dec: number(1),
                    distance: number(2),
                    error: number(3),
                    lower: number(4),
                    upper: number(5),
                    redshift: number(6),
                    redshift_error: number(7),
                    magnitude: number(8),
                    flags: flags.value(i),
                    kind: kinds.value(i),
                    method: methods.value(i),
                    native_type: intern(text(texts[3], i), &mut result.types, &mut type_lookup)?,
                    native_method: intern(
                        text(texts[4], i),
                        &mut result.methods,
                        &mut method_lookup,
                    )?,
                };
                ensure!(
                    locators.insert(row.source_row),
                    "Repeated native record locator across galaxy parts"
                );
                ensure!(row.kind <= 4 && row.method <= 4, "Unreviewed display code");
                ensure!(
                    row.flags & SKY == 0 || row.direction().is_some(),
                    "Invalid native sky direction flagged usable"
                );
                ensure!(
                    row.flags & DIST == 0 || (row.distance.is_finite() && row.distance > 0.),
                    "Invalid native distance flagged usable"
                );
                if row.position().is_some() {
                    result.max_distance = result.max_distance.max(row.distance);
                }
                result.rows.push(row);
            }
        }
        ensure!(
            result.rows.len() - before == part.rows,
            "Galaxy part completeness mismatch"
        );
    }
    ensure!(
        result.rows.len() == source.records,
        "Galaxy catalogue completeness mismatch"
    );
    ensure!(
        result.rows.iter().filter(|r| r.kind == 0).count() == source.galaxy_records,
        "Galaxy native-type inventory mismatch"
    );
    Ok(result)
}

#[derive(Clone, Debug, PartialEq)]
pub struct Filter {
    pub query: String,
    pub kind: u8,
    pub quality: u8,
    pub sky: bool,
    pub max_distance: f64,
}
impl Default for Filter {
    fn default() -> Self {
        Self {
            query: String::new(),
            kind: 0,
            quality: 0,
            sky: false,
            max_distance: f64::INFINITY,
        }
    }
}
impl Filter {
    pub fn metadata_matches(&self, r: &Row) -> bool {
        let kind = match self.kind {
            0 => r.kind == 0,
            1 => r.kind <= 1,
            2 => r.kind == 2,
            _ => true,
        };
        let query = self.query.is_empty()
            || label_matches(&r.id, &self.query)
            || label_matches(&r.name, &self.query)
            || r.aliases.split('|').any(|a| label_matches(a, &self.query));
        let quality = match self.quality {
            1 => r.method == 1 || r.flags & UNRELIABLE == 0,
            2 => r.method == 1,
            3 => r.flags & (DIST | ERROR) == DIST | ERROR && r.error / r.distance <= 0.3,
            _ => true,
        };
        kind && query
            && quality
            && (self.max_distance.is_infinite()
                || (r.flags & DIST != 0 && r.distance <= self.max_distance))
    }
    pub fn visible(&self, r: &Row) -> bool {
        self.metadata_matches(r)
            && if self.sky {
                r.flags & SKY != 0
            } else {
                r.position().is_some()
            }
    }
}
pub struct LabelQuery {
    query: String,
    compact: Vec<u8>,
    canonical: Option<(&'static str, u64)>,
}
impl LabelQuery {
    pub fn new(query: &str) -> Self {
        let query = query.to_lowercase();
        let compact = query.bytes().filter(|b| *b != b' ').collect();
        let canonical = Self::canonical(&query);
        Self {
            query,
            compact,
            canonical,
        }
    }
    fn canonical(value: &str) -> Option<(&'static str, u64)> {
        let compact = || {
            value
                .bytes()
                .filter(|b| *b != b' ')
                .map(|b| b.to_ascii_lowercase())
        };
        for (prefix, key) in [
            ("messier", "m"),
            ("ngc", "ngc"),
            ("pgc", "pgc"),
            ("ic", "ic"),
            ("m", "m"),
        ] {
            let mut chars = compact();
            if !prefix.bytes().all(|b| chars.next() == Some(b)) {
                continue;
            }
            let mut chars = chars.peekable();
            if chars.peek() == Some(&b'+') {
                chars.next();
            }
            let (mut n, mut any) = (0u64, false);
            let mut valid = true;
            for b in chars {
                if !b.is_ascii_digit() {
                    valid = false;
                    break;
                }
                if let Some(value) = n
                    .checked_mul(10)
                    .and_then(|n| n.checked_add((b - b'0') as u64))
                {
                    n = value;
                    any = true;
                } else {
                    valid = false;
                    break;
                }
            }
            if valid && any {
                return Some((key, n));
            }
        }
        None
    }
    pub fn matches(&self, value: &str) -> bool {
        if !value.is_ascii() {
            let folded = value.to_lowercase();
            if folded.contains(&self.query)
                || folded.bytes().filter(|b| *b != b' ').eq(self.compact.iter().copied()) {
                return true;
            }
        }
        if self.query.is_empty()
            || value
                .as_bytes()
                .windows(self.query.len())
                .any(|w| w.eq_ignore_ascii_case(self.query.as_bytes()))
        {
            return true;
        }
        if value
            .bytes()
            .filter(|b| *b != b' ')
            .map(|b| b.to_ascii_lowercase())
            .eq(self.compact.iter().copied())
        {
            return true;
        }
        self.canonical
            .is_some_and(|q| Self::canonical(value) == Some(q))
    }
}
pub fn label_matches(value: &str, query: &str) -> bool {
    LabelQuery::new(query).matches(value)
}
pub struct Selection {
    pub indices: Vec<u32>,
    pub gpu_bytes: Vec<u8>,
    pub matched: usize,
    pub held: usize,
    pub max_distance: f64,
}
pub fn select(data: &Data, filter: &Filter) -> Selection {
    let mut result = Selection {
        indices: Vec::new(),
        gpu_bytes: Vec::new(),
        matched: 0,
        held: 0,
        max_distance: 1.,
    };
    for (i, row) in data.rows.iter().enumerate() {
        if !filter.metadata_matches(row) {
            continue;
        }
        result.matched += 1;
        let world = if filter.sky {
            if row.flags & SKY != 0 {
                row.direction()
            } else {
                None
            }
        } else {
            row.position()
        };
        let Some(v) = world else {
            result.held += 1;
            continue;
        };
        result.indices.push(i as u32);
        if row.distance.is_finite() && row.distance > 0. {
            result.max_distance = result.max_distance.max(row.distance);
        }
        for value in [v[0] as f32, v[1] as f32, v[2] as f32, row.method as f32] {
            result.gpu_bytes.extend(value.to_ne_bytes());
        }
    }
    result
}
pub fn project(
    camera: &Camera,
    world: [f64; 3],
    target: [f64; 3],
    size: [f64; 2],
    scale: f64,
    sky: bool,
    fov: f64,
) -> Option<[f64; 2]> {
    if sky {
        camera.sky(world, size, fov)
    } else {
        crate::extragalactic::project(camera, world, target, size, scale)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn row() -> Row {
        Row {
            id: "native galaxy".into(),
            name: "".into(),
            aliases: "".into(),
            source_row: 12,
            ra: 180.,
            dec: 0.,
            distance: 100.,
            error: 20.,
            lower: 80.,
            upper: 130.,
            redshift: 0.02,
            redshift_error: 0.001,
            magnitude: 12.,
            flags: SKY | DIST | ERROR,
            kind: 0,
            method: 3,
            native_type: 0,
            native_method: 0,
        }
    }
    #[test]
    fn published_catalogue_labels_are_searchable_without_guessed_crossmatches() {
        assert!(label_matches("MESSIER 031", "M31"));
        assert!(label_matches("NGC0224", "NGC224"));
        assert!(label_matches("Étoile 01", "éTOILE01"));
        assert!(label_matches("Étoile 01", "ÉTOILE"));
        assert!(!label_matches("GLADE224", "PGC224"));
    }
    #[test]
    fn native_distance_coordinates_and_unknown_positions_are_not_invented() {
        let mut r = row();
        let p = r.position().unwrap();
        assert!((p[0] + 100.).abs() < 1e-12);
        assert_eq!(r.distance, 100.);
        assert_eq!(r.error, 20.);
        r.flags &= !DIST;
        assert!(r.position().is_none());
        assert!(
            Filter {
                sky: true,
                ..Filter::default()
            }
            .visible(&r)
        );
        assert!(!Filter::default().visible(&r));
        r.flags |= DIST | UNRESOLVED;
        assert!(r.position().is_none());
    }
    #[test]
    fn explicit_type_and_quality_filters_keep_native_values_and_no_draw_budget() {
        let mut r = row();
        let f = Filter {
            quality: 3,
            ..Filter::default()
        };
        assert!(f.visible(&r));
        r.error = 40.;
        assert!(!f.visible(&r));
        assert_eq!(r.error, 40.);
        r.flags |= UNRELIABLE;
        assert!(
            !Filter {
                quality: 1,
                ..Filter::default()
            }
            .visible(&r)
        );
        // A bad redshift does not invalidate a separately adopted independent distance.
        r.method = 1;
        assert!(
            Filter {
                quality: 1,
                ..Filter::default()
            }
            .visible(&r)
        );
        r.kind = 2;
        assert!(!Filter::default().visible(&r));
        assert!(
            Filter {
                kind: 2,
                ..Filter::default()
            }
            .visible(&r)
        );
        let data = Data {
            lazy: None,
            source: Source {
                source: "test".into(),
                label: "test".into(),
                parts: vec![],
                records: 1000,
                galaxy_records: 1000,
                target_records: 1000,
            },
            rows: vec![row(); 1000],
            types: vec![],
            methods: vec![],
            max_distance: 100.,
        };
        let selected = select(&data, &Filter::default());
        assert_eq!(selected.indices.len(), 1000);
        assert_eq!(selected.gpu_bytes.len(), 16000);
    }
}

/// Pick the actual uploaded f32 positions on a worker; no per-click trigonometry
/// or catalogue-sized work is needed on the UI thread.
#[derive(Clone)]
pub struct PickView {
    pub camera: Camera,
    pub target: [f64; 3],
    pub size: [f64; 2],
    pub scale: f64,
    pub sky: bool,
    pub fov: f64,
    pub click: [f64; 2],
}
pub fn pick_uploaded(bytes: &[u8], indices: &[u32], view: &PickView) -> Option<usize> {
    let mut best = 100.;
    let mut pick = None;
    for (point, &index) in bytes.chunks_exact(16).zip(indices) {
        let value =
            |offset| f32::from_ne_bytes(point[offset..offset + 4].try_into().unwrap()) as f64;
        if value(12) < 0. {
            continue;
        }
        if let Some([x, y]) = project(
            &view.camera,
            [value(0), value(4), value(8)],
            view.target,
            view.size,
            view.scale,
            view.sky,
            view.fov,
        ) {
            if x < 0. || y < 0. || x >= view.size[0] || y >= view.size[1] {
                continue;
            }
            let distance = (x - view.click[0]).powi(2) + (y - view.click[1]).powi(2);
            if distance < best {
                best = distance;
                pick = Some(index as usize);
            }
        }
    }
    pick
}

#[cfg(test)]
mod performance_tests {
    use super::*;
    #[test]
    fn locator_bitmap_rejects_dense_and_sparse_duplicates_without_requiring_dense_input() {
        let mut seen = Locators::new(65);
        for value in [0, 1, 63, 64, 65, 66, u64::MAX] {
            assert!(seen.insert(value));
            assert!(!seen.insert(value));
        }
    }
    #[test]
    fn worker_pick_uses_uploaded_coordinates_and_retains_native_indices() {
        let mut bytes = Vec::new();
        for point in [[0_f32, 0., 0., 1.], [1., 0., 0., 1.], [0., 0., 0., -1.]] {
            for v in point {
                bytes.extend(v.to_ne_bytes());
            }
        }
        let view = PickView {
            camera: Camera::north_up(0., 0.),
            target: [0.; 3],
            size: [800., 600.],
            scale: 100.,
            sky: false,
            fov: 60.,
            click: [400., 300.],
        };
        assert_eq!(pick_uploaded(&bytes, &[123, 456, 789], &view), Some(123));
        let mut miss = view.clone();
        miss.click = [5., 5.];
        assert_eq!(pick_uploaded(&bytes, &[123, 456, 789], &miss), None);
        let mut mask = bytes.clone();
        mask[12..16].copy_from_slice(&(-1_f32).to_ne_bytes());
        // The second point is also along the line of sight; its native index is preserved.
        assert_eq!(pick_uploaded(&mask, &[123, 456, 789], &view), Some(456));
    }
}
