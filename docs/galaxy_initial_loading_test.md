# Initial galaxy loading and live-arrival test

## Startup fix and completed rerun

The `startup-fixed` rerun **passes every verification check, including the complete startup interval**. It measured 38,282 native frames over 319.5 seconds: **p95 8.74ms, maximum 29.59ms, zero frames over 33.33ms**. All 19,782 initial galaxies and 20 genuinely new arriving sources were prepared from empty application caches, with no source errors. All 20 arrivals were prepared while the initial backlog remained. Initial preparation completed at 289.5 seconds, followed by the measured 30-second tail.

Background launches previously set `Window.active = false` while leaving winit's macOS application-activation behavior enabled. `native_window::background` now disables forced application activation when creating that event loop. It is shared by the cold-load, downloaded-shape and 200,000-object stress windows and screenshot launches. Vsync and swap-chain queue depth retain their existing defaults. The discarded queue-depth and window-animation experiments are not part of this fix.

The test records `NSApplication.isActive` on the main thread: the application remained inactive in **all 38,282 measured updates**. No startup or warm-up frames were removed. The full rerun uses the default release build, with the opt-in renderer tracing feature disabled. Its immutable source snapshot, frozen binary and postflight hashes match; the corresponding workspace sources also matched after the run. The snapshot avoids interference from concurrent source edits while compiling.

| Measured frame set (subsets overlap) | Frames | p95 | Maximum | Over 33.33ms |
| --- | ---: | ---: | ---: | ---: |
| Entire run, including window startup | 38,282 | 8.74ms | 29.59ms | 0 |
| Metadata loading | 477 | 8.85ms | 16.22ms | 0 |
| Initial image/shape loading | 34,190 | 8.74ms | 26.20ms | 0 |
| After new arrivals were discovered | 35,313 | 8.74ms | 17.45ms | 0 |
| Geometry-publication frames | 9,270 | 8.76ms | 26.20ms | 0 |

Both HECATE and SGA targets crossed the 32-, 1,536- and 24,576-sample detail levels during orbit/zoom, with 3,997 and 377 geometry publications respectively during their detail passes. Geometry remained available while caches refreshed. Arrival discovery-to-preparation latency was 7.77s median and 9.93s maximum, including the normal polling cadence. The maximum dense-point count was 27,648 against a 240,000-point budget. Eighteen focused galaxy tests passed against the captured source snapshot.

Results: [verification and checks](../datasets/galaxy-images/volume-review/initial-live/startup-fixed/verification.json), [complete raw frames](../datasets/galaxy-images/volume-review/initial-live/startup-fixed/report.json), [arrival source proofs](../datasets/galaxy-images/volume-review/initial-live/startup-fixed/arrival-verification.json), [native capture](../datasets/galaxy-images/volume-review/initial-live/startup-fixed/native-window.png), [source manifest](../datasets/galaxy-images/volume-review/initial-live/startup-fixed/preflight.json), [postflight audit](../datasets/galaxy-images/volume-review/initial-live/startup-fixed/postflight.json).

![Startup fix and complete cold-load rerun](../datasets/galaxy-images/volume-review/initial-live/startup-fixed/loading-performance.png)

Startup-only exploratory probes and renderer traces are retained under `datasets/galaxy-images/volume-review/startup-35ms/`. These deliberately stop before catalogue loading and are not full benchmark passes. Some exploratory probes exceeded the frame limit; the result above is the first full cold-load run of the final captured configuration. To obtain a short renderer trace, build with `--features startup-trace` and create `NEW_DIR/STOP_TEST` before launching the native cold-load command. The trace is written to `startup-renderer-trace.json` after exit. `integration_cpu_ms` is eframe's previous native-frame CPU measure, including work before `App::update`; it is not the measured update-to-update interval.

OS/driver caches are not flushed. The native capture follows report serialization, so its live frame counter includes the post-test save pause. Use the complete raw frames and summary for the measured interval.

