//! Disposable compressed sky publications, keyed by the publisher's SHA-256.
//! Cache hits do not reopen the removable volume. Originals and publication
//! manifests remain authoritative and are never changed by this reader.
use anyhow::{Context, Result, ensure};
use sha2::{Digest, Sha256};
use std::{
    fs::{self, File, OpenOptions},
    io::{Read, Write},
    path::{Path, PathBuf},
    sync::atomic::{AtomicU64, Ordering},
};
const MAX_BYTES: u64 = 256 * 1024 * 1024;
const DISK_BUDGET: u64 = 512 * 1024 * 1024;
const WRITER_RESERVE: u64 = 20 * 1024u64.pow(3);
static NEXT_TEMP: AtomicU64 = AtomicU64::new(0);

pub struct Publication {
    pub bytes: Vec<u8>,
    pub cache_hit: bool,
    pub cache_path: Option<PathBuf>,
}
fn root() -> Option<PathBuf> {
    let home = PathBuf::from(std::env::var_os("HOME")?);
    #[cfg(target_os = "macos")]
    let root = home.join("Library/Caches/Starmaps/sky-publications-v1");
    #[cfg(not(target_os = "macos"))]
    let root = home.join(".cache/starmaps/sky-publications-v1");
    Some(root)
}
fn valid_hash(hash: &str) -> bool {
    hash.len() == 64
        && hash
            .bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}
