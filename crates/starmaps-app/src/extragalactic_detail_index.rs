//! On-demand local native-detail/alias index. Keys bind exact published bytes;
//! a hit needs no external file open. Misses retain verified projected batches.
//! The UI runs this reader on a separate, bounded, coalescing I/O lane.
use super::{Manifest, Record, SOURCE_LABELS, page_cache::Cache};
use anyhow::{Context, Result, ensure};
use arrow_array::{Array, Float64Array, RecordBatch, StringArray};
use rusqlite::{Connection, OptionalExtension, params};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::{
    cell::RefCell,
    fs::{self, File},
    io::Read,
    path::PathBuf,
    sync::Arc,
    time::Duration,
};

const FIELDS: [&str; 11] = [
    "native_id",
    "native_name",
    "native_aliases",
    "native_type",
    "native_method",
    "ra_deg",
    "dec_deg",
    "distance_mpc",
    "error_mpc",
    "lower_mpc",
    "upper_mpc",
];
const DISK_BUDGET: u64 = 512 * 1024 * 1024;
const RESERVE: u64 = 20 * 1024u64.pow(3);

fn default_root() -> Option<PathBuf> {
    std::env::var_os("STARMAPS_DETAIL_CACHE")
        .map(PathBuf::from)
        .or_else(|| {
            std::env::var_os("HOME").map(|h| {
                PathBuf::from(h).join(if cfg!(target_os = "macos") {
                    "Library/Caches/Starmaps/galaxy-details-v1"
                } else {
                    ".cache/starmaps/galaxy-details-v1"
                })
            })
        })
}
fn normal(text: &str) -> String {
    text.chars()
        .filter(|c| !c.is_whitespace())
        .flat_map(char::to_uppercase)
        .collect()
}

