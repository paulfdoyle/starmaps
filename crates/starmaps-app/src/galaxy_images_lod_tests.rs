use super::*;
fn fixture(
    count: usize,
) -> (
    Vec<Candidate>,
    Option<HashSet<u64>>,
    HashMap<u64, Cached>,
    overview::Overview,
) {
    let points = (0..32)
        .map(|i| volume::Point {
            offset: [
                (i as f32).sin() * 0.7,
                (i as f32).cos() * 0.4,
                (i as f32 * 0.7).sin() * 0.1,
            ],
            rgb: [190, 140, 80],
            light: 180,
        })
        .collect();
    let source = Arc::new(Source {
                proxy: None,
        points: Arc::new(points),
        provider: "fixture".into(),
        hash: "fixture-source".into(),
        credit: "Test colours".into(),
    });
    let mut candidates = Vec::new();
    let mut overview = overview::Overview::default();
    let mut known = HashSet::new();
    for i in 0..count {
        let c = Candidate {
            pgc: i as u64 + 1,
            native_pgc: Some(i as u64 + 1),
            ra: (i as f64 * 2.39996323).to_degrees() % 360.,
            dec: (i % 100) as f64 - 50.,
            distance: Some(100.),
            units: "Mpc",
            semi_major_arcmin: 1.,
        };
        known.insert(c.pgc);
        overview.entries.insert(
            c.pgc,
            overview::Entry {
                page: 0,
                uv: Rect::NOTHING,
                fov: 0.04,
                provider: source.provider.clone(),
                pixels: 32,
                credit: source.credit.clone(),
                sha256: source.hash.clone(),
                model: source.points.clone(),
                source: source.clone(),
            },
        );
        candidates.push(c);
    }
    (candidates, Some(known), HashMap::new(), overview)
}
fn settle_cache(
    cache: &mut Cache,
    ctx: &egui::Context,
    candidates: &[Candidate],
    represented: &HashSet<u64>,
    known: &Option<HashSet<u64>>,
    cached: &HashMap<u64, Cached>,
    overview: &overview::Overview,
    revision: u64,
) {
    let deadline = Instant::now() + Duration::from_secs(10);
    loop {
        cache.sync(
            ctx,
            candidates,
            represented,
            known,
            cached,
            overview,
            revision,
        );
        if !cache.pending() && cache.token != 0 {
            return;
        }
        assert!(Instant::now() < deadline, "Background cache did not settle");
        std::thread::sleep(Duration::from_millis(1));
    }
}
#[test]
fn blocked_worker_keeps_old_scene_and_rejects_superseded_structural_builds() {
    let (mut candidates, known, cached, overview) = fixture(300);
    let ctx = egui::Context::default();
    let represented = HashSet::new();
    let gate = Arc::new(std::sync::atomic::AtomicBool::new(false));
    let gate_thread = gate.clone();
    let (entered_send, entered) = std::sync::mpsc::channel();
    let (release, release_receive) = std::sync::mpsc::channel();
    let thread_id = std::thread::current().id();
    let worker = Worker::start(ctx.clone(), move |input, latest| {
        assert_ne!(
            std::thread::current().id(),
            thread_id,
            "Geometry must never build on the caller thread"
        );
        if gate_thread.swap(false, Ordering::AcqRel) {
            entered_send.send(input.generation).unwrap();
            release_receive
                .recv_timeout(Duration::from_secs(3))
                .unwrap();
        }
        Prepared::build(input, latest)
    });
    let mut cache = Cache::default();
    cache.worker = Some(worker);
    settle_cache(
        &mut cache,
        &ctx,
        &candidates,
        &represented,
        &known,
        &cached,
        &overview,
        0,
    );
    let token = cache.token;
    let old_candidates = cache.snapshot_candidates();
    let original_ra = candidates[0].ra;
    gate.store(true, Ordering::Release);
    candidates[0].ra = original_ra + 1.;
    cache.sync(
        &ctx,
        &candidates,
        &represented,
        &known,
        &cached,
        &overview,
        0,
    );
    entered.recv_timeout(Duration::from_secs(2)).unwrap();
    // Both calls must return while the geometry worker is deliberately held.
    candidates[0].ra = original_ra + 2.;
    cache.sync(
        &ctx,
        &candidates,
        &represented,
        &known,
        &cached,
        &overview,
        0,
    );
    candidates.swap(0, 299);
    candidates[299].ra = original_ra + 3.;
    cache.sync(
        &ctx,
        &candidates,
        &represented,
        &known,
        &cached,
        &overview,
        0,
    );
    assert_eq!(cache.token, token);
    assert_eq!(cache.candidates[0].ra, original_ra);
    assert_eq!(old_candidates[0].ra, original_ra);
    assert!(cache.pending());
    release.send(()).unwrap();
    settle_cache(
        &mut cache,
        &ctx,
        &candidates,
        &represented,
        &known,
        &cached,
        &overview,
        0,
    );
    assert_ne!(cache.token, token);
    assert_eq!(cache.builds, 2);
    assert!(cache.discarded() >= 1);
    assert!(same_candidates(&cache.candidates, &candidates));
    let i = cache.by_pgc[&candidates[299].pgc];
    assert_eq!(
        cache.records[i].centre,
        candidates[299].centre(false).unwrap()
    );
}
#[test]
fn source_arrivals_coalesce_without_starving_the_first_complete_snapshot() {
    let (candidates, known, cached, mut overview) = fixture(300);
    let ctx = egui::Context::default();
    let represented = HashSet::new();
    let (entered_send, entered) = std::sync::mpsc::channel();
    let (release, release_receive) = std::sync::mpsc::channel();
    let first = std::sync::atomic::AtomicBool::new(true);
    let revisions = Arc::new(Mutex::new(Vec::new()));
    let worker_revisions = revisions.clone();
    let worker = Worker::start(ctx.clone(), move |input, latest| {
        worker_revisions.lock().unwrap().push(input.revision.0);
        if first.swap(false, Ordering::AcqRel) {
            entered_send.send(()).unwrap();
            release_receive
                .recv_timeout(Duration::from_secs(3))
                .unwrap();
        }
        Prepared::build(input, latest)
    });
    let mut cache = Cache::default();
    cache.worker = Some(worker);
    cache.sync(
        &ctx,
        &candidates,
        &represented,
        &known,
        &cached,
        &overview,
        1,
    );
    entered.recv_timeout(Duration::from_secs(2)).unwrap();
    for revision in [2, 3] {
        for entry in overview.entries.values_mut() {
            let mut points = (*entry.source.points).clone();
            points[0].rgb = [revision * 20, 30, 40];
            let source = Arc::new(Source {
                proxy: None,
                points: Arc::new(points),
                provider: "fixture".into(),
                hash: format!("source-{revision}"),
                credit: "Test colours".into(),
            });
            entry.model = source.points.clone();
            entry.source = source;
        }
        cache.sync(
            &ctx,
            &candidates,
            &represented,
            &known,
            &cached,
            &overview,
            revision as u64,
        );
    }
    release.send(()).unwrap();
    settle_cache(
        &mut cache,
        &ctx,
        &candidates,
        &represented,
        &known,
        &cached,
        &overview,
        3,
    );
    assert_eq!(
        *revisions.lock().unwrap(),
        vec![1, 3],
        "Intermediate arrivals should not each queue a rebuild"
    );
    assert_eq!(cache.builds, 2);
    assert_eq!(cache.revision.0, 3);
    assert_eq!(cache.sources[0].hash, "source-3");
}
#[test]
fn releasing_a_cache_cancels_and_disposes_the_worker_without_joining_the_ui() {
    let (mut candidates, known, cached, overview) = fixture(300);
    let ctx = egui::Context::default();
    let represented = HashSet::new();
    let mut cache = Cache::default();
    settle_cache(
        &mut cache,
        &ctx,
        &candidates,
        &represented,
        &known,
        &cached,
        &overview,
        0,
    );
    // Replace the idle worker with a deliberately held worker, keeping the
    // published scene. Stop the old idle worker before dropping its handle.
    cache.worker.take().unwrap().stop(vec![]);
    let (entered_send, entered) = std::sync::mpsc::channel();
    let (release, release_receive) = std::sync::mpsc::channel();
    cache.worker = Some(Worker::start(ctx.clone(), move |input, latest| {
        entered_send.send(()).unwrap();
        release_receive
            .recv_timeout(Duration::from_secs(3))
            .unwrap();
        Prepared::build(input, latest)
    }));
    let shared = Arc::downgrade(&cache.worker.as_ref().unwrap().shared);
    let old = Arc::downgrade(&cache.active);
    candidates[0].distance = Some(101.);
    cache.sync(
        &ctx,
        &candidates,
        &represented,
        &known,
        &cached,
        &overview,
        0,
    );
    entered.recv_timeout(Duration::from_secs(2)).unwrap();
    drop(cache);
    release.send(()).unwrap();
    let deadline = Instant::now() + Duration::from_secs(3);
    while shared.upgrade().is_some() {
        assert!(
            Instant::now() < deadline,
            "Worker retained its snapshots after release"
        );
        std::thread::sleep(Duration::from_millis(1));
    }
    assert!(old.upgrade().is_none());
}

