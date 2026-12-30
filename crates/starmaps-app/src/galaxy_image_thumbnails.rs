//! Disposable, receipt-bound 32px derivatives. Originals are always validated.
use super::{Candidate, Receipt, decode_observation, validated_observation};
use std::{
    io::Write,
    path::Path,
    sync::atomic::{AtomicU64, Ordering},
};

pub(super) const SIDE: usize = 32;
const MAGIC: &[u8; 16] = b"STARMAPS-MINI-01";
const PIXELS: usize = SIDE * SIDE * 4;
const HEADER: usize = 16 + 64 + 4 + 64;
static TEMP_ID: AtomicU64 = AtomicU64::new(0);

pub(super) struct Thumbnail {
    pub candidate: Candidate,
    pub receipt: Receipt,
    pub rgba: Vec<u8>,
    pub original_pixels: usize,
    pub cache_hit: bool,
}
fn key(image_sha: &str, receipt_sha: &str) -> String {
    starmaps_app::extragalactic::hash(
        format!("masked-triangle-rgba32-v1:{image_sha}:{receipt_sha}").as_bytes(),
    )
}
fn encode(key: &str, size: usize, rgba: &[u8]) -> Vec<u8> {
    let mut out = Vec::with_capacity(HEADER + PIXELS);
    out.extend(MAGIC);
    out.extend(key.as_bytes());
    out.extend((size as u32).to_le_bytes());
    out.extend(starmaps_app::extragalactic::hash(rgba).as_bytes());
    out.extend(rgba);
    out
}
fn decode(bytes: &[u8], key: &str, size: usize) -> Option<Vec<u8>> {
    if bytes.len() != HEADER + PIXELS
        || &bytes[..16] != MAGIC
        || &bytes[16..80] != key.as_bytes()
        || u32::from_le_bytes(bytes[80..84].try_into().ok()?) as usize != size
        || starmaps_app::extragalactic::hash(&bytes[HEADER..]).as_bytes() != &bytes[84..HEADER]
    {
        return None;
    }
    Some(bytes[HEADER..].to_vec())
}
fn save(root: &Path, backing_store: &Path, key: &str, bytes: &[u8]) -> anyhow::Result<()> {
    anyhow::ensure!(
        backing_store.is_dir(),
        "Backing observation drive became unavailable"
    );
    // Optional derivative writes must respect the same 20 GiB writer reserve.
    let mut existing = root;
    while !existing.exists() {
        existing = existing
            .parent()
            .ok_or_else(|| anyhow::anyhow!("No cache parent"))?;
    }
    anyhow::ensure!(
        fs2::available_space(existing)? > 20 * 1024u64.pow(3) + bytes.len() as u64,
        "Thumbnail writer reserve reached"
    );
    std::fs::create_dir_all(root)?;
    let temp = root.join(format!(
        ".{key}.{}-{}.part",
        std::process::id(),
        TEMP_ID.fetch_add(1, Ordering::Relaxed)
    ));
    let result = (|| -> anyhow::Result<()> {
        let mut f = std::fs::OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&temp)?;
        f.write_all(bytes)?;
        // This is a disposable, checksum-verified derivative. Atomic rename
        // prevents partial normal reads; after a crash, size/hash checks reject
        // a missing or incomplete cache and rebuild it from validated originals.
        // A hardware flush per 4 KiB tile needlessly serializes preparation.

        drop(f);
        std::fs::rename(&temp, root.join(format!("{key}.thumb")))?;
        Ok(())
    })();
    let _ = std::fs::remove_file(temp);
    result
}
pub(super) fn load(store: &Path, candidate: &Candidate) -> anyhow::Result<Thumbnail> {
    load_at(store, candidate, None)
}
pub(super) fn load_at(
    store: &Path,
    candidate: &Candidate,
    override_root: Option<&Path>,
) -> anyhow::Result<Thumbnail> {
    let _activity=starmaps_app::user_activity::UserActivity::begin("Loading the requested galaxy thumbnail");
    let verified = validated_observation(store, candidate)?;
    let key = key(&verified.receipt.image_sha256, &verified.receipt_sha256);
    let root = override_root
        .map(Path::to_path_buf)
        .unwrap_or_else(|| verified.store.join("derived-thumbnails/v1"));
    let path = root.join(format!("{key}.thumb"));
    let size = verified.receipt.qa["width"].as_u64().unwrap_or(0) as usize;
    if matches!(size, 512 | 1024)
        && std::fs::metadata(&path).is_ok_and(|m| m.len() == (HEADER + PIXELS) as u64)
    {
        if let Ok(bytes) = std::fs::read(path) {
            if let Some(rgba) = decode(&bytes, &key, size) {
                return Ok(Thumbnail {
                    candidate: candidate.clone(),
                    receipt: verified.receipt,
                    rgba,
                    original_pixels: size,
                    cache_hit: true,
                });
            }
        }
    }
    let loaded = decode_observation(candidate, verified.receipt, &verified.bytes, 0)?;
    let image = image::RgbaImage::from_raw(size as u32, size as u32, loaded.rgba)
        .ok_or_else(|| anyhow::anyhow!("Invalid verified image dimensions"))?;
    let rgba = image::imageops::resize(
        &image,
        SIDE as u32,
        SIDE as u32,
        image::imageops::FilterType::Triangle,
    )
    .into_raw();
    // Cache failure never makes an otherwise valid observation unavailable.
    let _ = save(&root, &verified.store, &key, &encode(&key, size, &rgba));
    Ok(Thumbnail {
        candidate: candidate.clone(),
        receipt: loaded.receipt,
        rgba,
        original_pixels: size,
        cache_hit: false,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn receipt_identity_and_payload_corruption_invalidate_a_derivative() {
        let a = key("image-a", "receipt-a");
        let b = key("image-a", "receipt-b");
        let rgba = (0..PIXELS).map(|i| (i % 251) as u8).collect::<Vec<_>>();
        let mut encoded = encode(&a, 512, &rgba);
        assert_eq!(decode(&encoded, &a, 512), Some(rgba));
        assert!(decode(&encoded, &b, 512).is_none());
        assert!(decode(&encoded, &a, 1024).is_none());
        encoded[HEADER + 14] ^= 1;
        assert!(decode(&encoded, &a, 512).is_none());
        assert!(decode(&encoded[..10], &a, 512).is_none());
    }
    #[test]
    #[ignore = "Requires a locally verified HECATE observation"]
    fn persistent_thumbnail_reuses_exact_pixels_and_repairs_corruption() {
        let control = starmaps_app::repository().join("datasets/galaxy-images/index.json");
        let index: serde_json::Value =
            serde_json::from_slice(&std::fs::read(control).unwrap()).unwrap();
        let store = Path::new(index["store"].as_str().unwrap());
        let pgc = index["available_pgcs"][0].as_u64().unwrap();
        let r: Receipt = serde_json::from_slice(
            &std::fs::read(store.join(format!("verified/{}/{pgc}.json", pgc / 1024))).unwrap(),
        )
        .unwrap();
        let c = Candidate {
            pgc,
            native_pgc: Some(pgc),
            ra: r.ra_deg,
            dec: r.dec_deg,
            distance: r.distance_mpc,
            units: "Mpc",
            semi_major_arcmin: 1.,
        };
        let temp = tempfile::Builder::new()
            .prefix("thumbnail-test-")
            .tempdir_in(starmaps_app::repository().join("datasets"))
            .unwrap();
        let first = load_at(store, &c, Some(temp.path())).unwrap();
        assert!(!first.cache_hit);
        let second = load_at(store, &c, Some(temp.path())).unwrap();
        assert!(second.cache_hit);
        assert_eq!(first.rgba, second.rgba);
        let file = std::fs::read_dir(temp.path())
            .unwrap()
            .next()
            .unwrap()
            .unwrap()
            .path();
        std::fs::write(file, b"broken").unwrap();
        let repaired = load_at(store, &c, Some(temp.path())).unwrap();
        assert!(!repaired.cache_hit);
        assert_eq!(first.rgba, repaired.rgba);
        assert!(load_at(store, &c, Some(temp.path())).unwrap().cache_hit);
        // A warm derivative must never hide a damaged original JPEG.
        let local = temp.path().join("source");
        let receipt_path = format!("verified/{}/{pgc}.json", pgc / 1024);
        std::fs::create_dir_all(local.join(&receipt_path).parent().unwrap()).unwrap();
        std::fs::copy(store.join(&receipt_path), local.join(&receipt_path)).unwrap();
        let image_path = local.join(&r.image_path);
        std::fs::create_dir_all(image_path.parent().unwrap()).unwrap();
        std::fs::copy(store.join(&r.image_path), &image_path).unwrap();
        assert!(load_at(&local, &c, Some(temp.path())).unwrap().cache_hit);
        let mut bytes = std::fs::read(&image_path).unwrap();
        bytes[20] ^= 1;
        std::fs::write(&image_path, bytes).unwrap();
        assert!(load_at(&local, &c, Some(temp.path())).is_err());
        let mut wrong = c;
        wrong.ra += 0.1;
        assert!(load_at(store, &wrong, Some(temp.path())).is_err());
    }
}
