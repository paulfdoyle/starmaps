//! Disposable, checksummed local numeric index. Native Arrow parts remain the
//! authority for all names/details and are verified before their first read.
use super::*;
use std::io::{BufReader, BufWriter, Write};

const FORMAT: &str = "starmaps.native-hot.v1";
const WIDTH: usize = 48;
#[derive(Serialize, Deserialize)]
struct Manifest {
    format: String,
    source: Source,
    sha256: String,
    types: Vec<String>,
    methods: Vec<String>,
    batches: Vec<Batch>,
}
fn root(source: &Source) -> Option<PathBuf> {
    let home = std::env::var_os("HOME")?;
    let key = format!(
        "{:x}",
        Sha256::digest(format!(
            "{FORMAT}:{}:{}",
            source.source,
            source.generation()
        ))
    );
    #[cfg(target_os = "macos")]
    let base = PathBuf::from(home).join("Library/Caches/Starmaps/catalogue-index-v1");
    #[cfg(not(target_os = "macos"))]
    let base = PathBuf::from(home).join(".cache/starmaps/catalogue-index-v1");
    Some(base.join(key))
}
fn compatible(a: &Source, b: &Source) -> bool {
    a.source == b.source
        && a.records == b.records
        && a.galaxy_records == b.galaxy_records
        && a.target_records == b.target_records
        && a.parts.len() == b.parts.len()
        && a.parts.iter().zip(&b.parts).all(|(a, b)| {
            a.sha256 == b.sha256
                && a.bytes == b.bytes
                && a.rows == b.rows
                && a.source_parquet_sha256 == b.source_parquet_sha256
        })
}
pub(super) fn load(source: &Source, cancel: Option<&AtomicBool>) -> Result<Option<Data>> {
    let Some(root) = root(source) else {
        return Ok(None);
    };
    if !root.join("index.json").exists() {
        return Ok(None);
    }
    load_at(source, cancel, &root).map(Some)
}
pub(super) fn load_at(source: &Source, cancel: Option<&AtomicBool>, root: &Path) -> Result<Data> {
    check_cancel(cancel)?;
    let mut file = File::open(root.join("index.json"))?;
    ensure!(
        file.metadata()?.len() < 1024 * 1024,
        "Numeric index manifest exceeds bound"
    );
    let mut manifest_bytes = vec![];
    file.read_to_end(&mut manifest_bytes)?;
    let mut receipt = File::open(root.join("index.sha256"))?;
    ensure!(
        receipt.metadata()?.len() <= 128,
        "Numeric index checksum receipt exceeds bound"
    );
    let mut expected = String::new();
    receipt.read_to_string(&mut expected)?;
    ensure!(
        expected.trim() == format!("{:x}", Sha256::digest(&manifest_bytes)),
        "Numeric index manifest checksum mismatch"
    );
    let m: Manifest = serde_json::from_slice(&manifest_bytes)?;
    ensure!(
        m.format == FORMAT && compatible(&m.source, source),
        "Stale numeric index generation"
    );
    ensure!(
        source.records <= 30_000_000 && source.parts.len() <= 256,
        "Numeric index exceeds bounds"
    );
    ensure!(
        m.types.len() < u16::MAX as usize
            && m.methods.len() < u16::MAX as usize
            && m.batches.len() <= 4096,
        "Numeric index metadata exceeds bounds"
    );
    let mut total = 0;
    let mut part_rows = vec![0; source.parts.len()];
    let mut part_batches = vec![0; source.parts.len()];
    let mut previous_part = 0;
    for b in &m.batches {
        ensure!(
            b.part >= previous_part && b.part <= previous_part + 1,
            "Out-of-order numeric parts"
        );
        previous_part = b.part;
        ensure!(
            b.part < source.parts.len()
                && b.start == total
                && b.rows > 0
                && b.rows <= source.records,
            "Invalid numeric detail-page mapping"
        );
        ensure!(
            b.batch == part_batches[b.part],
            "Non-sequential numeric detail batches"
        );
        if b.part > 0 {
            ensure!(
                part_rows[b.part - 1] == source.parts[b.part - 1].rows,
                "Out-of-order numeric parts"
            );
        }
        part_batches[b.part] += 1;
        part_rows[b.part] += b.rows;
        total += b.rows;
        ensure!(total <= source.records, "Numeric index row bound exceeded");
    }
    ensure!(
        total == source.records
            && part_rows
                .iter()
                .zip(&source.parts)
                .all(|(n, p)| *n == p.rows),
        "Incomplete numeric detail-page mapping"
    );
    let path = root.join("numeric.bin");
    crate::launch_diagnostics::event("numeric_index_open", Some(&path));
    let file = File::open(&path)?;
    ensure!(
        file.metadata()?.len() == source.records as u64 * WIDTH as u64,
        "Numeric index size mismatch"
    );
    let mut reader = BufReader::with_capacity(WIDTH * 65536, file);
    let mut digest = Sha256::new();
    let mut bytes = vec![0; WIDTH * 65536];
    let mut hot = Vec::with_capacity(source.records);
    let mut locators = Locators::new(source.records);
    let mut max_distance = 1_f64;
    let mut galaxies = 0;
    while hot.len() < source.records {
        check_cancel(cancel)?;
        let count = (source.records - hot.len()).min(65536);
        let block = &mut bytes[..count * WIDTH];
        reader.read_exact(block)?;
        digest.update(&*block);
        for b in block.chunks_exact(WIDTH) {
            let f = |o| f64::from_le_bytes(b[o..o + 8].try_into().unwrap());
            let u = |o| u16::from_le_bytes(b[o..o + 2].try_into().unwrap());
            let r = HotRow {
                ra: f(0),
                dec: f(8),
                distance: f(16),
                error: f(24),
                source_row: u64::from_le_bytes(b[32..40].try_into().unwrap()),
                flags: u(40),
                native_type: u(42),
                native_method: u(44),
                kind: b[46],
                method: b[47],
            };
            ensure!(
                r.kind <= 4
                    && r.method <= 4
                    && (r.native_type as usize) < m.types.len()
                    && (r.native_method as usize) < m.methods.len(),
                "Invalid numeric display code"
            );
            ensure!(
                locators.insert(r.source_row),
                "Repeated numeric native locator"
            );
            ensure!(
                r.flags & SKY == 0 || r.direction().is_some(),
                "Invalid numeric sky direction"
            );
            ensure!(
                r.flags & DIST == 0 || (r.distance.is_finite() && r.distance > 0.),
                "Invalid numeric distance"
            );
            if r.flags & (SKY | DIST | UNRESOLVED) == SKY | DIST {
                max_distance = max_distance.max(r.distance);
            }
            galaxies += usize::from(r.kind == 0);
            hot.push(r);
        }
    }
    ensure!(
        format!("{:x}", digest.finalize()) == m.sha256,
        "Numeric index checksum mismatch"
    );
    ensure!(
        galaxies == source.galaxy_records,
        "Numeric native-type inventory mismatch"
    );
    crate::launch_diagnostics::event("numeric_index_verified", Some(&path));
    Ok(Data {
        source: source.clone(),
        rows: vec![],
        types: m.types,
        methods: m.methods,
        max_distance,
        lazy: Some(Store {
            hot,
            source: source.clone(),
            numeric_cache: true,
            readers: source.parts.iter().map(|_| Mutex::new(None)).collect(),
            batches: m.batches,
            cache: Mutex::new(Cache::default()),
        }),
    })
}
pub(super) fn save(data: &Data, cancel: Option<&AtomicBool>) -> Result<()> {
    let root = root(&data.source).context("No local cache home")?;
    save_at(data, cancel, &root)
}
pub(super) fn save_at(data: &Data, cancel: Option<&AtomicBool>, root: &Path) -> Result<()> {
    let store = data.lazy.as_ref().context("No numeric index to cache")?;
    let mut existing = root;
    while !existing.exists() {
        existing = existing.parent().context("No cache parent")?;
    }
    ensure!(
        fs2::available_space(existing)? > 20 * 1024u64.pow(3) + data.len() as u64 * WIDTH as u64,
        "20 GiB cache writer reserve reached"
    );
    fs::create_dir_all(root)?;
    // Per-process temporary files; publish the manifest last. Concurrent writers
    // produce identical bytes and never expose a partial numeric file.
    let stamp = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)?
        .as_nanos();
    let temporary = root.join(format!("numeric-{}-{stamp}.part", std::process::id()));
    let receipt = root.join(format!("index-{}-{stamp}.part", std::process::id()));
    let checksum_receipt = root.join(format!("checksum-{}-{stamp}.part", std::process::id()));
    let outcome = (|| -> Result<()> {
        let mut writer = BufWriter::with_capacity(WIDTH * 65536, File::create(&temporary)?);
        let mut digest = Sha256::new();
        for (i, r) in store.hot.iter().enumerate() {
            if i % 65536 == 0 {
                check_cancel(cancel)?;
            }
            let mut b = [0u8; WIDTH];
            for (j, v) in [r.ra, r.dec, r.distance, r.error].iter().enumerate() {
                b[j * 8..j * 8 + 8].copy_from_slice(&v.to_le_bytes());
            }
            b[32..40].copy_from_slice(&r.source_row.to_le_bytes());
            b[40..42].copy_from_slice(&r.flags.to_le_bytes());
            b[42..44].copy_from_slice(&r.native_type.to_le_bytes());
            b[44..46].copy_from_slice(&r.native_method.to_le_bytes());
            b[46] = r.kind;
            b[47] = r.method;
            writer.write_all(&b)?;
            digest.update(b);
        }
        writer.flush()?;
        writer.get_ref().sync_all()?;
        drop(writer);
        let sha256 = format!("{:x}", digest.finalize());
        let mut check = BufReader::new(File::open(&temporary)?);
        let mut hash = Sha256::new();
        let mut buffer = vec![0; 4 * 1024 * 1024];
        loop {
            check_cancel(cancel)?;
            let n = check.read(&mut buffer)?;
            if n == 0 {
                break;
            }
            hash.update(&buffer[..n]);
        }
        ensure!(
            format!("{:x}", hash.finalize()) == sha256,
            "Numeric cache readback mismatch"
        );
        let m = Manifest {
            format: FORMAT.into(),
            source: data.source.clone(),
            sha256,
            types: data.types.clone(),
            methods: data.methods.clone(),
            batches: store.batches.clone(),
        };
        let mut json = File::create(&receipt)?;
        let manifest_bytes = serde_json::to_vec_pretty(&m)?;
        json.write_all(&manifest_bytes)?;
        json.sync_all()?;
        drop(json);
        let mut checksum = File::create(&checksum_receipt)?;
        checksum.write_all(format!("{:x}\n", Sha256::digest(&manifest_bytes)).as_bytes())?;
        checksum.sync_all()?;
        drop(checksum);
        fs::rename(&temporary, root.join("numeric.bin"))?;
        fs::rename(&receipt, root.join("index.json"))?;
        fs::rename(&checksum_receipt, root.join("index.sha256"))?;
        crate::launch_diagnostics::event("numeric_index_saved", Some(root));
        Ok(())
    })();
    let _ = fs::remove_file(temporary);
    let _ = fs::remove_file(receipt);
    let _ = fs::remove_file(checksum_receipt);
    outcome
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn numeric_cache_roundtrip_preserves_bits_and_defers_original_open() {
        let temp = tempfile::Builder::new()
            .prefix("numeric-cache-test-")
            .tempdir_in(crate::repository().join("datasets"))
            .unwrap();
        let source = Source {
            source: "fixture".into(),
            label: "Fixture".into(),
            records: 2,
            galaxy_records: 1,
            target_records: 2,
            parts: vec![Part {
                path: temp.path().join("original-not-mounted.arrow"),
                sha256: "a".repeat(64),
                bytes: 100,
                rows: 2,
                source_parquet: temp.path().join("original.parquet"),
                source_parquet_sha256: "b".repeat(64),
            }],
        };
        let hot = vec![
            HotRow {
                ra: 1.,
                dec: -45.,
                distance: 100.,
                error: 0.25,
                source_row: 5,
                flags: SKY | DIST,
                native_type: 0,
                native_method: 0,
                kind: 0,
                method: 1,
            },
            HotRow {
                ra: f64::from_bits(0x7ff8_0000_0000_0123),
                dec: f64::NAN,
                distance: f64::NAN,
                error: -0.,
                source_row: 9,
                flags: 0,
                native_type: 1,
                native_method: 0,
                kind: 4,
                method: 0,
            },
        ];
        let data = Data {
            source: source.clone(),
            rows: vec![],
            types: vec!["G".into(), "Unknown α".into()],
            methods: vec!["native".into()],
            max_distance: 100.,
            lazy: Some(Store {
                hot,
                source: source.clone(),
                numeric_cache: false,
                readers: vec![Mutex::new(None)],
                batches: vec![Batch {
                    part: 0,
                    batch: 0,
                    start: 0,
                    rows: 2,
                }],
                cache: Mutex::new(Cache::default()),
            }),
        };
        save_at(&data, None, temp.path()).unwrap();
        let restored = load_at(&source, None, temp.path()).unwrap();
        assert_eq!(restored.types, data.types);
        assert_eq!(restored.methods, data.methods);
        assert_eq!(restored.max_distance, data.max_distance);
        assert_eq!(restored.memory_audit()["open_verified_parts"], 0);
        for i in 0..2 {
            let a = data.hot(i).unwrap();
            let b = restored.hot(i).unwrap();
            for (a, b) in [a.ra, a.dec, a.distance, a.error]
                .into_iter()
                .zip([b.ra, b.dec, b.distance, b.error])
            {
                assert_eq!(a.to_bits(), b.to_bits());
            }
            assert_eq!(a.source_row, b.source_row);
        }
        assert!(restored.row(0).is_err()); // Original file isn't present; numeric map is still complete.
        let mut bytes = fs::read(temp.path().join("numeric.bin")).unwrap();
        bytes[24] ^= 1;
        fs::write(temp.path().join("numeric.bin"), bytes).unwrap();
        assert!(
            load_at(&source, None, temp.path())
                .err()
                .unwrap()
                .to_string()
                .contains("checksum")
        );
        let mut stale = source.clone();
        stale.parts[0].sha256 = "c".repeat(64);
        assert!(load_at(&stale, None, temp.path()).is_err());
        save_at(&data, None, temp.path()).unwrap();
        let manifest = fs::read_to_string(temp.path().join("index.json"))
            .unwrap()
            .replace("Unknown α", "Unknown β");
        fs::write(temp.path().join("index.json"), manifest).unwrap();
        assert!(
            load_at(&source, None, temp.path())
                .err()
                .unwrap()
                .to_string()
                .contains("manifest checksum")
        );
        assert!(load_at(&source, Some(&AtomicBool::new(true)), temp.path()).is_err());
    }
}
