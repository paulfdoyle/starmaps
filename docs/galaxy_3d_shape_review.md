# Galaxy 3D shape review

The active native survey-image layer now uses fixed, photo-coloured point volumes whenever the view is 3D. This includes HECATE and SGA; photographs remain in sky views, galleries and information panels. Positions and supplied/explicitly linked distances are unchanged. The registered image now fixes the projected light shape, position angle and colours. Only a small bounded line-of-sight thickness is estimated; it is not measured depth or inclination. No generic bulge or morphology-based spheroid is added to HECATE/SGA survey images.

| Reviewed path | Result |
|---|---|
| `galaxy_images_ui::State::draw`: full catalogue maps, shared atlas/stellar overlays | All distance-based views route to the volume renderer; only sky views route to textured observation planes. |
| `extragalactic_photo_ui`: survey-image drill-down, including the UGC02968 example | Image-constrained 3D light samples, initially at the photographic north-up/east-left angle. Reset model / R and Match photograph restore that angle after orbiting. Exact saved overview return remains supported. |
| SGA source images | Same volume path, including exact linked-HECATE distances and duplicate suppression. Native D26 controls physical radius; unknown distances remain sky-only. |
| Prepared illustrated galaxies, including Andromeda | Existing illustrative image-guided continuous volume sampler retained; separate from the corrected survey-image layer. |
| Browser companion `web/app.js`, `web/models.js` | Already uses point volumes in 3D. Its sprites are plain catalogue markers in the sky view, not photographs. |
| Planets, moons, spacecraft and stellar glows | Physical surfaces/meshes remain 3D. Procedural star-glow quads are not astronomical photographs. The irregular-moon builder's image rotations are offline colour registration onto a 3D mesh. |

## Tiny-galaxy optimisation

Galaxies below **14 logical pixels** use a cached, eight-face 3D octahedron. Its principal sky-plane axes follow all pixels in the cached rendition, with luminosity-weighted source colour and the same bounded estimated depth. This avoids rounding caused by fitting only 32 random samples or drawing Cholesky columns as octahedron axes. Synthetic stress fixtures retain their existing fallback proxy. It rotates in world space with the rest of the scene. The native centre and physical radius stay fixed; the existing visibility boost and 0.8px thickness padding make very small shapes rasterizable from the side.

The GPU draws these volumes as instances from an **80-byte record per galaxy**: 16 MB for 200,000 instances. Orbit, zoom and selection change camera uniforms without rebuilding or re-uploading that geometry. Frustum checks and picking use cached native centres. Catalogue changes, model arrivals and representation filters invalidate the cache; unchanged inventories do not. Missing angular sizes (NaN) compare by their stored bits so they cannot trigger a rebuild every frame.

As a galaxy reaches 14px it returns to the point-volume renderer. Selected galaxies retain dense detail at any zoom. Coarse instances have their own eight-triangle representation; they do not consume the 240,000 detailed-point budget or force other visible galaxies out of the scene.

| Scenario | Previous volume CPU time | New warm-cache CPU time |
|---|---:|---:|
| 8,000 visible galaxies | 3.69 ms | 0.91 ms |
| 200,000 visible galaxies | 53.58 ms | 6.38 ms |

The 200,000-object case retains **199,999 coarse 3D volumes plus one selected 24,576-point volume**. This is roughly an **8.4× reduction in CPU rendering time**. Measurements use the same release-mode 1200×800 CPU harness on the local Apple M5 Pro, with 12 frames per scenario. Cache preparation now runs on a background worker; the former approximately 75 ms synchronous preparation no longer occupies the render thread. See the refresh measurements below. See `performance-lod.json` alongside the original `performance.json`.