## Previous completed run

The completed `final-v4` run prepared **19,766 initial downloaded galaxies plus 15 genuinely new arrivals** from an empty derivative cache. It ran for **96.4 seconds / 11,561 native frames**, with the window inactive in the background after the Gaia processes exited. Initial preparation finished at 66.4 seconds, followed by the measured 30-second tail. All 19,781 derivatives were misses; no source or detail errors occurred. Sixteen new IDs were discovered in total; one late arrival had not finished preparation at the measurement cutoff. The bounded acquisition batch was stopped when the test ended.

That run's loading and arrival checks passed, but its strict overall check **failed** because one window-startup frame took **35.04ms** at 0.046s, before the metadata worker starts at 0.2s. That frame remains in every overall statistic. It contained no source ingestion or geometry work; its App update took 0.581ms. No frame during metadata loading, image preparation or live arrivals exceeded 33.33ms. The cause of that particular interval is not attributed to a specific OS/driver operation.

| Measured frame set (subsets overlap) | Frames | p95 | Maximum | Over 33.33ms |
| --- | ---: | ---: | ---: | ---: |
| Entire run, including window startup | 11,561 | 8.74ms | 35.04ms | 1 |
| Metadata loading | 924 | 8.65ms | 16.80ms | 0 |
| Initial image/shape loading | 7,020 | 8.78ms | 18.89ms | 0 |
| After new arrivals were discovered | 9,327 | 8.76ms | 16.78ms | 0 |
| Geometry-publication frames | 5,823 | 8.77ms | 18.89ms | 0 |

All 15 prepared arriving IDs were independently checked against the initial inventories, original JPEG hashes and native positions. Eight were prepared while the initial backlog remained; the others were prepared during the tail. Median discovery-to-preparation latency was 4.92s, maximum 7.65s, including normal polling. Both HECATE and SGA targets visited the 32-, 1,536- and 24,576-sample detail levels during orbit/zoom. There were 1,738 HECATE and 52 SGA geometry publications during their detail passes. HECATE dense inspection overlapped initial preparation, and the SGA detail pass overlapped later arrivals. Published geometry stayed available throughout refreshes. The maximum dense-point count was 27,648 against the 240,000-point budget.

The largest measured App update was 5.21ms; index publication 0.51ms; image ingestion 2.63ms; geometry capture/publication 2.16ms; GPU callback host work 0.95ms. This cold-load test uses the actual locally downloaded population, rather than fabricating 200,000 observations. The separate 200,000-instance GPU correctness check and earlier population stress tests cover that larger geometry case. OS/driver caches were not flushed and were warm from earlier runs; the elapsed preparation time is not a cold-disk throughput claim. All derivatives, decoded models, atlases and geometry caches started empty.

Results: [verification and checks](../datasets/galaxy-images/volume-review/initial-live/final-v4/verification.json), [complete raw frames](../datasets/galaxy-images/volume-review/initial-live/final-v4/report.json), [arrival source proofs](../datasets/galaxy-images/volume-review/initial-live/final-v4/arrival-verification.json), [native capture](../datasets/galaxy-images/volume-review/initial-live/final-v4/native-window.png), [frozen-binary/source checksums](../datasets/galaxy-images/volume-review/initial-live/final-v4/preflight.json), [postflight source audit](../datasets/galaxy-images/volume-review/initial-live/final-v4/postflight.json). All 111 captured Rust sources, shaders and manifests still matched after the run.

The native capture follows report serialization; its live frame counter includes the post-test save pause. Use the complete raw frames and summary above for the measured interval.

![Complete cold loading, including the startup outlier](../datasets/galaxy-images/volume-review/initial-live/final-v4/loading-performance.png)

## Protocol

The native `--galaxy-loading-stress-report NEW_DIR` test starts with empty image, thumbnail-derivative, model, atlas and geometry caches. It uses the real HECATE and SGA stores, the production four-worker thumbnail/shape preparation, the production GUI atlas insertion and the production 3D cache/GPU callbacks. A fresh local derivative directory guarantees cache misses without deleting or changing existing caches. OS filesystem and driver caches are left alone.

