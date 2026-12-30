# Full GLADE+ performance

The full GLADE catalogue now defaults to **Density overview · count every galaxy**
under **Appearance & method legend**. All native records remain loaded and
searchable. Every eligible in-view centre contributes once to a screen-pixel
count, separated into the existing five distance-method colour categories.
Brightness uses a logarithmic count scale. This is a projected density display,
not random sampling or a new estimate of physical galaxy shapes.

Rotate, pan, zoom and click as before. Click selection searches the actual
uploaded positions on a worker; rapid clicks coalesce to the latest request and
results from a replaced catalogue/filter are discarded. The ordinary source,
object-type, distance and quality filters keep their existing meanings. The
selected object still shows native identifiers, coordinates and measurements.

The overview is recomputed when the camera, viewport or eligible input changes;
unchanged views reuse their GPU counts. Idle redraws are reduced to once a second,
with input/arrow-key activity and pending work repainting as needed. The density
grid follows logical viewport pixels up to 2048 per axis. Colours are the same
method palette as individual markers, combined by counts where galaxies overlap.

Turning density off offers one-device-pixel markers and the original larger
circular markers. Both submit every eligible record; at the entire-catalogue
scale, tens of millions of overlapping individual markers can be very slow.
HECATE and NED retain their circular-marker defaults. Registered HECATE photos
continue to replace their exact centre markers while visible.

## Loading and memory

The newer [system performance review](system_performance.md) describes the
compact 48-byte all-record index and bounded on-demand GLADE details. The GPU
measurements below predate that additional memory improvement.

Short native identifiers/names/aliases are now stored inline without a heap
allocation; long strings remain complete, with exact UTF-8 bytes. Column readers
are bound once per Arrow batch. A compact bitmap verifies dense native row
locators, with an exact sparse fallback; duplicate checks, source hashes, schemas,
units and native field values remain enforced. Selection avoids evaluating the
same metadata/search predicates twice. No source catalogue or original image is
modified or replaced.

## Earlier GPU-density measurements on this Mac

The native before/after runs loaded **23,181,758 records**, with **22,431,348**
galaxy-class matches and **21,884,622** distance-map centres. The same **546,726**
matched records remained held from that projection. The before/after counts and
filters match exactly.

- The original circular-marker build captured the scene but then timed out
  waiting for GPU submission completion and exited unsuccessfully.
- The new native density build completed and exited normally.
- Measured process peak footprint fell from **10.99 GB to 8.68 GB**. This still
  loads a large catalogue and has substantial memory cost.
- The isolated Metal GPU benchmark measured **3.89 ms** median for density
  recomputation plus display, versus **291.63 ms** for full one-pixel individual
  markers, using the same fitted full-catalogue positions and viewport.
- GPU read-back independently counted **21,884,622** contributions exactly once
  in the fitted view. A separate small GPU test checks every method/pixel against
  CPU projection in sky and distance modes, hidden/out-of-view points, and cache
  reuse.

GPU timings include submission/fence wall time, but exclude loading, UI work and
display vsync. They are not an end-to-end app FPS claim. The timed native runs
had different cache warmth, so their total startup times are recorded as
observations rather than a controlled startup speedup.

Evidence is in `datasets/performance/glade/`: `before/after.png`, their JSON
sidecars and logs, `gpu-benchmark.json`, and the combined `report.json`.

## Reproduce the optional GPU benchmark

```sh
.venv/bin/python scripts/prepare_glade_gpu_benchmark.py
cargo test --release -p starmaps-app --bin starmaps-app full_glade_gpu_benchmark -- --ignored --nocapture
cargo test --release -p starmaps-app --bin starmaps-app density_counts_match_reference_pixels_and_cache -- --ignored
```

The preparation writes an approximately 350-MB temporary `gpu-input.bin` beside
the reports. It can be deleted after benchmarking; it is not catalogue data.
Full-overview circular-marker benchmarking is deliberately opt-in through
`STARMAPS_BENCH_FULL_QUADS=1`, because the original path can stall the driver.

Normal checks include the lossless short/long UTF-8 tests, dense/sparse locator
checks, uploaded-position picking and asynchronous selection/coalescing tests.
