//! Live catalogue metadata, copied locally, exercises the viewer's real refresh
//! path without changing acquisition controls or the user's open window.
use super::*;

#[test]
#[ignore = "Reads locally published HECATE and SGA image inventories"]
fn live_image_inventory_refresh_keeps_both_catalogues_and_publishes_arrivals() {
    let root = starmaps_app::repository();
    let live: Value = serde_json::from_slice(
        &std::fs::read(root.join("datasets/galaxy-images/index.json")).unwrap(),
    )
    .unwrap();
    let ids = live["available_pgcs"].as_array().unwrap();
    assert!(ids.len() > 503);
    assert_eq!(live["current_default"], "legacy");
    let temp = tempfile::Builder::new()
        .prefix("inventory-refresh-test-")
        .tempdir_in(root.join("datasets/galaxy-images"))
        .unwrap();
    let mut before = live.clone();
    before["available_pgcs"] = json!([ids[0]]);
    before["verified_images"] = json!(1);
    std::fs::write(
        temp.path().join("index.json"),
        serde_json::to_vec(&before).unwrap(),
    )
    .unwrap();
    let mut state = State::default();
    state.control = temp.path().to_path_buf();
    state.all_images = true;
    state.show_markers = false;
    let ctx = egui::Context::default();
    state.poll(&ctx);
    let deadline = Instant::now() + Duration::from_secs(10);
    while state.index_probe.is_some() {
        assert!(
            Instant::now() < deadline,
            "Background image inventory probe timed out"
        );
        std::thread::sleep(Duration::from_millis(1));
        state.poll(&ctx);
    }
    assert!(state.available(ids[0].as_u64().unwrap()));
    let revision = state.cache_revision;
    let store = state.store.clone();
    std::fs::write(
        temp.path().join("index.json"),
        serde_json::to_vec(&live).unwrap(),
    )
    .unwrap();
    state.last_probe = Instant::now() - Duration::from_secs(6);
    state.poll(&ctx);
    let deadline = Instant::now() + Duration::from_secs(10);
    while state.index_probe.is_some() {
        assert!(
            Instant::now() < deadline,
            "Background image inventory probe timed out"
        );
        std::thread::sleep(Duration::from_millis(1));
        state.poll(&ctx);
    }
    let mut expected = ids
        .iter()
        .map(|x| x.as_u64().unwrap())
        .collect::<HashSet<_>>();
    assert!(expected.iter().all(|id| *id < (1u64 << 62)));
    let sga = state.status["sga"]["available_pgcs"].as_array().unwrap();
    assert!(sga.len() > 10000);
    assert_eq!(state.status["sga"]["current_default"], "legacy");
    let sga_ids = sga
        .iter()
        .map(|x| x.as_u64().unwrap())
        .collect::<HashSet<_>>();
    assert!(sga_ids.iter().all(|id| *id >= (1u64 << 62)));
    expected.extend(&sga_ids);
    assert_eq!(state.known_pgcs.as_ref().unwrap(), &expected);
    assert_eq!(state.status["verified_images"], live["verified_images"]);
    assert_ne!(
        state.cache_revision, revision,
        "Newly published images must invalidate atlas geometry"
    );
    assert_eq!(state.store, store);
    assert!(state.all_images && state.enabled && !state.show_markers);
    assert!(state.error.is_empty());
    println!(
        "Refreshed {} HECATE and {} SGA verified image identities; source IDs remain separate; geometry revision advanced",
        ids.len(),
        sga_ids.len()
    );
}