A separate real GPU render/readback check at **640×480** measures **2.55 ms median** for 200,000 eight-face volumes while the camera moves. It checks side-view visibility, selected-object exclusion, zoom handoff, all 200,000 submitted instances, and geometry-buffer reuse. The one-object test plus the full stress scene require two total uploads; subsequent orbit/zoom/selection frames require none. These GPU submit-and-wait measurements are separate from the CPU timings, not an end-to-end application FPS claim. Raw values are in `performance-lod-gpu.json`. The test also writes `lod-stress-gpu.png`, a synthetic stress fixture rather than a sky image. The optional whole-atlas UI capture waits for the growing image inventory to settle; this review uses the bounded GPU readback test for the stress rendering.

The optimisation passed 14 focused image/geometry/cache tests (including real Metal readback and native receipt checks), 42 application tests and the five Python image tests. The GPU stress renderer saves a local PNG for inspection. Run the existing focused command below with `--include-ignored` to repeat both performance benchmarks and the external-disk checks.

## Background refresh without a build-time frame stall

`galaxy_images_lod.rs` publishes complete immutable snapshots. A single reusable worker in `galaxy_images_lod_worker.rs` computes native centres, covariance shapes, lookup tables, credits and instance bytes. The GUI continues using the preceding snapshot and GPU buffer until the replacement is ready; publication moves an `Arc` rather than rebuilding or copying the scene.

Input capture also has a **2 ms target budget per frame**, checked every 128 rows. Image workers prepare immutable source prefixes and provenance once; snapshots share those sources instead of copying light arrays or GUI textures. A snapshot owns its matching candidate order and source metadata, so a filter/reorder cannot pair old geometry with new catalogue row indices. Selected dense detail remains responsive. Initial startup waits for its first coarse snapshot instead of running the former blocking fallback.

Structural changes to candidates, coordinates, units or representation filters cancel obsolete jobs, with cooperative checks every 256 rows. Arriving images coalesce into the newest follow-up refresh; they cannot starve the first complete snapshot during sustained loading. Generations prevent cancelled work from publishing. Camera movement and selection do not restart geometry work. Switching to sky/detail views or disabling the galaxy layer pauses pending geometry work while retaining the last usable cache.

Large retired snapshots and cancelled captures are disposed on the worker too. The mailbox permits one queued build and two retired items, with foreground backpressure instead of an unbounded queue. Cache eviction signals cancellation and returns without joining the worker; completed cancelled jobs cannot resurrect an evicted cache. Source reference ownership and memory estimates include the staging data. Replacement visibility includes capture over multiple frames, so updates may lag briefly while the previous complete scene remains interactive.

The 200,000-object refresh benchmark uses independent source allocations, then shares each source between snapshots. On the local Apple M5 Pro:

| Work | Isolated refresh | Concurrent integration run |
|---|---:|---:|
| Geometry preparation, background worker | 74.19 ms | 94.12 ms |
| Largest source-capture slice, foreground | 2.02 ms | 2.03 ms |
| Largest total foreground cache-sync call | 2.64 ms | 2.75 ms |
| Completed-cache publication | 0.004 ms | 0.005 ms |
| Objects retained throughout preparation | 200,000 | 200,000 |

These are cache-work measurements, separate from rendering/GPU time. The input-capture budget is cooperative, not a hard real-time guarantee. The benchmark polls at 1 ms intervals; actual refresh latency depends on the viewer's frame cadence. Raw results are in `performance-lod-background-isolated.json` and `performance-lod-background.json`; the warm render benchmark with asynchronous preparation is in `performance-lod-async.json`.

Deterministic tests hold the worker while the GUI changes coordinates and catalogue order, then check that only the latest structural request publishes. Other checks cover coalesced source arrivals, atomic row/geometry handoff, picking and zoom during refresh, sky-view cancellation, and cache eviction without a GUI-thread join. The 257-image native atlas test validates real external originals before staging a disposable local copy, keeping optional external-drive thumbnail fsync latency outside the timed renderer/refresh assertions. Original bytes, receipt provenance and validation rules remain unchanged.

```sh
cargo test --release --locked --offline -p starmaps-app --bin starmaps-app background_refresh_keeps_200000 -- --ignored --nocapture
```

## Resource limits