#[test]
#[ignore = "200,000-object refresh: measure GUI snapshot/publication work separately from the geometry worker"]
fn background_refresh_keeps_200000_objects_live_without_a_synchronous_build() {
    let (candidates, known, cached, mut overview) = fixture(200_000);
    // Independent source allocations model the real image inventory;
    // sharing is between snapshots, not between different galaxies.
    for entry in overview.entries.values_mut() {
        let old = &entry.source;
        let source = Arc::new(Source {
                proxy: None,
            points: Arc::new((*old.points).clone()),
            provider: old.provider.clone(),
            hash: old.hash.clone(),
            credit: old.credit.clone(),
        });
        entry.model = source.points.clone();
        entry.source = source;
    }
    let ctx = egui::Context::default();
    let represented = HashSet::new();
    let mut cache = Cache::default();
    settle_cache(
        &mut cache,
        &ctx,
        &candidates,
        &represented,
        &known,
        &cached,
        &overview,
        0,
    );
    assert_eq!(cache.records.len(), 200_000);
    let old_token = cache.token;
    let old_generation = cache.generation;
    let first = overview.entries.get_mut(&candidates[0].pgc).unwrap();
    let mut points = (*first.source.points).clone();
    points[0].rgb = [80, 170, 220];
    let source = Arc::new(Source {
                proxy: None,
        points: Arc::new(points),
        provider: "fixture".into(),
        hash: "refreshed-source".into(),
        credit: "Test colours".into(),
    });
    first.model = source.points.clone();
    first.source = source;
    let mut foreground = Vec::new();
    let mut capture = Vec::new();
    let mut publication = Vec::new();
    let mut old_frames = 0;
    let mut capture_frames = 0;
    let deadline = Instant::now() + Duration::from_secs(10);
    let started = Instant::now();
    loop {
        cache.sync(
            &ctx,
            &candidates,
            &represented,
            &known,
            &cached,
            &overview,
            1,
        );
        foreground.push(cache.foreground_ms);
        if cache.capture_ms > 0. {
            capture_frames += 1;
            capture.push(cache.capture_ms);
        }
        if cache.publish_ms > 0. {
            publication.push(cache.publish_ms);
        }
        assert_eq!(
            cache.records.len(),
            200_000,
            "Retain the complete previous geometry throughout preparation"
        );
        if cache.token == old_token {
            old_frames += 1;
            assert_eq!(cache.generation, old_generation);
        }
        if !cache.pending() {
            break;
        }
        assert!(Instant::now() < deadline);
        std::thread::sleep(Duration::from_millis(1));
    }
    assert!(
        capture_frames > 1,
        "Input capture must be split across frames"
    );
    assert!(old_frames > 1);
    assert_ne!(cache.token, old_token);
    assert_eq!(cache.sources[0].hash, "refreshed-source");
    foreground.sort_by(f64::total_cmp);
    capture.sort_by(f64::total_cmp);
    publication.sort_by(f64::total_cmp);
    let result = json!({"objects":cache.records.len(),"geometry_worker_ms":cache.build_ms,"foreground_cache_sync_median_ms":foreground[foreground.len()/2],"foreground_cache_sync_max_ms":foreground.last(),"snapshot_capture_max_ms":capture.last(),"snapshot_frames":capture_frames,"publication_max_ms":publication.last(),"previous_scene_retained_frames":old_frames,"refresh_elapsed_ms":started.elapsed().as_secs_f64()*1000.,"instance_bytes":cache.bytes.len(),"source_payload_shared":true,"foreground_samples_ms":foreground});
    let root = starmaps_app::repository().join("datasets/galaxy-images/volume-review");
    std::fs::create_dir_all(&root).unwrap();
    std::fs::write(
        root.join("performance-lod-background.json"),
        serde_json::to_vec_pretty(&result).unwrap(),
    )
    .unwrap();
    println!("{result}");
}