fn read_verified(path: &Path, hash: &str) -> Result<Vec<u8>> {
    let mut file = File::open(path).with_context(|| format!("Opening {}", path.display()))?;
    ensure!(
        file.metadata()?.len() <= MAX_BYTES,
        "Compressed sky publication exceeds 256 MiB"
    );
    let mut bytes = vec![];
    (&mut file).take(MAX_BYTES + 1).read_to_end(&mut bytes)?;
    ensure!(
        bytes.len() as u64 <= MAX_BYTES,
        "Compressed sky publication grew beyond limit"
    );
    ensure!(
        format!("{:x}", Sha256::digest(&bytes)) == hash,
        "Sky publication checksum mismatch: {}",
        path.display()
    );
    Ok(bytes)
}
fn prune(root: &Path, keep: &Path, budget: u64) -> Result<()> {
    let mut entries = vec![];
    let mut total = 0;
    for entry in fs::read_dir(root)?.flatten() {
        let name = entry.file_name();
        let Some(hash) = name
            .to_str()
            .and_then(|n| n.strip_suffix(".json.gz"))
            .filter(|h| valid_hash(h))
        else {
            continue;
        };
        let _ = hash;
        if !entry.file_type()?.is_file() {
            continue;
        }
        let meta = entry.metadata()?;
        total += meta.len();
        entries.push((meta.modified()?, meta.len(), entry.path()));
    }
    entries.sort_by_key(|e| e.0);
    for (_, size, path) in entries {
        if total <= budget {
            break;
        }
        if path != keep && fs::remove_file(path).is_ok() {
            total = total.saturating_sub(size);
        }
    }
    Ok(())
}
fn save(root: &Path, path: &Path, bytes: &[u8], hash: &str) -> Result<()> {
    let mut existing = root;
    while !existing.exists() {
        existing = existing.parent().context("No cache parent")?;
    }
    ensure!(
        fs2::available_space(existing)? > WRITER_RESERVE + bytes.len() as u64,
        "Sky publication cache writer reserve reached"
    );
    fs::create_dir_all(root)?;
    let temp = root.join(format!(
        ".{hash}.{}-{}.part",
        std::process::id(),
        NEXT_TEMP.fetch_add(1, Ordering::Relaxed)
    ));
    let result = (|| -> Result<()> {
        let mut file = OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&temp)?;
        file.write_all(bytes)?;
        drop(file);
        // A crash cannot publish a partial normal entry. Read-back SHA checks
        // protect against write corruption; all subsequent loads recheck it.
        read_verified(&temp, hash)?;
        fs::rename(&temp, path)?;
        let _ = prune(root, path, DISK_BUDGET);
        Ok(())
    })();
    let _ = fs::remove_file(temp);
    result
}
pub fn load_verified(source: &Path, expected_sha256: &str) -> Result<Publication> {
    load_at(source, expected_sha256, root().as_deref())
}
fn load_at(source: &Path, hash: &str, root: Option<&Path>) -> Result<Publication> {
    ensure!(valid_hash(hash), "Invalid sky publication SHA-256");
    let cache_path = root.map(|p| p.join(format!("{hash}.json.gz")));
    if let Some(path) = &cache_path {
        crate::launch_diagnostics::event("sga_publication_cache_read_start", Some(path));
        if let Ok(bytes) = read_verified(path, hash) {
            crate::launch_diagnostics::event("sga_publication_cache_hit", Some(path));
            // Approximate LRU; inability to touch a read-only cache is harmless.
            if let Ok(file) = File::open(path) {
                let _ =
                    file.set_times(fs::FileTimes::new().set_modified(std::time::SystemTime::now()));
            }
            return Ok(Publication {
                bytes,
                cache_hit: true,
                cache_path,
            });
        }
    }
    crate::launch_diagnostics::event("sga_publication_source_read_start", Some(source));
    let bytes = read_verified(source, hash)?;
    crate::launch_diagnostics::event("sga_publication_source_verified", Some(source));
    let cached = root.zip(cache_path.as_ref()).and_then(|(root, path)| {
        match save(root, path, &bytes, hash) {
            Ok(()) => {
                crate::launch_diagnostics::event("sga_publication_cache_saved", Some(path));
                Some(path.clone())
            }
            Err(_) => {
                crate::launch_diagnostics::event(
                    "sga_publication_cache_write_unavailable",
                    Some(path),
                );
                None
            }
        }
    });
    Ok(Publication {
        bytes,
        cache_hit: false,
        cache_path: cached,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    fn fixture() -> (tempfile::TempDir, PathBuf, PathBuf, String) {
        let root = tempfile::Builder::new()
            .prefix("sky-publication-cache-")
            .tempdir_in(crate::repository().join("datasets"))
            .unwrap();
        let source = root.path().join("source.json.gz");
        let cache = root.path().join("cache");
        let bytes = b"sealed compressed publication fixture";
        fs::write(&source, bytes).unwrap();
        let hash = format!("{:x}", Sha256::digest(bytes));
        (root, source, cache, hash)
    }
    #[test]
    fn verified_hit_avoids_the_original_open_and_preserves_every_byte() {
        let (_root, source, cache, hash) = fixture();
        let first = load_at(&source, &hash, Some(&cache)).unwrap();
        assert!(!first.cache_hit && first.cache_path.is_some());
        let original = fs::read(&source).unwrap();
        fs::rename(&source, source.with_extension("offline")).unwrap();
        let second = load_at(&source, &hash, Some(&cache)).unwrap();
        assert!(second.cache_hit);
        assert_eq!(first.bytes, second.bytes);
        assert_eq!(second.bytes, original);
    }
    #[test]
    fn corruption_generation_changes_and_bad_sources_cannot_return_unverified_bytes() {
        let (_root, source, cache, hash) = fixture();
        let first = load_at(&source, &hash, Some(&cache)).unwrap();
        fs::write(first.cache_path.unwrap(), b"damaged").unwrap();
        let repaired = load_at(&source, &hash, Some(&cache)).unwrap();
        assert!(!repaired.cache_hit);
        assert!(load_at(&source, &hash, Some(&cache)).unwrap().cache_hit);
        let updated = b"a different published generation";
        fs::write(&source, updated).unwrap();
        let new_hash = format!("{:x}", Sha256::digest(updated));
        let new = load_at(&source, &new_hash, Some(&cache)).unwrap();
        assert!(!new.cache_hit);
        assert_eq!(new.bytes, updated);
        let wrong = "0".repeat(64);
        assert!(load_at(&source, &wrong, Some(&cache)).is_err());
        assert!(load_at(&source, "../../bad", Some(&cache)).is_err());
        let big = source.with_extension("large");
        File::create(&big).unwrap().set_len(MAX_BYTES + 1).unwrap();
        assert!(load_at(&big, &wrong, None).is_err());
    }
    #[test]
    fn cache_write_failure_keeps_the_verified_source_usable() {
        let (_root, source, cache, hash) = fixture();
        fs::write(&cache, b"not a cache directory").unwrap();
        let loaded = load_at(&source, &hash, Some(&cache)).unwrap();
        assert!(!loaded.cache_hit && loaded.cache_path.is_none());
        assert_eq!(loaded.bytes, fs::read(source).unwrap());
    }
    #[test]
    fn pruning_only_removes_old_disposable_publications() {
        let (_root, source, cache, hash) = fixture();
        let loaded = load_at(&source, &hash, Some(&cache)).unwrap();
        let keep = loaded.cache_path.unwrap();
        let stale = cache.join(format!("{}.json.gz", "1".repeat(64)));
        fs::write(&stale, b"old publication").unwrap();
        let other = cache.join("README");
        fs::write(&other, b"leave alone").unwrap();
        prune(&cache, &keep, 0).unwrap();
        assert!(!stale.exists() && keep.exists() && other.exists() && source.exists());
    }
}