`galaxy_image_shape.rs` samples the verified TAN plane directly. Per-pixel RGB and registered positions are preserved. Sampling probability is proportional to `(alpha × JPEG luminance)²`: this reduces the round haze from low-significance background noise without recolouring pixels. It is a display contrast weight, not calibrated photometry or proof of galaxy membership. The original photograph and existing display mask remain unchanged. Pixel jitter stays inside the sampled pixel. Image moments set a conservative line-of-sight Gaussian sigma of `min(0.25 × projected minor-axis sigma, 0.06 × catalogue semi-major radius)`, bounded at ±2.5 sigma. It does not deproject inclination, invent arms or bulges, or use a spheroid for missing classification. Native catalogue centres/radii and supplied or explicitly linked distances are unchanged. No new downloads or generated disk geometry are required. The in-memory geometry rebuilds on launch; persistent thumbnail caches contain only pixels and remain valid.

- Overview: 32 compact samples per verified observation, 16 bytes each (512 bytes per object). Sampling uses the existing 32px display rendition, prepared by the four image workers.
- Full-resolution previews: at most 1,536 samples. Only the selected object requests 24,576 samples, on the existing detail worker. The previous selection drops back to preview detail.
- Detailed point volumes retain a hard limit of 240,000 samples per frame. Tiny galaxies in large overviews use eight-face GPU instances outside that point budget. Smaller collections retain the inexpensive point previews; larger shapes request up to the preview/detail limit.
- The 96-image / 256 MiB detail cache accounts for model memory as well as textures. A model's completed request level is recorded so a sparse/empty source cannot trigger endless refinement.
- Visibility uses projected volume bounds instead of image-plane area, so edge-on orbit does not make a galaxy disappear. Only the displayed prefix is depth-sorted; unresolved objects avoid unnecessary sorting and per-object audit allocations.

## Original measurements and verification

Release-mode CPU projection/mesh measurements on the local Apple M5 Pro, 12 frames per scenario (not whole-frame GPU timings):

| Scenario | Volume CPU time | Historical plane CPU time | Samples drawn |
|---|---:|---:|---:|
| Selected model | 0.56 ms | 0.002 ms | 24,576 |
| 8,000 visible shapes | 3.69 ms | 2.79 ms | 88,568 |
| 200,000 visible shapes, stress case | 53.58 ms | 171.41 ms | 240,000 |

These original measurements predate the eight-face GPU LOD above. They remain in `datasets/galaxy-images/volume-review/performance.json` as the comparison baseline.

Native Metal captures cover UGC02968 (PGC 14563), IC2038 and SGA_ID 2. Each renders 24,576 points with no photograph surface in 3D. `verify_galaxy_volumes.py` independently checks source JPEG hashes/colours, native directions, unchanged centres, continuous nonplanar offsets and CPU recomputation of the GPU screenshot projection. Captured CPU projection/mesh times are about 0.7–0.9 ms per frame. The comparison benchmark reuses the historical plane renderer only inside the ignored test; product 3D views always use volumes.

Validation passed: 80 library tests, 36 application tests, seven focused image/volume checks (including the external-disk checks and benchmark), five Python image tests, and three independently verified native captures. Tests exercise deterministic colour sampling, nonzero depth, four orbit angles including edge-on, point-budget exhaustion, old-selection cache release, original JPEG fidelity, invalid receipt rejection, live atlas refresh, exact approach/return and unknown-distance sky-only behaviour. The HECATE count assertion was scoped to its own catalogue so additional SGA rows do not invalidate the original population check.

```sh
cargo build --release --locked --offline -p starmaps-app
cargo test --release --locked --offline -p starmaps-app --lib --bin starmaps-app
cargo test --release --locked --offline -p starmaps-app --bin starmaps-app galaxy_images -- --include-ignored --nocapture
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -p test_galaxy_images.py -v
# Captures use local verified assets only:
./target/release/starmaps-app --catalogue galaxies --galaxies-catalogue illustrated --inspect-id Photo:14563 --smoke-screenshot datasets/galaxy-images/volume-review/ugc02968-3d.png
./target/release/starmaps-app --catalogue galaxies --galaxies-catalogue illustrated --inspect-id Photo:4611686018427387906 --smoke-screenshot datasets/galaxy-images/volume-review/sga-2-3d.png
.venv/bin/python scripts/verify_galaxy_volumes.py
```