#[test]
fn inferred_projection_matches_perspective_orthographic_and_pc_conversion() {
    let mut camera = starmaps_core::Camera::north_up(62., 17.);
    camera.turn(0.7, -0.2);
    for units in [1., 1e6] {
        for mix in [0., 0.4, 1.] {
            let pose = starmaps_app::extragalactic_camera::Pose {
                camera: camera.clone(),
                target: [1.1, -2.2, 0.3],
                scale: 120.,
                perspective: mix,
            };
            let project = |p: [f64; 3]| pose.project(p.map(|v| v / units), [1200., 800.]);
            let frame = Projection::new(
                &camera,
                [1200., 800.],
                [15. * units, 20. * units, 30. * units],
                &project,
            )
            .unwrap();
            for p in [[0., 0., 0.], [8., -6., 40.], [-20., 10., -50.]] {
                let world = p.map(|v| v * units);
                let (actual, _) = frame.project(world, 0.).unwrap();
                let expected = project(world).unwrap();
                assert!(
                    actual
                        .iter()
                        .zip(expected)
                        .all(|(a, b)| (a - b).abs() < 1e-8),
                    "{actual:?} {expected:?}"
                );
            }
        }
    }
}
#[test]
fn coarse_volume_has_positive_thickness_and_bounded_oriented_axes() {
    let points = (0..32)
        .map(|i| {
            let a = i as f32 * 2.399963;
            volume::Point {
                offset: [a.cos() * 0.8, a.sin() * 0.4 + a.cos() * 0.5, a.sin() * 0.02],
                rgb: [190, 140, 80],
                light: 180,
            }
        })
        .collect::<Vec<_>>();
    let (axes, rgb) = proxy(&points);
    let determinant = axes[0][0] * (axes[1][1] * axes[2][2] - axes[1][2] * axes[2][1])
        - axes[1][0] * (axes[0][1] * axes[2][2] - axes[0][2] * axes[2][1])
        + axes[2][0] * (axes[0][1] * axes[1][2] - axes[0][2] * axes[1][1]);
    assert!(determinant > 1e-5);
    assert!(
        axes[0][1].abs() > 0.1,
        "Retain the source cloud's tilted covariance"
    );
    assert!(
        axes.iter()
            .all(|a| a.iter().map(|v| v * v).sum::<f32>().sqrt() <= 1.50001)
    );
    assert!((rgb[0] - 190. / 255.).abs() < 1e-6);
}