Every native start-to-start frame interval is recorded from the first interactive update: no warm-up frames are removed. The first 200ms paint the new window; the metadata worker starts after that first paint, just as a user would enter Galaxies from the existing app. Those window-startup frames remain in the report. The shared catalogue metadata is retained while this image view is active, matching the application's cache-budget policy. Native window/Metal initialization before the first App update is outside this timer.

The window stays inactive and below other windows. Scripted orbit/zoom begins immediately, including while the scene is empty. Once shapes exist, it alternates a wide view with local zoom/detail passes while preparation continues. The normal atlas pages are allocated and uploaded during the measured interval; there is no model-only shortcut or prefilled overview. Full-detail reads and image-index discovery also remain inside the measurement.

A metadata worker watches the real download indexes every five seconds and appends genuinely newly available, 3D-eligible native records. It mirrors the HECATE index into a test-only STOP-protected control directory; the application continues reading its normal SGA index. Existing acquisition jobs and original catalogue/image files are untouched. New arrivals are neither synthetic galaxies nor replays of the initial inventory. Their IDs, discovery/preparation times, original JPEG hashes and native positions are recorded for independent verification.

The run continues until all initial eligible observations have been prepared, at least five real new arrivals have been prepared, and another 30 seconds of live arrivals have been measured. A 20-minute watchdog produces an incomplete report rather than silently passing. Screenshot capture and report serialization follow measurement. Diagnostic cancellation uses a STOP_TEST file read by the background metadata worker, so checking or stopping a test requires no foreground window interaction.

## Loading problems found and changes

The first diagnostic run found recurring stalls at image-index polling: source ingestion was taking fractions of a millisecond, but native frame intervals reached 74–81ms near polling. Index reads, JSON parsing, union of HECATE/SGA IDs and disposal of old index snapshots now run on a worker. The GUI atomically replaces the published inventory and keeps the previous complete inventory if a read fails; cache eviction does not join that worker.

The old initial-loading batch also prevented later arrivals from being scheduled until its entire backlog finished. The initial diagnostic prepared none of 22 new eligible arrivals before interruption. The reusable four-worker queue now accepts newcomers ahead of the remaining initial backlog, retaining the bounded 64-result channel. In the next diagnostic, 35 of 37 arrivals were prepared while the initial backlog was still loading. Independent source checks confirmed those 35 were genuinely new IDs with unchanged original hashes; median discovery-to-preparation latency was 4.58s and maximum 7.59s, including normal polling cadence.

Regression tests cover an unfinished index probe retaining the old snapshot, atomic publication/worker retirement, failed index reads preserving a published inventory, both catalogue namespaces, newcomers bypassing a blocked initial backlog, and cancellation of idle workers without a GUI-thread join. The queue's stop predicate is synchronized with its condition variable to avoid a lost wakeup.

Thumbnail derivatives no longer force a hardware flush for each 4 KiB file. They retain atomic replacement, source binding and payload checksums; missing or corrupt derivatives are rebuilt from validated original images. Original images and receipts are unchanged. Worker image notifications request a repaint after 16ms so result bursts can share a frame. The actual-image regression verifies exact pixels on a cache hit and repair after deliberate derivative corruption. The current focused suite passes 18 tests; the previous disk-dependent corruption/repair, actual HECATE/SGA shape comparisons and native GPU checks also passed separately.

The first octahedron GPU pipeline also moves to a worker: a measured startup callback previously spent 136.60ms initializing it. The paint/prepare callbacks return while compilation is pending and request a repaint on publication; eviction cancels publication without joining the worker. Native GPU checks pass for pending cancellation, real volume readback from multiple angles, detail handoff, camera-only uniform updates, and 200,000 instances. These checks are separate from the native window frame measurements above.

