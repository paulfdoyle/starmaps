# Full, unthinned Gaia model-position render

This one-off diagnostic reads every native record contributing to the verified Rust importer's eligible model-position parent. It renders **all 975,641,818 eligible Gaia sources**, using the same acceptance rules as that pinned generation. It does not use either viewer sample, spatial voxels, random-index caps, expansion weights, a 30-kpc selection sphere, or an imposed disc-height limit.

Each accepted record contributes **one integer count per full-extent projection**. Coincident projected stars accumulate in the same pixel; they are not discarded. These are count maps, not an interactive billion-glyph display or a luminosity simulation. Colours encode actual source counts on a logarithmic scale. No smoothing, fitted arms, interpolated gaps or artificial coordinates are used.

## Completed render

The [verified full-population render and assessment](../data/processed/galaxy_preview_verification/full-unthinned-20261225T172657Z/assessment.md) counted **975,641,818** eligible sources in **both** full-extent frames, with none outside. About **77.97%** are within 5 kpc of the Sun and **82.99%** within 1 kpc of the plane. The complete model-position distribution remains Sun-centred and does not demonstrate a global spiral pattern. The circular extent persists without viewer thinning; the native median-distance field ends near 100 kpc.

## Run

```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 ./.venv/bin/python -u \
  scripts/render_full_gaia.py \
  --output data/processed/galaxy_preview_verification/full-unthinned-NEW
```

The output directory must be new. The script pins one complete importer generation and resolves only its explicitly recorded native files. The expected parent contains **2,000,033,276 main-source rows** and **999,939,280 AP rows**; AP measurements overlap the main source identities and are not extra stars. The scan reads about **332 GiB of existing local projections** and makes no downloads.

The run publishes progress every twenty native regions in `progress.json`. It reads one region at a time and projects accepted rows in batches of at most 262,144. The largest pinned region contains about 3.9 million source rows. It writes count arrays and plots rather than another billion-row XYZ catalogue. A live **20-GiB working reserve** is checked before each region and projection batch, protecting the requested **10-GiB physical minimum**. Current's source registry and original catalogue bytes are checked before/after; their default remains unchanged.

## Selection and coordinates

The eligibility and ordered hold accounting independently reproduce `archive::region` in the Rust importer:

1. Native finite stellar probability ≥0.9. Native float32 probabilities are promoted to float64 before applying the existing Rust threshold.
2. Exact source/AP identity match using sorted int64 IDs; native distances and their null states must agree.
3. Finite positive native GSP-Phot median distance.
4. Finite ICRS RA in [0,360) degrees and Dec in [−90,90] degrees.
5. Finite positive ordered native distance percentiles: lower ≤ median ≤ upper.
6. Native reference epoch 2017.5 for selected positions.

There are no extra parallax, interval-width, temperature, radius or height cuts. Measurements remain in their native files. Unknown or invalid distances do not acquire a position. The rotation uses an independent Astropy-derived ICRS-to-Galactic basis and the existing GC-guide convention: Sun=(−8.2,0,0) kpc, guide=(0,0,0), without a new Solar-height correction.

## Frames and verification

- **Full face-on / edge-on:** common square bounds are rounded outward from the pinned parent's maximum GC distance. For this generation the bounds are **±110 kpc**, at **200-pc pixels**. Every eligible record must appear exactly once in **each** full map; any lost/out-of-frame record fails verification.
- **Central face-on / edge-on:** **±30 kpc** at **50-pc pixels**, using the same full population. Only the displayed 2D frame is cropped; no 3D sphere or height cut is applied. Counts inside and outside each frame are labelled separately. The projection integrates the entire unplotted coordinate.

Every native Parquet file is rehashed and checked for expected size, row count, units, strict unique sorted IDs and original ID bounds. Global file-range disjointness rules out duplicate native IDs. The scan must reproduce the exact importer total, every hold category, source/AP join accounting, all 192 source sky-cell counts and all GC radial-band parent counts. Sampled coordinate conversions are checked against direct Astropy calculations. Integer map sums prove full-frame accounting.

```bash
./.venv/bin/python -m unittest discover -s tests -p test_gaia_feasibility.py -v
./.venv/bin/python -m unittest discover -s tests -p test_full_gaia_render.py -v
```

These tests cover half-open map bounds, chunked versus single-pass maps, exact large-ID matching, native hold priority, absent AP measurements, null-versus-NaN conflicts and float32 threshold promotion. Their artificial unit-test inputs never enter scientific render outputs.

Outputs:

- `importer-generation.json`: pinned original importer metadata.
- `inputs.json`: explicit native files, checksums, receipts and expected parent counters.
- `progress.json`: scan progress and free-space checks.
- `report.json`: completed record accounting, geometry, frame totals and limitations.
- `count-maps.npz`: four integer arrays containing the actual counts.
- `all-eligible-face-edge.png`: full-extent pair.
- `central-face-edge.png`: closer pair from the same complete population.
- `verification.json`: full-frame sums, exact cross-resolution consistency, protected-input checks and output hashes.

Regenerate the plots from the saved verified arrays without rescanning:

```bash
./.venv/bin/python scripts/render_full_gaia.py --plot-only \
  --output data/processed/galaxy_preview_verification/full-unthinned-EXISTING

# Verify saved maps and Current without another full archive read:
./.venv/bin/python scripts/render_full_gaia.py --verify-only \
  --output data/processed/galaxy_preview_verification/full-unthinned-EXISTING
```

This diagnostic reveals the **observed Gaia/model-distance distribution**. It does not correct extinction, the survey selection function, missing classifications, unresolved sources or model-distance biases. A successful count and coordinate check establishes completeness and numerical correctness of this render, not the physical accuracy of every distance or a validated reconstruction of spiral arms.
