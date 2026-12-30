//! Actual data, isolated derivative cache, no native window or app control.
use super::*;
use std::{sync::Arc, time::Instant};

fn fingerprint(scene: &Scene) -> String {
    use sha2::{Digest, Sha256};
    let mut points = scene
        .bytes
        .chunks_exact(16)
        .map(|p| p.to_vec())
        .collect::<Vec<_>>();
    points.sort();
    let mut hash = Sha256::new();
    for p in points {
        hash.update(p);
    }
    format!("{:x}", hash.finalize())
}
#[test]
#[ignore = "Actual verified 25.9M-row publication; isolated local cache and bounded spatial pressure"]
fn actual_runtime_caches_preserve_counts_positions_and_offline_details() {
    let output = crate::repository().join("datasets/performance/runtime-galaxy-caches");
    fs::create_dir_all(&output).unwrap();
    let mut store = Store::open(&default_cache()).unwrap();
    let generation = store.manifest.generation.clone();
    // Deliberately reduced in this test only, so actual-data zoom transitions
    // exercise eviction without reading gigabytes just to fill the default.
    store.pages = page_cache::Cache::new(1024 * 1024, 100_000);
    let region = REGIONS[4];
    let original = View {
        camera: structure_camera(),
        target: region.target(),
        scale: region.scale,
        size: [1400., 900.],
        mask: 15,
        nearest: false,
        local_volume: true,
        slice: None,
        nearby_quality: false,
    };
    let before = store.query(&original).unwrap();
    let count = before.represented;
    let hash = fingerprint(&before);
    let mut times = vec![];
    for i in 0..90 {
        let mut v = original.clone();
        v.target = REGIONS[i % REGIONS.len()].target();
        v.scale = [200., 40., 1., 0.03, 80.][i % 5];
        v.mask = [15, 1, 2, 4, 7][i % 5];
        v.camera
            .turn(i as f64 * 0.031, (i as f64 * 0.027).sin() * 0.2);
        let scene = store.query(&v).unwrap();
        times.push(scene.elapsed_ms);
        assert!(scene.bytes.len() / 16 <= MAX_PRIMITIVES + 512);
    }
    let after = store.query(&original).unwrap();
    assert_eq!(after.represented, count);
    assert_eq!(fingerprint(&after), hash);
    assert!(store.cache_audit()["pages"]["evictions"].as_u64().unwrap() > 0);
    assert_eq!(store.cache_audit()["pages"]["whole_cache_flushes"], 0);
    let m31 = store
        .named
        .iter()
        .find(|n| n.pgc == 2557)
        .unwrap()
        .variants
        .iter()
        .find(|v| v.masks & 128 != 0)
        .unwrap()
        .clone();
    let mut close = original.clone();
    close.target = m31.xyz;
    close.scale = 0.1;
    let scene = store.query(&close).unwrap();
    let record = scene
        .resolved
        .iter()
        .map(|r| &r.record)
        .chain(scene.items.iter().filter_map(|i| i.record.as_ref()))
        .find(|r| r.id == m31.id)
        .unwrap()
        .clone();
    // Test the downloaded, non-atlas SGA target with all depths visible, where
    // an unrelated background population can consume the overview sample.
    let shape_bytes = fs::read(store.root.join("shapes.bin")).unwrap();
    let sga = shape_bytes
        .chunks_exact(64)
        .find(|b| u64_at(b, 8) == (1_u64 << 62) + 45609)
        .unwrap();
    let sga_id = u64_at(sga, 0);
    let mut foreground = original.clone();
    foreground.local_volume = false;
    foreground.scale = 0.01;
    foreground.target = starmaps_core::icrs_direction(Some(130.792784), Some(-4.327583))
        .unwrap()
        .map(|v| v * 85.7895);
    foreground.camera = Camera::north_up(130.792784, -4.327583);
    let first = store.query_natural(&foreground).unwrap();
    assert!(
        first.resolved.iter().any(|r| r.record.id == sga_id),
        "Sparse background sampling lost the nearby downloaded SGA galaxy"
    );
    let total = first.represented;
    assert_eq!(store.query_natural(&foreground).unwrap().represented, total);
    foreground.camera.turn(0.07, 0.02);
    assert!(
        store
            .query_natural(&foreground)
            .unwrap()
            .resolved
            .iter()
            .any(|r| r.record.id == sga_id)
    );
    let temp = tempfile::tempdir_in(&output).unwrap();
    let manifest = Arc::new(store.manifest.clone());
    let mut reader = detail_index::Reader::new(manifest.clone(), Some(temp.path().into()));
    let start = Instant::now();
    let native = reader.detail(&record).unwrap();
    let cold_ms = start.elapsed().as_secs_f64() * 1000.;
    let first = reader.audit();
    assert_eq!(first["native_batch_reads"], 1);
    let alias = native["native_id"].as_str().unwrap();
    assert_eq!(reader.find_cached_alias(alias).unwrap().len(), 1);
    drop(reader);
    let mut reader = detail_index::Reader::new(manifest, Some(temp.path().into()));
    let start = Instant::now();
    assert_eq!(reader.detail(&record).unwrap(), native);
    let warm_ms = start.elapsed().as_secs_f64() * 1000.;
    assert_eq!(reader.audit()["native_batch_reads"], 0);
    assert_eq!(reader.audit()["local_hits"], 1);
    times.sort_by(f64::total_cmp);
    let report = serde_json::json!({"scope":"Actual catalogue queries under an isolated 1 MiB page budget, region/camera/zoom/source changes, exact pre/post geometry and count parity; no GUI/FPS measurement",
        "generation":generation,"source_parts":store.manifest.parts.len(),
        "placement_records":store.manifest.variants,"linked_entries":store.manifest.totals[7],
        "nearby_sga_found_independently_of_background_sample":true,
        "queries":times.len(),"query_median_ms":times[times.len()/2],"query_p95_ms":times[times.len()*95/100],
        "spatial_cache":store.cache_audit(),"region_count":count,"geometry_sha256":hash,
        "detail_cold_ms":cold_ms,"detail_reopened_local_ms":warm_ms,"cold_detail":first,"warm_detail":reader.audit(),
        "native_id":native["native_id"],"source_sha256":native["source_sha256"],"installed_app_touched":false});
    fs::write(
        output.join("actual-page-detail-report.json"),
        serde_json::to_vec_pretty(&report).unwrap(),
    )
    .unwrap();
    println!("{}", serde_json::to_string_pretty(&report).unwrap());
}