The interrupted `final` diagnostic did **not** meet the smoothness requirement: p95 was 42.03ms, maximum 1,298.63ms, with 4,095 frames over 33.33ms. It prepared 6,778 images in about 743 seconds and was stopped before the initial inventory completed. Its raw timings remain available; they are not a successful cold-load result. The subsequent `final-v2` run uses the revised derivative writes and repaint notifications, a newly empty derivative directory, and a separately frozen release binary. A restarted Gaia render is also allowed to finish before that run begins.

Two further Gaia processes started during `final-v2`; it was stopped and retained as another diagnostic, not used as the final timing. Across 38,835 frames it recorded p95 9.12ms and maximum 1,006.26ms, preparing only 321 cold images with no new arrivals before cancellation. Its app-update maximum was 7.42ms. These measurements do not establish smoothness or completion. The subsequent runners waited for both the Gaia render and distance-cache stages by script name, rechecking after the settling interval so replacing/restarted processes did not prematurely trigger the test.

`final-v3` completed 417.1s / 49,916 frames, preparing 19,746 initial sources and all 20 real arrivals, all while the initial backlog remained. It measured p95 8.67ms, a 27.17ms maximum during initial loading and one 35.24ms window-startup frame. A final audit found that its frozen binary predated concurrent image-shape/proxy changes. That complete older-build result remains available, but `final-v4` repeats the test against the current sources and captures a complete before/after source manifest. The different elapsed times are not an isolated comparison of the shape algorithms; filesystem caches and build revisions differ.

Diagnostic reports are retained under `datasets/galaxy-images/volume-review/initial-live/run-1`, `run-2` and `run-3`. They are explicitly incomplete and are not represented as a successful full cold-load benchmark. A separate full-Gaia Python render began saturating roughly 10–13 CPU cores during diagnosis; its loaded-machine frame spikes remain in the raw reports. The requester chose to wait for that job before the final timing run. The final binary is frozen in a temporary app bundle; its SHA256 and host process list are recorded with the results. No desktop automation or frame-by-frame console writes occur during that final run.

## Repeat

```sh
cargo build --release --locked --offline -p starmaps-app
./target/release/starmaps-app --galaxy-loading-stress-report datasets/galaxy-images/volume-review/initial-live/NEW_RUN
python3 scripts/verify_initial_galaxy_loading.py datasets/galaxy-images/volume-review/initial-live/NEW_RUN
```

To wait for an explicitly selected competing process without changing or stopping it:

```sh
python3 scripts/run_initial_galaxy_loading.py --binary /absolute/path/to/starmaps-app \
  --output datasets/galaxy-images/volume-review/initial-live/NEW_RUN --wait-pid PID
```

For restarted Gaia render/distance-cache stages, use `--wait-gaia` instead of `--wait-pid PID`. The runner observes these jobs without stopping or changing them. After verification, `.venv/bin/python scripts/plot_initial_galaxy_loading.py OUTPUT_DIR` produces a standalone plot of the complete frame record, component timings, loading and genuine arrivals.

If the acquisition supervisors are idle, add `--arrival-attempts 20`. After the first cold derivative appears, `prepare_galaxy_test_arrivals.py` promotes queued, native-distance HECATE records through normal image requests and runs the normal downloader for at most 20 attempts and five minutes. It respects the existing STOP file, exclusive runner lock, storage reserves, source validation and provider cooldown. No original observations or queue outcomes are fabricated. The independent verifier still requires at least five genuinely newly available, validated source IDs prepared while the initial backlog remains; a failed/paused download batch cannot silently pass. The batch log and exit status stay with the native report.

The verifier independently checks real arriving source JPEGs and native positions, completion of the initial set, cold derivative misses, arrival preparation while the old backlog remains, continued geometry availability, movement and detail during preparation, point-budget limits, p95 below 20ms and no native frame over 33.33ms. Every slow frame remains in the raw report, whether the run passes or fails.
