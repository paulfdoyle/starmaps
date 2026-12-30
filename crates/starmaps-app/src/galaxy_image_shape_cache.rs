//! Disposable, exact light-sample assets. Original-image verification and RGBA
//! decoding precede this cache; warm reuse skips CDF/proxy/sample preparation.
use super::{Candidate, Receipt, volume};
use sha2::{Digest, Sha256};
use std::{
    fs::{self, File, OpenOptions},
    io::{Read, Write},
    path::{Path, PathBuf},
    sync::{
        LazyLock,
        atomic::{AtomicU64, Ordering},
    },
};

type Asset = (Vec<volume::Point>, Option<([[f32; 3]; 3], [f32; 3])>);
const MAX_FILE: usize = 2 * 1024 * 1024;
const BUDGET: u64 = 512 * 1024 * 1024;
const RESERVE: u64 = 20 * 1024u64.pow(3);
static HITS: AtomicU64 = AtomicU64::new(0);
static BUILDS: AtomicU64 = AtomicU64::new(0);
static INVALID: AtomicU64 = AtomicU64::new(0);
static WRITES: AtomicU64 = AtomicU64::new(0);
static NEXT: AtomicU64 = AtomicU64::new(0);
static ALGORITHM: LazyLock<Vec<u8>> = LazyLock::new(|| {
    let mut hash = Sha256::new();
    hash.update(include_bytes!("galaxy_image_shape.rs"));
    hash.update(include_bytes!("galaxy_images_volume.rs"));
    hash.update(include_bytes!("extragalactic_structure.rs"));
    hash.finalize().to_vec()
});

fn root() -> Option<PathBuf> {
    std::env::var_os("STARMAPS_SHAPE_CACHE")
        .map(PathBuf::from)
        .or_else(|| {
            std::env::var_os("HOME").map(|h| {
                PathBuf::from(h).join(if cfg!(target_os = "macos") {
                    "Library/Caches/Starmaps/galaxy-shapes-v1"
                } else {
                    ".cache/starmaps/galaxy-shapes-v1"
                })
            })
        })
}