![UGC02968 as a basic photo-coloured 3D volume](../datasets/galaxy-images/volume-review/ugc02968-3d.png)

## Native-window frame-pacing test

The opt-in `--galaxy-stress-report DIR` command opens a native eframe/wgpu window using the production survey-volume `State::draw`, background cache and instanced GPU callback. Its dedicated controls keep unrelated catalogue loading outside the measurement. It performs continuous orbit and sinusoidal zoom for 40 seconds: eight seconds of baseline movement followed by repeated source-geometry refreshes. Each refresh changes 100 source models and rebuilds the entire 200,000-object geometry snapshot. Three seconds of initial warm-up are excluded. Frame intervals cover the preceding UI update, GPU preparation/upload, presentation and event-loop scheduling; they are not a CPU-only rendering timer. Report serialization and the saved framebuffer capture happen after measurement. The test window closes after saving the image. An early close preserves a partial report with `completed: false`.

Only about 15,000 survey photographs are currently downloaded. The 200,000-object fixture therefore uses **real native HECATE centres and distances with explicitly illustrative test light samples** from the Andromeda sampler, rather than claiming 200,000 photo-backed models. The source CSV hash, selected count and 3,434 missing-size fallbacks are recorded in `fixture.json`. Missing sizes use a test-only 0.5 arcmin radius. No catalogue values or original assets are edited, and the fixture never connects to the actual image store or acquisition queue. It exercises independent per-object source allocations, full geometry cache replacement and GPU uploads, but does not measure decoding or storing 200,000 photographs.

The completed local run on Apple M5 Pro / Metal at **2880×1800** passed all ten checks. It recorded 4,798 frame intervals, 15 requested/completed source refreshes, and **200,000 visible shapes in every measured frame**. The test remained inactive and behind other windows, as requested.

| Native frame intervals | Baseline orbit/zoom | Orbit/zoom with refreshes | Cache publication/upload frames |
|---|---:|---:|---:|
| Median | 8.58 ms | 8.35 ms | 8.34 ms |
| p95 | 9.03 ms | 9.06 ms | 9.29 ms |
| p99 | 9.18 ms | 9.24 ms | 9.29 ms |
| Maximum | 9.25 ms | 18.68 ms | 9.29 ms |
| Frames over 33.33 ms | 0 | 0 | 0 |

The largest foreground cache-sync call was **2.67 ms**. During pending rebuilds, the maximum native frame interval was **11.28 ms**; old complete geometry remained visible. A separate, user-closed interactive run retained approximately 27 seconds of measurements with drag/scroll activity and nine completed refreshes: its maximum frame interval was 22.02 ms. Its report is explicitly partial rather than counted as a complete scripted run.

Evidence: [frame-time plot](../datasets/galaxy-images/volume-review/live-stress/current/frame-times.png), [verification summary](../datasets/galaxy-images/volume-review/live-stress/current/verification.json), [raw frames](../datasets/galaxy-images/volume-review/live-stress/current/report.json), [native framebuffer](../datasets/galaxy-images/volume-review/live-stress/current/native-window.png), and [partial interactive report](../datasets/galaxy-images/volume-review/live-stress/partial-interactive/report.json). These are native-window integration measurements of the production rendering/cache path, not a claim that the full catalogue UI has 200,000 downloaded photograph assets loaded.

To repeat without taking focus from the working app:

```sh
python3 scripts/verify_galaxy_live_stress.py datasets/galaxy-images/volume-review/live-stress/current
cargo build --release --locked --offline -p starmaps-app
STARMAPS_STRESS_BACKGROUND=1 ./target/release/starmaps-app --galaxy-stress-report datasets/galaxy-images/volume-review/live-stress/current
python3 scripts/verify_galaxy_live_stress.py --check datasets/galaxy-images/volume-review/live-stress/current
```

