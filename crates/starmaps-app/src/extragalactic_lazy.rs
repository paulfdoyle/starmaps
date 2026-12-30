//! Compact all-row index and bounded on-demand native detail pages.
use super::*;
use std::sync::{Arc, Mutex};
#[path = "extragalactic_numeric_cache.rs"]
mod numeric_cache;

pub const PAGE_BUDGET: usize = 64 * 1024 * 1024;
const ROW_BUDGET: usize = 512;
const PAGE_COUNT: usize = 4;

/// IPC columns usually slice the same allocation. Count it once, including
/// validity buffers, rather than charging the entire IPC body for every column.
fn batch_buffer_bytes(batch: &RecordBatch) -> usize {
    let mut allocations = HashMap::<usize, usize>::new();
    for array in batch.columns() {
        let data = array.to_data();
        // The verified native schema contains only primitive and UTF-8 fields.
        debug_assert!(data.child_data().is_empty());
        for buffer in data
            .buffers()
            .iter()
            .chain(data.nulls().map(|n| n.buffer()))
        {
            let bytes = buffer.capacity().max(buffer.ptr_offset() + buffer.len());
            allocations
                .entry(buffer.data_ptr().as_ptr() as usize)
                .and_modify(|b| *b = (*b).max(bytes))
                .or_insert(bytes);
        }
    }
    allocations.values().sum()
}
#[derive(Clone, Copy, Debug)]
pub struct HotRow {
    pub ra: f64,
    pub dec: f64,
    pub distance: f64,
    pub error: f64,
    pub source_row: u64,
    pub flags: u16,
    pub native_type: u16,
    pub native_method: u16,
    pub kind: u8,
    pub method: u8,
}
impl From<&Row> for HotRow {
    fn from(r: &Row) -> Self {
        Self {
            ra: r.ra,
            dec: r.dec,
            distance: r.distance,
            error: r.error,
            source_row: r.source_row,
            flags: r.flags,
            native_type: r.native_type,
            native_method: r.native_method,
            kind: r.kind,
            method: r.method,
        }
    }
}
impl HotRow {
    pub fn direction(&self) -> Option<[f64; 3]> {
        icrs_direction(Some(self.ra), Some(self.dec))
    }
    pub fn position(&self) -> Option<[f64; 3]> {
        (self.flags & (SKY | DIST | UNRESOLVED) == SKY | DIST)
            .then(|| self.direction().unwrap().map(|v| v * self.distance))
    }
    fn numeric_matches(&self, f: &Filter) -> bool {
        let kind = match f.kind {
            0 => self.kind == 0,
            1 => self.kind <= 1,
            2 => self.kind == 2,
            _ => true,
        };
        let quality = match f.quality {
            1 => self.method == 1 || self.flags & UNRELIABLE == 0,
            2 => self.method == 1,
            3 => self.flags & (DIST | ERROR) == DIST | ERROR && self.error / self.distance <= 0.3,
            _ => true,
        };
        kind && quality
            && (f.max_distance.is_infinite()
                || (self.flags & DIST != 0 && self.distance <= f.max_distance))
    }
}
#[derive(Clone, Serialize, Deserialize)]
struct Batch {
    part: usize,
    batch: usize,
    start: usize,
    rows: usize,
}
struct Page {
    key: usize,
    batch: Arc<RecordBatch>,
    bytes: usize,
    used: u64,
}
#[derive(Default)]
struct Cache {
    pages: Vec<Page>,
    rows: HashMap<usize, (Row, u64)>,
    tick: u64,
    hits: u64,
    misses: u64,
}
pub(super) struct Store {
    pub hot: Vec<HotRow>,
    source: Source,
    numeric_cache: bool,
    readers: Vec<Mutex<Option<FileReader<File>>>>,
    batches: Vec<Batch>,
    cache: Mutex<Cache>,
}
impl Store {
    fn read_batch(&self, key: usize) -> Result<Arc<RecordBatch>> {
        let location = &self.batches[key];
        let mut reader = self.readers[location.part].lock().unwrap();
        if reader.is_none() {
            *reader = Some(open_verified(
                &self.source.parts[location.part],
                &self.source,
                None,
            )?);
        }
        let reader = reader.as_mut().unwrap();
        reader.set_index(location.batch)?;
        let batch = reader.next().context("Missing native detail batch")??;
        ensure!(
            batch.num_rows() == location.rows,
            "Native detail page inventory changed"
        );
        Ok(Arc::new(batch))
    }
    fn page(&self, key: usize) -> Result<Arc<RecordBatch>> {
        {
            let mut cache = self.cache.lock().unwrap();
            cache.tick += 1;
            let tick = cache.tick;
            if let Some(page) = cache.pages.iter_mut().find(|p| p.key == key) {
                page.used = tick;
                let batch = page.batch.clone();
                cache.hits += 1;
                return Ok(batch);
            }
            cache.misses += 1;
        }
        let _activity = crate::user_activity::UserActivity::begin(
            "Loading the selected galaxy's native details",
        );
        let batch = self.read_batch(key)?;
        let bytes = batch_buffer_bytes(&batch);
        let mut cache = self.cache.lock().unwrap();
        while !cache.pages.is_empty()
            && (cache.pages.len() >= PAGE_COUNT
                || cache.pages.iter().map(|p| p.bytes).sum::<usize>() + bytes > PAGE_BUDGET)
        {
            let victim = cache
                .pages
                .iter()
                .enumerate()
                .min_by_key(|(_, p)| p.used)
                .unwrap()
                .0;
            cache.pages.remove(victim);
        }
        let used = cache.tick;
        cache.pages.push(Page {
            key,
            batch: batch.clone(),
            bytes,
            used,
        });
        Ok(batch)
    }
    pub fn cached_row(&self, i: usize) -> Option<Row> {
        let mut cache = self.cache.lock().unwrap();
        cache.tick += 1;
        let tick = cache.tick;
        cache.rows.get_mut(&i).map(|(r, used)| {
            *used = tick;
            r.clone()
        })
    }
    pub fn row(&self, i: usize) -> Result<Row> {
        if let Some(row) = self.cached_row(i) {
            return Ok(row);
        }
        let hot = self.hot.get(i).context("Galaxy row outside lazy index")?;
        let key = self
            .batches
            .partition_point(|b| b.start <= i)
            .checked_sub(1)
            .context("No detail page")?;
        let batch = self.page(key)?;
        let offset = i - self.batches[key].start;
        let number = |name| -> Result<f64> {
            let a = column::<Float64Array>(&batch, name)?;
            Ok(if a.is_null(offset) {
                f64::NAN
            } else {
                a.value(offset)
            })
        };
        let string = |name| -> Result<NativeText> {
            Ok(text(column::<StringArray>(&batch, name)?, offset).into())
        };
        let row = Row {
            id: string("native_id")?,
            name: string("native_name")?,
            aliases: string("native_aliases")?,
            ra: hot.ra,
            dec: hot.dec,
            distance: hot.distance,
            error: hot.error,
            source_row: hot.source_row,
            lower: number("lower_mpc")?,
            upper: number("upper_mpc")?,
            redshift: number("redshift")?,
            redshift_error: number("redshift_error")?,
            magnitude: number("magnitude")?,
            flags: hot.flags,
            kind: hot.kind,
            method: hot.method,
            native_type: hot.native_type,
            native_method: hot.native_method,
        };
        let mut cache = self.cache.lock().unwrap();
        if cache.rows.len() >= ROW_BUDGET {
            let victim = *cache
                .rows
                .iter()
                .min_by_key(|(_, (_, used))| used)
                .unwrap()
                .0;
            cache.rows.remove(&victim);
        }
        let tick = cache.tick;
        cache.rows.insert(i, (row.clone(), tick));
        Ok(row)
    }
    fn labels(batch: &RecordBatch) -> Result<[&StringArray; 3]> {
        Ok([
            column(batch, "native_id")?,
            column(batch, "native_name")?,
            column(batch, "native_aliases")?,
        ])
    }
    fn labels_match(columns: [&StringArray; 3], i: usize, q: &LabelQuery) -> bool {
        q.matches(text(columns[0], i))
            || q.matches(text(columns[1], i))
            || text(columns[2], i).split('|').any(|a| q.matches(a))
    }
    pub fn find_label(&self, q: &str) -> Result<Option<usize>> {
        let query = LabelQuery::new(q);
        for (key, b) in self.batches.iter().enumerate() {
            let batch = self.read_batch(key)?;
            let columns = Self::labels(&batch)?;
            for i in 0..b.rows {
                if Self::labels_match(columns, i, &query) {
                    return Ok(Some(b.start + i));
                }
            }
        }
        Ok(None)
    }
    pub fn select(&self, filter: &Filter, cancel: &AtomicBool) -> Result<Selection> {
        let capacity = if filter.query.is_empty() {
            self.hot.len()
        } else {
            0
        };
        let mut out = Selection {
            indices: Vec::with_capacity(capacity),
            gpu_bytes: Vec::with_capacity(capacity * 16),
            matched: 0,
            held: 0,
            max_distance: 1.,
        };
        let include = |out: &mut Selection, i: usize, row: &HotRow| {
            out.matched += 1;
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
                out.held += 1;
                return;
            };
            out.indices.push(i as u32);
            if row.distance.is_finite() && row.distance > 0. {
                out.max_distance = out.max_distance.max(row.distance);
            }
            for value in [v[0] as f32, v[1] as f32, v[2] as f32, row.method as f32] {
                out.gpu_bytes.extend(value.to_ne_bytes());
            }
        };
        if filter.query.is_empty() {
            for (i, row) in self.hot.iter().enumerate() {
                if i % 65536 == 0 {
                    check_cancel(Some(cancel))?;
                }
                if row.numeric_matches(filter) {
                    include(&mut out, i, row);
                }
            }
        } else {
            let query = LabelQuery::new(&filter.query);
            for (key, b) in self.batches.iter().enumerate() {
                check_cancel(Some(cancel))?;
                let batch = self.read_batch(key)?;
                let columns = Self::labels(&batch)?;
                for j in 0..b.rows {
                    let i = b.start + j;
                    let row = &self.hot[i];
                    if row.numeric_matches(filter) && Self::labels_match(columns, j, &query) {
                        include(&mut out, i, row);
                    }
                }
            }
        }
        Ok(out)
    }
    pub fn audit(&self) -> serde_json::Value {
        let cache = self.cache.lock().unwrap();
        serde_json::json!({"lazy_details":true,"resident_records":self.hot.len(),"index_bytes":self.hot.capacity()*std::mem::size_of::<HotRow>(),"bytes_per_index_record":std::mem::size_of::<HotRow>(),"detail_pages":cache.pages.len(),"detail_page_limit":PAGE_COUNT,"detail_page_bytes_accounted":cache.pages.iter().map(|p|p.bytes).sum::<usize>(),"detail_page_budget_bytes":PAGE_BUDGET,"cached_detail_rows":cache.rows.len(),"detail_row_limit":ROW_BUDGET,"page_hits":cache.hits,"page_misses":cache.misses,"local_numeric_cache":self.numeric_cache,"open_verified_parts":self.readers.iter().filter(|r|r.try_lock().is_ok_and(|r|r.is_some())).count()})
    }
}
pub(super) fn load(source: &Source, cancel: Option<&AtomicBool>) -> Result<Data> {
    ensure!(
        source.records <= 30_000_000 && source.parts.len() <= 256,
        "Catalogue exceeds lazy reader bounds"
    );
    check_cancel(cancel)?;
    match numeric_cache::load(source, cancel) {
        Ok(Some(data)) => return Ok(data),
        Ok(None) => {}
        Err(error) => {
            check_cancel(cancel)?;
            eprintln!("Local numeric index unavailable; using verified catalogue parts: {error:#}");
            crate::launch_diagnostics::event("numeric_index_fallback", None);
        }
    }
    let mut hot = Vec::with_capacity(source.records);
    let mut readers = vec![];
    let mut batches = vec![];
    let (mut types, mut methods) = (vec![], vec![]);
    let (mut type_lookup, mut method_lookup) = (HashMap::new(), HashMap::new());
    let mut locators = Locators::new(source.records);
    let mut max_distance = 1_f64;
    for (part_index, part) in source.parts.iter().enumerate() {
        check_cancel(cancel)?;
        let mut reader = open_verified(part, source, cancel)?;
        let before = hot.len();
        for batch_index in 0..reader.num_batches() {
            check_cancel(cancel)?;
            let batch = reader.next().context("Missing indexed batch")??;
            batches.push(Batch {
                part: part_index,
                batch: batch_index,
                start: hot.len(),
                rows: batch.num_rows(),
            });
            let numeric = ["ra_deg", "dec_deg", "distance_mpc", "error_mpc"]
                .into_iter()
                .map(|n| column::<Float64Array>(&batch, n))
                .collect::<Result<Vec<_>>>()?;
            let rows = column::<UInt64Array>(&batch, "source_row")?;
            let flags = column::<UInt16Array>(&batch, "flags")?;
            let kinds = column::<UInt8Array>(&batch, "kind")?;
            let codes = column::<UInt8Array>(&batch, "method")?;
            let native_types = column::<StringArray>(&batch, "native_type")?;
            let native_methods = column::<StringArray>(&batch, "native_method")?;
            for i in 0..batch.num_rows() {
                let number = |j: usize| {
                    if numeric[j].is_null(i) {
                        f64::NAN
                    } else {
                        numeric[j].value(i)
                    }
                };
                let row = HotRow {
                    ra: number(0),
                    dec: number(1),
                    distance: number(2),
                    error: number(3),
                    source_row: rows.value(i),
                    flags: flags.value(i),
                    kind: kinds.value(i),
                    method: codes.value(i),
                    native_type: intern(text(native_types, i), &mut types, &mut type_lookup)?,
                    native_method: intern(
                        text(native_methods, i),
                        &mut methods,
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
                if row.flags & (SKY | DIST | UNRESOLVED) == SKY | DIST {
                    max_distance = max_distance.max(row.distance);
                }
                hot.push(row);
            }
        }
        ensure!(
            hot.len() - before == part.rows,
            "Galaxy part completeness mismatch"
        );
        readers.push(Mutex::new(Some(reader)));
        eprintln!(
            "Indexed {} part {}/{} ({} records)",
            source.source,
            part_index + 1,
            source.parts.len(),
            hot.len()
        );
    }
    ensure!(
        hot.len() == source.records,
        "Galaxy catalogue completeness mismatch"
    );
    ensure!(
        hot.iter().filter(|r| r.kind == 0).count() == source.galaxy_records,
        "Galaxy native-type inventory mismatch"
    );
    let data = Data {
        source: source.clone(),
        rows: vec![],
        types,
        methods,
        max_distance,
        lazy: Some(Store {
            source: source.clone(),
            numeric_cache: false,
            hot,
            readers,
            batches,
            cache: Mutex::new(Cache::default()),
        }),
    };
    if source.source == "glade" && source.records >= 5_000_000 {
        if let Err(error) = numeric_cache::save(&data, cancel) {
            eprintln!("Could not persist disposable numeric index: {error:#}");
        }
    }
    check_cancel(cancel)?;
    Ok(data)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn shared_ipc_allocations_are_counted_once() {
        let values = Arc::new(Float64Array::from(vec![1.; 128]));
        let batch = RecordBatch::try_from_iter([
            ("a", values.clone() as arrow_array::ArrayRef),
            ("b", values.clone() as arrow_array::ArrayRef),
        ])
        .unwrap();
        assert_eq!(batch_buffer_bytes(&batch), values.get_buffer_memory_size());
        assert!(batch_buffer_bytes(&batch) < batch.get_array_memory_size());
    }
    #[test]
    #[ignore = "Requires the locally downloaded GLADE Arrow cache"]
    fn lazy_details_match_eager_rows_filters_search_and_eviction() {
        let registry = index(&default_index()).unwrap();
        let mut source = registry
            .collections
            .into_iter()
            .find(|s| s.source == "glade")
            .unwrap();
        let original = source.parts[0].clone();
        let mut reader = FileReader::try_new(File::open(&original.path).unwrap(), None).unwrap();
        let batch = reader.next().unwrap().unwrap();
        let temp = tempfile::Builder::new()
            .prefix("lazy-test-")
            .tempdir_in(crate::repository().join("datasets/extragalactic-render"))
            .unwrap();
        let path = temp.path().join("bounded.arrow");
        let mut writer = arrow_ipc::writer::FileWriter::try_new_with_options(
            File::create(&path).unwrap(),
            batch.schema().as_ref(),
            arrow_ipc::writer::IpcWriteOptions::default()
                .try_with_compression(Some(arrow_ipc::CompressionType::ZSTD))
                .unwrap(),
        )
        .unwrap();
        for page in 0..20 {
            writer.write(&batch.slice(page * 32, 32)).unwrap();
        }
        writer.finish().unwrap();
        drop(writer);
        let bytes = std::fs::read(&path).unwrap();
        source.parts = vec![Part {
            path,
            sha256: format!("{:x}", Sha256::digest(&bytes)),
            bytes: bytes.len() as u64,
            rows: 640,
            ..original
        }];
        source.records = 640;
        source.target_records = 640;
        source.galaxy_records = (0..640)
            .filter(|&i| column::<UInt8Array>(&batch, "kind").unwrap().value(i) == 0)
            .count();
        let eager = super::super::load(&source).unwrap();
        let lazy = super::super::load_lazy(&source, None).unwrap();
        let numeric = temp.path().join("numeric-index");
        numeric_cache::save_at(&lazy, None, &numeric).unwrap();
        drop(lazy);
        let lazy = numeric_cache::load_at(&source, None, &numeric).unwrap();
        assert_eq!(lazy.memory_audit()["local_numeric_cache"], true);
        assert_eq!(lazy.memory_audit()["open_verified_parts"], 0);
        assert_eq!(lazy.len(), 640);
        assert!(lazy.rows.is_empty());
        assert_eq!(lazy.types, eager.types);
        assert_eq!(lazy.methods, eager.methods);
        assert_eq!(lazy.memory_audit()["cached_detail_rows"], 0);
        for i in 0..640 {
            let a = &eager.rows[i];
            let b = lazy.row(i).unwrap();
            assert_eq!(a.id, b.id);
            assert_eq!(a.name, b.name);
            assert_eq!(a.aliases, b.aliases);
            for (x, y) in [
                a.ra,
                a.dec,
                a.distance,
                a.error,
                a.lower,
                a.upper,
                a.redshift,
                a.redshift_error,
                a.magnitude,
            ]
            .into_iter()
            .zip([
                b.ra,
                b.dec,
                b.distance,
                b.error,
                b.lower,
                b.upper,
                b.redshift,
                b.redshift_error,
                b.magnitude,
            ]) {
                assert_eq!(x.to_bits(), y.to_bits());
            }
            assert_eq!(
                (
                    a.source_row,
                    a.flags,
                    a.kind,
                    a.method,
                    a.native_type,
                    a.native_method
                ),
                (
                    b.source_row,
                    b.flags,
                    b.kind,
                    b.method,
                    b.native_type,
                    b.native_method
                )
            );
        }
        assert_eq!(lazy.memory_audit()["cached_detail_rows"], ROW_BUDGET);
        assert!(lazy.memory_audit()["detail_pages"].as_u64().unwrap() <= PAGE_COUNT as u64);
        assert_eq!(lazy.row(0).unwrap().id, eager.rows[0].id);
        let cancel = AtomicBool::new(false);
        for sky in [false, true] {
            for kind in 0..4 {
                for quality in 0..4 {
                    let f = Filter {
                        sky,
                        kind,
                        quality,
                        ..Filter::default()
                    };
                    let a = super::super::select(&eager, &f);
                    let b = super::super::select_for_view(&lazy, &f, &cancel).unwrap();
                    assert_eq!(a.indices, b.indices);
                    assert_eq!(a.gpu_bytes, b.gpu_bytes);
                    assert_eq!(
                        (a.matched, a.held, a.max_distance),
                        (b.matched, b.held, b.max_distance)
                    );
                }
            }
        }
        for query in [
            "1",
            "NGC4736",
            "ngc 04736",
            "PGC 43495",
            "no-such-object",
            "α",
        ] {
            let f = Filter {
                query: query.into(),
                ..Filter::default()
            };
            let a = super::super::select(&eager, &f);
            let b = super::super::select_for_view(&lazy, &f, &cancel).unwrap();
            assert_eq!(a.indices, b.indices);
            assert_eq!(a.gpu_bytes, b.gpu_bytes);
            assert_eq!(
                eager.find_label(query).unwrap(),
                lazy.find_label(query).unwrap()
            );
        }
        // A corrupt disposable index is rejected before use. Native files and
        // their independently verified on-demand reader are not changed.
        let mut bytes = std::fs::read(numeric.join("numeric.bin")).unwrap();
        bytes[24] ^= 1;
        std::fs::write(numeric.join("numeric.bin"), bytes).unwrap();
        assert!(numeric_cache::load_at(&source, None, &numeric).is_err());
        let mut stale = source.clone();
        stale.parts[0].sha256 = "different-generation".into();
        assert!(numeric_cache::load_at(&stale, None, &numeric).is_err());
        // Metadata is unopened until requested and must still pass its source
        // checksum, even when the numeric index itself is valid.
        numeric_cache::save_at(&lazy, None, &numeric).unwrap();
        let cold = numeric_cache::load_at(&source, None, &numeric).unwrap();
        let original_bytes = std::fs::read(&source.parts[0].path).unwrap();
        let mut changed = original_bytes.clone();
        changed[100] ^= 1;
        std::fs::write(&source.parts[0].path, changed).unwrap();
        assert!(cold.row(0).is_err());
        std::fs::write(&source.parts[0].path, original_bytes).unwrap();
        cancel.store(true, Ordering::Relaxed);
        assert!(super::super::select_for_view(&lazy, &Filter::default(), &cancel).is_err());
        assert!(super::super::load_lazy(&source, Some(&cancel)).is_err());
    }
}