fn key(c: &Candidate, r: &Receipt, rgba: &[u8], size: [usize; 2], count: usize) -> String {
    let mut hash = Sha256::new();
    hash.update(b"starmaps.exact-shape.v1");
    hash.update(&*ALGORITHM);
    // Samples are in local angular units: camera, active radial placement and
    // world units deliberately do not invalidate this reusable asset.
    hash.update(
        serde_json::to_vec(&serde_json::json!([
            c.pgc,
            c.native_pgc,
            c.ra,
            c.dec,
            c.semi_major_arcmin,
            r,
            size,
            count
        ]))
        .unwrap(),
    );
    hash.update(rgba);
    format!("{:x}", hash.finalize())
}
fn encode(key: &str, asset: &Asset) -> Vec<u8> {
    let mut payload = vec![];
    payload.extend((asset.0.len() as u32).to_le_bytes());
    payload.extend(u32::from(asset.1.is_some()).to_le_bytes());
    let (axes, rgb) = asset.1.unwrap_or(([[0.; 3]; 3], [0.; 3]));
    for f in axes.into_iter().flatten().chain(rgb) {
        payload.extend(f.to_le_bytes());
    }
    for p in &asset.0 {
        for f in p.offset {
            payload.extend(f.to_le_bytes());
        }
        payload.extend(p.rgb);
        payload.push(p.light);
    }
    let mut bytes = b"SGSHAPE1".to_vec();
    bytes.extend(key.as_bytes());
    bytes.extend(Sha256::digest(&payload));
    bytes.extend(payload);
    bytes
}
fn decode(bytes: &[u8], key: &str) -> Option<Asset> {
    if bytes.len() < 160
        || bytes.len() > MAX_FILE
        || &bytes[..8] != b"SGSHAPE1"
        || &bytes[8..72] != key.as_bytes()
    {
        return None;
    }
    let payload = &bytes[104..];
    if Sha256::digest(payload).as_slice() != &bytes[72..104] {
        return None;
    }
    let count = u32::from_le_bytes(payload[..4].try_into().ok()?) as usize;
    let flag = u32::from_le_bytes(payload[4..8].try_into().ok()?);
    if count > 100_000 || flag > 1 || payload.len() != 56 + count * 16 {
        return None;
    }
    let mut floats = [0_f32; 12];
    for (i, f) in floats.iter_mut().enumerate() {
        *f = f32::from_le_bytes(payload[8 + i * 4..12 + i * 4].try_into().ok()?);
        if !f.is_finite() {
            return None;
        }
    }
    let proxy = (flag == 1).then(|| {
        (
            std::array::from_fn(|i| std::array::from_fn(|j| floats[i * 3 + j])),
            [floats[9], floats[10], floats[11]],
        )
    });
    let mut model = Vec::with_capacity(count);
    for b in payload[56..].chunks_exact(16) {
        let offset =
            std::array::from_fn(|i| f32::from_le_bytes(b[i * 4..i * 4 + 4].try_into().unwrap()));
        if !offset.iter().all(|v| v.is_finite()) {
            return None;
        }
        model.push(volume::Point {
            offset,
            rgb: b[12..15].try_into().ok()?,
            light: b[15],
        });
    }
    Some((model, proxy))
}
fn load(root: &Path, key: &str) -> Option<Asset> {
    let path = root.join(format!("{key}.shape"));
    let mut file = File::open(&path).ok()?;
    if file.metadata().ok()?.len() as usize > MAX_FILE {
        INVALID.fetch_add(1, Ordering::Relaxed);
        return None;
    }
    let mut bytes = vec![];
    (&mut file)
        .take((MAX_FILE + 1) as u64)
        .read_to_end(&mut bytes)
        .ok()?;
    let asset = decode(&bytes, key);
    if asset.is_none() {
        INVALID.fetch_add(1, Ordering::Relaxed);
    } else {
        let _ = file.set_times(fs::FileTimes::new().set_modified(std::time::SystemTime::now()));
    }
    asset
}
fn save(root: &Path, key: &str, asset: &Asset) -> anyhow::Result<()> {
    let mut parent = root;
    while !parent.exists() {
        parent = parent
            .parent()
            .ok_or_else(|| anyhow::anyhow!("No cache parent"))?;
    }
    anyhow::ensure!(
        fs2::available_space(parent)? > RESERVE,
        "Shape cache reserve reached"
    );
    fs::create_dir_all(root)?;
    let bytes = encode(key, asset);
    anyhow::ensure!(bytes.len() <= MAX_FILE, "Shape asset exceeds bound");
    let temp = root.join(format!(
        ".{key}.{}-{}.part",
        std::process::id(),
        NEXT.fetch_add(1, Ordering::Relaxed)
    ));
    let result = (|| -> anyhow::Result<()> {
        let mut file = OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&temp)?;
        file.write_all(&bytes)?;
        drop(file);
        fs::rename(&temp, root.join(format!("{key}.shape")))?;
        // Runs only on the background image loader, never a rendering frame.
        let mut files = vec![];
        let mut total = 0;
        for item in fs::read_dir(root)?.flatten() {
            let p = item.path();
            if p.extension().is_some_and(|e| e == "shape") {
                let m = item.metadata()?;
                total += m.len();
                files.push((m.modified()?, m.len(), p));
            }
        }
        files.sort_by_key(|r| r.0);
        let mut remaining = files.len();
        for (_, size, path) in files {
            if total <= BUDGET && remaining <= 8192 {
                break;
            }
            if path.file_stem().is_some_and(|s| s != key) && fs::remove_file(path).is_ok() {
                total = total.saturating_sub(size);
                remaining -= 1;
            }
        }
        WRITES.fetch_add(1, Ordering::Relaxed);
        Ok(())
    })();
    let _ = fs::remove_file(temp);
    result
}
pub(super) fn sample(
    c: &Candidate,
    r: &Receipt,
    rgba: &[u8],
    size: [usize; 2],
    count: usize,
) -> Asset {
    sample_in(root().as_deref(), c, r, rgba, size, count)
}
fn sample_in(
    root: Option<&Path>,
    c: &Candidate,
    r: &Receipt,
    rgba: &[u8],
    size: [usize; 2],
    count: usize,
) -> Asset {
    let key = key(c, r, rgba, size, count);
    if let Some(asset) = root.and_then(|p| load(p, &key)) {
        HITS.fetch_add(1, Ordering::Relaxed);
        return asset;
    }
    BUILDS.fetch_add(1, Ordering::Relaxed);
    let asset = volume::sample_with_proxy(c, r, rgba, size, count);
    if let Some(root) = root {
        let _ = save(root, &key, &asset);
    }
    asset
}
pub(super) fn audit() -> serde_json::Value {
    serde_json::json!({"hits":HITS.load(Ordering::Relaxed),
    "builds":BUILDS.load(Ordering::Relaxed),"invalid_entries":INVALID.load(Ordering::Relaxed),
    "writes":WRITES.load(Ordering::Relaxed),"disk_budget_bytes":BUDGET,"original_verification_preserved":true})
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn prepared_samples_are_exact_reusable_and_receipt_bound() {
        let temp = tempfile::tempdir_in(starmaps_app::repository().join("datasets")).unwrap();
        let c = Candidate {
            pgc: 2557,
            native_pgc: Some(2557),
            ra: 10.6847,
            dec: 41.2688,
            distance: Some(0.7722),
            units: "Mpc",
            semi_major_arcmin: 90.,
        };
        let r:Receipt=serde_json::from_value(serde_json::json!({"format":"fixture","pgc":2557,"catalogue_id":"hecate-v1.1",
            "ra_deg":c.ra,"dec_deg":c.dec,"distance_mpc":0.7722,"fov_deg":3.0,"projection":"TAN","north_up_east_left":true,
            "image_path":"fixture.jpg","image_sha256":"fixture","bytes":0,"credit":"fixture","policy_url":"fixture","license_url":"fixture",
            "url":"fixture","band":"optical","processing":"fixture","qa":{"width":64},"native_catalogue_sha256":"fixture",
            "provider":"legacy","native_row":{}})).unwrap();
        let rgba = (0..64 * 64)
            .flat_map(|i| [(i % 255) as u8, 120, 210, 255])
            .collect::<Vec<_>>();
        let expected = volume::sample_with_proxy(&c, &r, &rgba, [64, 64], 1024);
        let key = key(&c, &r, &rgba, [64, 64], 1024);
        // A tiny prewritten derivative exercises warm reads even on CI machines
        // below the production writer's 20 GiB reserve.
        fs::write(
            temp.path().join(format!("{key}.shape")),
            encode(&key, &expected),
        )
        .unwrap();
        assert_eq!(
            sample_in(Some(temp.path()), &c, &r, &rgba, [64, 64], 1024),
            expected
        );
        let mut placed = c.clone();
        placed.distance = Some(772_200.);
        placed.units = "pc";
        assert_eq!(super::key(&placed, &r, &rgba, [64, 64], 1024), key);
        assert_eq!(
            sample_in(Some(temp.path()), &placed, &r, &rgba, [64, 64], 1024),
            expected
        );
        let mut changed = r.clone();
        changed.credit = "updated receipt".into();
        assert_ne!(super::key(&c, &changed, &rgba, [64, 64], 1024), key);
        assert_ne!(super::key(&c, &r, &rgba, [64, 64], 1025), key);
        let path = temp.path().join(format!("{key}.shape"));
        fs::write(&path, b"damaged").unwrap();
        assert_eq!(
            sample_in(Some(temp.path()), &c, &r, &rgba, [64, 64], 1024),
            expected
        );
    }
    #[test]
    fn asset_roundtrip_rejects_wrong_keys_corruption_and_truncation() {
        let key = "a".repeat(64);
        let asset = (
            vec![volume::Point {
                offset: [0.1, -0.2, 0.3],
                rgb: [1, 222, 3],
                light: 217,
            }],
            Some(([[1., 0., 0.], [0., 2., 0.], [0., 0., 0.]], [0.2, 0.4, 0.8])),
        );
        let bytes = encode(&key, &asset);
        assert_eq!(decode(&bytes, &key), Some(asset));
        assert!(decode(&bytes, &"b".repeat(64)).is_none());
        let mut bad = bytes.clone();
        *bad.last_mut().unwrap() ^= 1;
        assert!(decode(&bad, &key).is_none());
        assert!(decode(&bytes[..bytes.len() - 1], &key).is_none());
    }
}