The verifier requires a complete run, at least 12 refreshes with matching publications, continuously changing camera/zoom, all 200,000 shapes retained and visible in every measured frame, refresh p95 below 20 ms, no refresh frame over 33.33 ms, no publication frame over 25 ms and no 75 ms frame anywhere in the run. Raw per-frame measurements remain in `report.json`; `verification.json` contains the compact summary and individual check results.

The subsequent [downloaded-galaxy native test](downloaded_galaxy_live_test.md) exercises the real photo-derived HECATE/SGA population, cold/warm LOD transitions, selected detail and source revalidation. It retains 18,579 unique 3D shapes and records a 9.64 ms worst native frame across 102 seconds, with all detail transitions covered during cache refresh.

## Photographic shape fidelity update

The downloaded HECATE and SGA layers start at the photographed Earth viewing angle, rather than a deliberately oblique model angle. Orbit remains available, with the on-screen depth-estimate label and a **Match photograph** control. Sky photographs, original catalogue files and sealed source images are unchanged. The separate prepared 503-galaxy illustrative collection retains its existing sampler.

Tests independently measure the source image axis ratio and angle, compare them with the sampled model and distant proxy, and map individual samples back to their original pixel/RGB. Synthetic round and narrow rotated galaxies cover missing/contradictory morphology, deterministic output, bounded nonzero depth and existing cache/point budgets. The local comparison examples are checked with:

```sh
cargo test --release --locked --offline -p starmaps-app --bin starmaps-app actual_hecate_and_sga_projection_matches_photos -- --ignored --nocapture
```

Results: `datasets/galaxy-images/photo-3d-comparison/shape-fidelity.json`. These are projected-light matches after the existing display mask, not a reconstruction of intrinsic galaxy structure; foreground stars and survey artefacts may remain.

Validation for this update: 51 native application tests passed (14 optional tests ignored), plus the two-example sealed-image fidelity test. Two native Metal captures independently verify 24,576 points, unchanged native centres/distances and a photo-angle camera, with estimated-depth labels visible. The navigation test now waits for asynchronous image-index publication before checking availability. Survey-photo inspection no longer waits for the unrelated prepared collection to load.

- `datasets/galaxy-images/photo-3d-comparison/shape-verification.json`
- `datasets/galaxy-images/photo-3d-comparison/shape-comparison.png` (geometry diagnostic, including a labelled 45° orbit)
- `datasets/galaxy-images/photo-3d-comparison/native-hecate-shape.png`
- `datasets/galaxy-images/photo-3d-comparison/native-sga-shape.png`

Recreate the comparison figure with `.venv/bin/python scripts/plot_galaxy_shape_fidelity.py` after running the sealed-image test. The canonical signed Dock app was refreshed using `scripts/install_macos_app.py --skip-build`; the build receipt is saved beside the captures.

Installed-app limitation observed after this update: the canonical Dock launch remained responsive but its sky-layer worker stalled in the OS `open` call for the optional SGA publication on Samsung_T5. The same file was readable from the shell; no permission dialog was visible. A foreground relaunch was attempted. Both standalone native GPU captures succeeded, so geometry/rendering is verified, but a live SGA comparison could not be left open in the installed app. No OS privacy/security settings, catalogue publications or original photos were changed to work around this.

Resolved in the installed app: after both active Starmaps chats acknowledged a pause of installations and native app control, the canonical app was restarted and left open on SGA PGC1059782 (native ID 45609). The updated point model and original survey photograph are visible side by side at the photographic angle, with estimated depth labelled. The app verified the original JPEG on Samsung_T5 and completed its selected model in 82 ms; SGA metadata loaded from the SHA-256 verified compressed local cache. No original data or OS privacy settings changed. Final runtime evidence: `datasets/performance/dock-sga-access/verification.json` and `gui-final-comparison.jsonl`.
