# Downloaded galaxy detail-transition test

The completed run passed on Apple M5 Pro / Metal at **2880×1800**, with the test window inactive and behind other windows. It validated **18,745 actual downloaded 3D-eligible observations**, with zero source errors or empty models, then retained **18,579 shapes** after normal duplicate suppression throughout 102 seconds of timed movement.

| Native frame timing | Median | p95 | Maximum |
|---|---:|---:|---:|
| All 12,240 frames | 8.30 ms | 9.15 ms | 9.64 ms |
| 55 detail/selection transition frames | 8.20 ms | 9.01 ms | 9.23 ms |
| 742 frames with a pending cache update | 8.36 ms | 9.10 ms | 9.53 ms |
| 463 cache-publication/upload frames | 8.29 ms | 9.16 ms | 9.50 ms |

No measured frame exceeded 16.67 ms. The run completed 102 source-revalidation batches while zooming and rebuilding the full geometry cache. Two HECATE targets (PGC 14563 / UGC02968 and PGC 2) and two SGA targets (SGA_ID 2 and 24) each traversed all four detail levels twice. Every target stayed drawable; native centres stayed exact, and deselection reduced dense models back to the preview limit. All 55 transition frames coincided with pending refresh work and picked the target correctly.

Selected-detail loading took **16–309 ms**, depending on source and cache warmth, while the preceding geometry remained interactive. This is asynchronous quality-arrival latency, distinct from frame duration. Initial validation/preparation of the entire external-drive inventory took **505 seconds** and is separately recorded, rather than included in the 102-second motion benchmark. Ten subsequent native framebuffer captures passed independent source hash, colour, geometry and native-coordinate checks.

The first verifier assumed every click at the camera-focus point must pick the focus object. Five of 11,520 detail-motion frames instead picked another galaxy. Independent reconstruction from the original native coordinates, angular sizes and exact camera pose showed **overlapping current hit boxes in all five cases**, consistent with the existing picker’s smaller-box preference. None occurred at a detail boundary. The verifier retains the five raw mismatches and numerical overlap proofs and separately requires correct target picking at every transition. No product picking policy was changed to satisfy this test.

Evidence: [verification summary](../datasets/galaxy-images/volume-review/downloaded-live/current/verification.json), [frame-time/detail plot](../datasets/galaxy-images/volume-review/downloaded-live/current/frame-times-and-detail.png), [raw frames and capture audits](../datasets/galaxy-images/volume-review/downloaded-live/current/report.json), [HECATE selected-detail framebuffer](../datasets/galaxy-images/volume-review/downloaded-live/current/transition-3.png), [SGA selected-detail framebuffer](../datasets/galaxy-images/volume-review/downloaded-live/current/transition-8.png). Twelve focused automated rendering/cache checks also passed; optional external/GPU benchmarks were not repeated during native frame measurements.

This opt-in native-window integration test uses the real downloaded HECATE and SGA observations, the production overview sampler, the production `State::draw` volume renderer, the versioned background geometry cache, and the normal full-resolution detail loader. The window is always inactive and behind other windows. It saves ten native framebuffer captures and a frame-by-frame report, then closes itself.

The initial downloaded-ID lists are frozen so ongoing acquisition does not change the test population. Objects need their existing native or explicitly linked distance and native angular size to enter the 3D test. Unknown-distance SGA photographs remain excluded; no replacement distances or procedural source light are introduced. Normal linked-SGA/HECATE duplicate suppression stays active.

Four preparation workers validate sealed original JPEG hashes, identity and registration, then run the same masking, 32px resampling and 32-sample model preparation as the product overview. Disposable thumbnail derivatives are stored inside the test output directory, avoiding optional derivative writes to the external drive. Sky-view texture atlas pages are not allocated for this 3D test. This preparation and the first three seconds after geometry publication are outside the timed interval. The test records the eligible count, successful validations, empty sources and errors in `inventory.json`.

After six seconds of full-population overview orbit, four distinct native targets (two HECATE and two SGA) each receive two 12-second passes. Every pass zooms from 6 to 256 logical pixels and back, crossing 14px coarse/point and 32px preview transitions in both directions. It then selects the object to request 24,576-point detail and deselects it to check return to coarse geometry and release of the dense model. First-time preview and selected-detail reads, decodes, model preparation, texture upload and GPU geometry replacement remain inside the measured interval. The second pass exercises resident preview geometry and warmed source/file caches. Selected 24,576-sample models are rebuilt after deselection, as required by the product’s bounded-memory policy.

The test continuously revalidates the target observations on a source worker and republishes their unchanged photo-derived models. Threshold and selection crossings also republish an immutable source and invalidate the complete geometry snapshot, so transition frames overlap production cache refreshes. Source RGB, original image hashes, catalogue positions and angular sizes stay unchanged. These are explicit refresh triggers, not new astronomical observations.

`report.json` records native start-to-start frame intervals, source revalidation batches, published counts, cache generations/publications, requested diameter, actual representation/sample count, target visibility, native-centre error, picking, and detailed-point totals. Screenshot capture and report serialization follow the timed sequence. An interrupted window saves a report marked incomplete.

The independent Python verifier checks the original JPEG hashes, native positions/distances, real selected-detail pixel colours, 3D coarse axes and captured world offsets. It also checks each target reaches coarse geometry, 32-point intermediate detail, 1,536-point preview and 24,576-point selected detail, remains drawable/pickable, and drops its dense model after deselection. Performance checks include p95 below 20ms and no frame over 33.33ms; raw spikes remain in the report even if a check fails.

```sh
cargo build --release --locked --offline -p starmaps-app
./target/release/starmaps-app --galaxy-downloaded-stress-report datasets/galaxy-images/volume-review/downloaded-live/current
.venv/bin/python scripts/verify_downloaded_galaxy_live.py datasets/galaxy-images/volume-review/downloaded-live/current
```

This tests the production 3D renderer/cache/detail-loading path in a dedicated native test panel. It does not duplicate downloaded galaxies to reach 200,000 or claim a full catalogue-UI memory benchmark. The separate 200,000-object stress fixture remains documented in [Galaxy 3D shape review](galaxy_3d_shape_review.md).