#[test]
fn leaving_the_lod_view_cancels_pending_work_but_keeps_the_last_geometry_hot() {
    let (mut candidates, known, cached, overview) = fixture(300);
    let ctx = egui::Context::default();
    let represented = HashSet::new();
    let gate = Arc::new(std::sync::atomic::AtomicBool::new(false));
    let thread_gate = gate.clone();
    let (entered_send, entered) = std::sync::mpsc::channel();
    let (release, release_receive) = std::sync::mpsc::channel();
    let (finished_send, finished) = std::sync::mpsc::channel();
    let worker = Worker::start(ctx.clone(), move |input, latest| {
        let held = thread_gate.swap(false, Ordering::AcqRel);
        if held {
            entered_send.send(()).unwrap();
            release_receive
                .recv_timeout(Duration::from_secs(3))
                .unwrap();
        }
        let result = Prepared::build(input, latest);
        if held {
            finished_send.send(result.is_none()).unwrap();
        }
        result
    });
    let mut cache = Cache::default();
    cache.worker = Some(worker);
    settle_cache(
        &mut cache,
        &ctx,
        &candidates,
        &represented,
        &known,
        &cached,
        &overview,
        0,
    );
    let token = cache.token;
    let original_ra = candidates[0].ra;
    gate.store(true, Ordering::Release);
    candidates[0].ra += 1.;
    cache.sync(
        &ctx,
        &candidates,
        &represented,
        &known,
        &cached,
        &overview,
        0,
    );
    entered.recv_timeout(Duration::from_secs(2)).unwrap();
    cache.pause(&ctx);
    assert!(!cache.pending());
    assert_eq!(cache.token, token);
    candidates[0].ra = original_ra;
    cache.sync(
        &ctx,
        &candidates,
        &represented,
        &known,
        &cached,
        &overview,
        0,
    );
    assert!(!cache.pending());
    assert_eq!(cache.token, token);
    release.send(()).unwrap();
    assert!(finished.recv_timeout(Duration::from_secs(2)).unwrap());
}