pub struct Reader {
    manifest: Arc<Manifest>,
    root: Option<PathBuf>,
    db: Option<Connection>,
    db_tried: bool,
    readers: Cache<usize, RefCell<arrow_ipc::reader::FileReader<File>>>,
    pages: Cache<(usize, usize), Arc<RecordBatch>>,
    hits: u64,
    native_reads: u64,
    writes: u64,
    cache_errors: u64,
}
impl Reader {
    pub fn new(manifest: Arc<Manifest>, root: Option<PathBuf>) -> Self {
        Self {
            manifest,
            root: root.or_else(default_root),
            db: None,
            db_tried: false,
            readers: Cache::new(4 * 1024 * 1024, 4),
            pages: Cache::new(32 * 1024 * 1024, 4),
            hits: 0,
            native_reads: 0,
            writes: 0,
            cache_errors: 0,
        }
    }
    fn open_index(&mut self) {
        if self.db_tried {
            return;
        }
        self.db_tried = true;
        let opened = (|| -> Result<Connection> {
            let root = self.root.as_ref().context("No local cache home")?;
            let mut parent = root.as_path();
            while !parent.exists() {
                parent = parent.parent().context("No cache parent")?;
            }
            ensure!(
                fs2::available_space(parent)? > RESERVE,
                "Detail cache reserve reached"
            );
            fs::create_dir_all(root)?;
            let db = Connection::open(root.join("details.sqlite"))?;
            db.busy_timeout(Duration::from_millis(100))?;
            db.execute_batch("PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL; PRAGMA foreign_keys=ON;
                PRAGMA cache_size=-4096; PRAGMA journal_size_limit=8388608; PRAGMA wal_autocheckpoint=256;
                CREATE TABLE IF NOT EXISTS details(
                  part_hash TEXT NOT NULL,batch INTEGER NOT NULL,row INTEGER NOT NULL,
                  payload TEXT NOT NULL,payload_hash TEXT NOT NULL,touched INTEGER NOT NULL DEFAULT(unixepoch()),
                  PRIMARY KEY(part_hash,batch,row)) WITHOUT ROWID;
                CREATE INDEX IF NOT EXISTS detail_age ON details(touched);
                CREATE TABLE IF NOT EXISTS aliases(
                  alias TEXT NOT NULL,part_hash TEXT NOT NULL,batch INTEGER NOT NULL,row INTEGER NOT NULL,
                  PRIMARY KEY(alias,part_hash,batch,row),
                  FOREIGN KEY(part_hash,batch,row) REFERENCES details ON DELETE CASCADE) WITHOUT ROWID;")?;
            Ok(db)
        })();
        match opened {
            Ok(db) => self.db = Some(db),
            Err(_) => self.cache_errors += 1,
        }
    }
    pub fn detail(&mut self, record: &Record) -> Result<Value> {
        let part_id = (record.locator >> 48) as usize;
        let part = self
            .manifest
            .parts
            .get(part_id)
            .context("Missing source locator")?
            .clone();
        ensure!(part.source == record.source, "Wrong source locator");
        let batch_id = ((record.locator >> 32) & 65535) as usize;
        let row = (record.locator & 0xffffffff) as usize;
        self.open_index();
        let cached=self.db.as_ref().map(|db|db.query_row(
            "SELECT payload,payload_hash FROM details WHERE part_hash=?1 AND batch=?2 AND row=?3",
            params![part.sha256,batch_id,row],|r|Ok((r.get::<_,String>(0)?,r.get::<_,String>(1)?))).optional());
        if let Some(Ok(Some((payload, hash)))) = cached {
            if payload.len() <= 1024 * 1024
                && format!("{:x}", Sha256::digest(payload.as_bytes())) == hash
            {
                if let Ok(mut value) = serde_json::from_str::<Value>(&payload) {
                    // Provenance is rebound to the current immutable publication.
                    value["source_path"] = json!(part.path);
                    self.hits += 1;
                    return Ok(value);
                }
            }
            self.cache_errors += 1;
        }
        let key = (part_id, batch_id);
        if self.pages.get(&key).is_none() {
            if self.readers.get(&part_id).is_none() {
                let mut file = File::open(&part.path)?;
                let mut digest = Sha256::new();
                let mut buffer = vec![0; 256 * 1024];
                loop {
                    let n = file.read(&mut buffer)?;
                    if n == 0 {
                        break;
                    }
                    digest.update(&buffer[..n]);
                }
                ensure!(
                    format!("{:x}", digest.finalize()) == part.sha256,
                    "Native detail publication changed"
                );
                let full = arrow_ipc::reader::FileReader::try_new(file.try_clone()?, None)?;
                let projection = FIELDS
                    .iter()
                    .filter_map(|n| full.schema().index_of(n).ok())
                    .collect();
                drop(full);
                let reader = arrow_ipc::reader::FileReader::try_new(file, Some(projection))?;
                self.readers
                    .insert(part_id, RefCell::new(reader), 64 * 1024);
            }
            let mut reader = self.readers.peek(&part_id).unwrap().borrow_mut();
            reader.set_index(batch_id)?;
            let batch = Arc::new(reader.next().context("Missing native detail batch")??);
            let bytes = batch.get_array_memory_size();
            drop(reader);
            self.pages.insert(key, batch, bytes);
            self.native_reads += 1;
        }
        let batch = self.pages.peek(&key).unwrap();
        ensure!(row < batch.num_rows(), "Invalid native row locator");
        let mut result = serde_json::Map::new();
        for name in &FIELDS[..5] {
            if let Some(a) = batch
                .column_by_name(name)
                .and_then(|a| a.as_any().downcast_ref::<StringArray>())
            {
                if !a.is_null(row) {
                    result.insert((*name).into(), a.value(row).into());
                }
            }
        }
        for name in &FIELDS[5..] {
            if let Some(a) = batch
                .column_by_name(name)
                .and_then(|a| a.as_any().downcast_ref::<Float64Array>())
            {
                if !a.is_null(row) && a.value(row).is_finite() {
                    result.insert((*name).into(), a.value(row).into());
                }
            }
        }
        result.insert("source_sha256".into(), part.sha256.clone().into());
        result.insert("source_path".into(), part.path.display().to_string().into());
        result.insert(
            "source".into(),
            SOURCE_LABELS[record.source.trailing_zeros() as usize].into(),
        );
        let value = Value::Object(result);
        if self.store_row(&part.sha256, batch_id, row, &value).is_err() {
            self.cache_errors += 1;
        }
        Ok(value)
    }
    fn store_row(&mut self, hash: &str, batch: usize, row: usize, value: &Value) -> Result<()> {
        let Some(db) = self.db.as_mut() else {
            return Ok(());
        };
        let root = self.root.as_ref().unwrap();
        ensure!(
            fs2::available_space(root)? > RESERVE,
            "Detail cache reserve reached"
        );
        if fs::metadata(root.join("details.sqlite")).map_or(false, |m| m.len() > DISK_BUDGET) {
            // Evict old records and their aliases in bounded batches; SQLite
            // reuses the freed pages. No foreground VACUUM or complete reset.
            db.execute(
                "DELETE FROM details WHERE (part_hash,batch,row) IN
                (SELECT part_hash,batch,row FROM details ORDER BY touched LIMIT 2048)",
                [],
            )?;
        }
        let payload = serde_json::to_string(value)?;
        ensure!(payload.len() <= 1024 * 1024, "Detail exceeds cache bound");
        let payload_hash = format!("{:x}", Sha256::digest(payload.as_bytes()));
        let tx = db.transaction()?;
        tx.execute("INSERT OR REPLACE INTO details(part_hash,batch,row,payload,payload_hash) VALUES(?1,?2,?3,?4,?5)",params![hash,batch,row,payload,payload_hash])?;
        let aliases = value["native_aliases"]
            .as_str()
            .unwrap_or("")
            .split('|')
            .chain(value["native_id"].as_str())
            .chain(value["native_name"].as_str());
        for alias in aliases
            .take(256)
            .map(normal)
            .filter(|s| !s.is_empty() && s.len() <= 512)
        {
            tx.execute(
                "INSERT OR IGNORE INTO aliases VALUES(?1,?2,?3,?4)",
                params![alias, hash, batch, row],
            )?;
        }
        tx.commit()?;
        self.writes += 1;
        Ok(())
    }
    /// Only cached rows are searched: this is not an implicit full-catalogue
    /// scan or a completeness claim. A miss remains unknown to this index.
    pub fn find_cached_alias(&mut self, alias: &str) -> Result<Vec<Value>> {
        self.open_index();
        let Some(db) = &self.db else {
            return Ok(vec![]);
        };
        let mut statement=db.prepare("SELECT d.payload,d.payload_hash,d.part_hash FROM aliases a JOIN details d USING(part_hash,batch,row) WHERE a.alias=?1 LIMIT 100")?;
        let rows = statement.query_map([normal(alias)], |r| {
            Ok((
                r.get::<_, String>(0)?,
                r.get::<_, String>(1)?,
                r.get::<_, String>(2)?,
            ))
        })?;
        let mut values = vec![];
        for r in rows {
            let (payload, hash, part) = r?;
            if self.manifest.parts.iter().any(|p| p.sha256 == part)
                && format!("{:x}", Sha256::digest(payload.as_bytes())) == hash
            {
                values.push(serde_json::from_str(&payload)?);
            }
        }
        Ok(values)
    }
    pub fn audit(&self) -> Value {
        json!({"local_hits":self.hits,"native_batch_reads":self.native_reads,
        "indexed_rows_written":self.writes,"cache_errors":self.cache_errors,"on_demand":true,
        "complete_catalogue_alias_index":false,"resident_bytes":self.pages.bytes()+self.readers.bytes(),
        "pages":self.pages.audit(),"readers":self.readers.audit()})
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn fixture(root: &std::path::Path) -> (Arc<Manifest>, Record, PathBuf) {
        use arrow_array::{Float64Array, RecordBatch, StringArray};
        let batch = RecordBatch::try_from_iter(vec![
            (
                "native_id",
                Arc::new(StringArray::from(vec!["9007199254740993"])) as Arc<dyn Array>,
            ),
            (
                "native_name",
                Arc::new(StringArray::from(vec!["Andromeda test"])) as Arc<dyn Array>,
            ),
            (
                "native_aliases",
                Arc::new(StringArray::from(vec!["M 31|NGC 224"])) as Arc<dyn Array>,
            ),
            (
                "distance_mpc",
                Arc::new(Float64Array::from(vec![0.772_200_000_000_001])) as Arc<dyn Array>,
            ),
        ])
        .unwrap();
        let path = root.join("native.arrow");
        let mut writer =
            arrow_ipc::writer::FileWriter::try_new(File::create(&path).unwrap(), &batch.schema())
                .unwrap();
        writer.write(&batch).unwrap();
        writer.finish().unwrap();
        drop(writer);
        let hash = format!("{:x}", Sha256::digest(fs::read(&path).unwrap()));
        let manifest =
            serde_json::from_value(json!({"format":"fixture","generation":"detail-fixture",
            "nodes":0,"variants":1,"totals":[0,1,0,1,0,1,0,1],"nearest_counts":vec![0;8],
            "shapes":0,"max_distances":vec![1.;8],"parts":[{"path":path,"sha256":hash,"source":1}],
            "coordinate_policy":"native","identity_policy":"fixture","nearest_policy":"fixture"}))
            .unwrap();
        let record = Record {
            xyz: [0.; 3],
            radius: 0.,
            id: 1,
            locator: 0,
            masks: 254,
            source: 1,
            method: 1,
            nearest: true,
            members: 1,
        };
        (Arc::new(manifest), record, path)
    }
    #[test]
    fn detail_index_reopens_offline_preserves_ids_and_repairs_corrupt_rows() {
        let temp = tempfile::tempdir_in(crate::repository().join("datasets")).unwrap();
        let (m, r, path) = fixture(temp.path());
        let cache = temp.path().join("index");
        let mut cold = Reader::new(m.clone(), Some(cache.clone()));
        let expected = cold.detail(&r).unwrap();
        assert_eq!(expected["native_id"], "9007199254740993");
        assert_eq!(
            cold.find_cached_alias("m31").unwrap(),
            vec![expected.clone()]
        );
        assert_eq!(cold.audit()["native_batch_reads"], 1);
        drop(cold);
        let offline = path.with_extension("offline");
        fs::rename(&path, &offline).unwrap();
        let mut warm = Reader::new(m.clone(), Some(cache.clone()));
        assert_eq!(warm.detail(&r).unwrap(), expected);
        assert_eq!(warm.audit()["native_batch_reads"], 0);
        assert_eq!(warm.audit()["local_hits"], 1);
        warm.db
            .as_ref()
            .unwrap()
            .execute("UPDATE details SET payload='{}'", [])
            .unwrap();
        assert!(warm.detail(&r).is_err());
        fs::rename(offline, &path).unwrap();
        assert_eq!(warm.detail(&r).unwrap(), expected);
        assert!(warm.audit()["cache_errors"].as_u64().unwrap() > 0);
        let mut other = (*m).clone();
        other.parts[0].sha256 = "0".repeat(64);
        let mut stale = Reader::new(Arc::new(other), Some(cache));
        assert!(stale.find_cached_alias("M31").unwrap().is_empty());
    }
    #[test]
    fn unavailable_local_index_falls_back_to_verified_native_batch() {
        let temp = tempfile::tempdir_in(crate::repository().join("datasets")).unwrap();
        let (m, r, path) = fixture(temp.path());
        let mut reader = Reader::new(m.clone(), Some(path.clone()));
        assert_eq!(reader.detail(&r).unwrap()["native_id"], "9007199254740993");
        drop(reader);
        std::fs::OpenOptions::new()
            .append(true)
            .open(&path)
            .unwrap()
            .write_all(b"changed")
            .unwrap();
        let mut changed = Reader::new(m, Some(temp.path().join("empty-index")));
        assert!(changed.detail(&r).is_err());
    }
    use std::io::Write;
}
