//! Headless spatial-query/refresh verification. Never creates a window.
use anyhow::{Result, ensure};
use starmaps_app::extragalactic_unified::{self as map, Store, View};
use starmaps_core::Camera;
use std::{path::PathBuf, time::Instant};
fn main() -> Result<()> {
    let args = std::env::args().skip(1).collect::<Vec<_>>();
    ensure!(
        args.len() == 2,
        "usage: unified-galaxy-probe CACHE REPORT.json"
    );
    let cache = PathBuf::from(&args[0]);
    let started = Instant::now();
    let mut store = Store::open(&cache)?;
    let load_ms = started.elapsed().as_secs_f64() * 1000.;
    let mut samples = vec![];
    let mut refresh = vec![];
    let mut instances = vec![];
    let mut resolved = vec![];
    // Fit every node; every eligible identity must contribute exactly once.
    for mask in 0..16 {
        let view = View {
            camera: Camera::north_up(170., 35.),
            target: [0.; 3],
            scale: store.manifest.max_distances[(mask & 7) as usize].max(1.) * 2.,
            size: [1400., 900.],
            mask,
            nearest: false,
            local_volume: false,
            slice: None,
            nearby_quality: false,
        };
        let scene = store.query(&view)?;
        ensure!(
            scene.represented == store.manifest.totals[(mask & 7) as usize],
            "Count loss for mask {mask}"
        );
    }
    let local_count = store
        .query(&View {
            camera: Camera::north_up(170., 35.),
            target: starmaps_app::extragalactic_milky_way::centre(),
            scale: 200.,
            size: [1400., 900.],
            mask: 15,
            nearest: false,
            local_volume: true,
            slice: None,
            nearby_quality: false,
        })?
        .represented;
    let nearby = store
        .named
        .iter()
        .find(|n| n.pgc == 2557)
        .into_iter()
        .chain(store.named.iter())
        .flat_map(|n| &n.variants)
        .find(|v| v.masks & (1 << 7) != 0)
        .map(|v| v.xyz)
        .unwrap_or([0.; 3]);
    for i in 0..180 {
        if i % 30 == 0 {
            let started = Instant::now();
            store = Store::open(&cache)?;
            refresh.push(started.elapsed().as_secs_f64() * 1000.);
        }
        let phase = (i % 60) as f64 / 59.;
        let scale = 200. * (0.0001_f64).powf(phase);
        let mut camera = Camera::north_up(170., 35.);
        camera.turn(i as f64 * 0.031, (i as f64 * 0.017).sin() * 0.3);
        let scene = store.query(&View {
            camera,
            target: nearby,
            scale,
            size: [1400., 900.],
            mask: 15,
            nearest: false,
            local_volume: true,
            slice: None,
            nearby_quality: false,
        })?;
        ensure!(
            scene.bytes.len() / 16 <= map::MAX_PRIMITIVES + 512,
            "Unbounded draw population"
        );
        ensure!(scene.resolved.len() <= map::MAX_RESOLVED_IMAGES, "Unbounded shape detail");
        samples.push(scene.elapsed_ms);
        instances.push(scene.bytes.len() / 16);
        resolved.push(scene.resolved.len());
    }
    for mask in 0..16 {
        let scene = store.query(&View {
            camera: Camera::north_up(170., 35.),
            target: [0.; 3],
            scale: 1000.,
            size: [1400., 900.],
            mask,
            nearest: true,
            local_volume: false,
            slice: None,
            nearby_quality: false,
        })?;
        ensure!(
            scene.items.len() == store.manifest.nearest_counts[(mask & 7) as usize],
            "Nearest count mismatch"
        );
        let ids = scene
            .items
            .iter()
            .filter_map(|i| i.record.as_ref().map(|r| r.id))
            .collect::<std::collections::HashSet<_>>();
        ensure!(ids.len() == scene.items.len(), "Duplicate nearest galaxy");
        ensure!(
            scene
                .items
                .iter()
                .filter_map(|i| i.record.as_ref())
                .all(|r| r.nearest && r.method != 3 && r.source & mask != 0),
            "Invalid nearest eligibility"
        );
    }
    samples.sort_by(f64::total_cmp);
    let n = samples.len();
    let report = serde_json::json!({"scope":"Headless index open, orbit/zoom spatial queries, cache reopen and source-mask count checks; excludes native UI/GPU/display FPS and image preparation",
        "generation":store.manifest.generation,"totals":store.manifest.totals,"open_ms":load_ms,"query_median_ms":samples[n/2],"query_p95_ms":samples[n*95/100],"query_max_ms":samples[n-1],
        "refresh_open_ms":refresh,"max_draw_instances":instances.iter().max(),"max_resolved_shapes":resolved.iter().max(),"local_200_mpc_count":local_count,"camera_queries":n,"source_masks_verified":16,"nearest_masks_verified":16});
    std::fs::write(&args[1], serde_json::to_vec_pretty(&report)?)?;
    println!("{}", serde_json::to_string_pretty(&report)?);
    Ok(())
}
