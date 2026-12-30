# Orthographic density diagnostics

The main viewer now uses [individual stars with an optional faint density overlay](galaxy_overlay.md). This page describes the retained orthographic diagnostic, explicitly opened with `--galaxy-mode density-map`. The older `--galaxy-mode density` command now selects Stars plus the optional overlay. Current remains the normal startup catalogue. The downloader runs independently and keeps the configured 10 GiB common free-space floor, with additional reserve for concurrent writers.

```bash
./target/release/starmaps-app --catalogue galaxy-preview --galaxy-mode density-map
# Compare median positions without spreading their intervals:
./target/release/starmaps-app --catalogue galaxy-preview --galaxy-mode density-map --density-median
# See the effect of distance intervals, coverage, or look edge-on:
./target/release/starmaps-app --catalogue galaxy-preview --galaxy-mode uncertainty
./target/release/starmaps-app --catalogue galaxy-preview --galaxy-mode coverage
./target/release/starmaps-app --catalogue galaxy-preview --galaxy-mode density-map --galaxy-edge-on
```

The full map is a diagnostic CLI option; it is not the primary Stars view. Drag/arrows rotate the projection about the Galactic-centre reference, wheel changes its physical scale, and Face-on/Edge-on choose Galactic orientations. Hover for both density estimates, distance sensitivity and approximate verified coverage. **Download progress…** retains the exact 192-cell × nine-distance-range checkpoint grid.

## Population estimate and units

Each acquired record keeps its native stratum population `N`, acquired sample count `k`, and weight `N/k`. A map bin contains the sum of those weights divided by its physical area in **kpc²**. This is a Horvitz–Thompson estimate for the selected catalogue population within the verified strata. It does not estimate all stars hidden by extinction, Gaia/AP selection, or the absence of a published model distance.

Density uses **all acquired model records**, independently of the point-view cap, star budget, magnitudes, or brightness controls. The optional nearby core contributes no density weight; the original model measurements remain the density input even for overlapping IDs. Native inputs are never modified.

Records held for missing/invalid distance intervals retain their original measurements and weights. Their unplaced count and weight are reported separately; the remaining weights are not rescaled. Source flags remain preserved. A placed model estimate is not precision-core approval.

The map uses an **orthographic physical projection**, so each raster cell has a defined area rather than a perspective-dependent apparent size. The column extends **±30 kpc** along the viewing normal about the orbit target by default; `--density-depth PC` and **Column half-depth pc** change that bound from 1 to 100 kpc. Face-on integrates along Galactic Z, edge-on along Galactic Y. Zoom changes the mapped area, while rotating changes the viewing column. Objects outside the map/column are excluded from the visible sum and remain in the native catalogue.

There are 128 horizontal native bins, with 32–192 vertical bins following the viewport aspect. Those original weights, areas, sums and arrays are unchanged and available in audit/capture JSON and hover inspection.

The revised presentation removes diagonal hatching and orbit rings. A small coverage overview sits outside the main field of interest; **Coverage** opens it at full size. The sidebar hides star-only settings while showing a map, and detailed acquisition statistics are collapsed initially.

**Soft density display** is enabled initially. It applies a finite Gaussian kernel (sigma 0.85 native cells, radius three) to the displayed median and interval-spread weights. Each source bin's kernel is normalized over supported destinations, conserving total visible weight. Unsupported gaps remain empty. Support is the union of verified column probes and bins already containing a native median/interval contribution. This is presentation smoothing, not additional stars or improved distance accuracy. Disable the checkbox or use `--density-raw` for the original bins.

Within that support, four-times supersampling interpolates the displayed field, keeping unsupported target bins at zero. The muted blue-to-amber palette uses an asinh stretch with factor 300. Its display cap is the positive-bin 99.9th percentile divided by **Exposure** (0.25–4; default 1). Values above the cap share the brightest colour and retain their exact numeric values. The legend marks the cap with ≥; it rescales with data/view/exposure. The scale bar reports physical distance. Smoothed bin arrays, support, cap and appearance settings are recorded separately under `presentation` in capture JSON.

## Distance uncertainty

**Spread native p16–p84 intervals** is enabled initially. Each valid record's original weight is split equally across 17 midpoint samples spanning its published central interval, with piecewise linear interpolation in log-distance through p16, median and p84. The direction is unchanged. This illustrates radial distance uncertainty and conserves each record's total contribution before viewport/column clipping.

Only three distance quantiles are available to this viewer. The spread is an **illustration inside the central interval**, not a recovered posterior; unavailable tails are not invented. Uncheck the control to use median positions. Native medians and bounds remain unchanged.

**Distance effect** compares the displayed median and interval-spread maps per bin (both use the same presentation kernel when enabled):

`abs(spread_weight − median_weight) / (spread_weight + median_weight)`

Empty/empty bins have value zero. The subdued blue-to-rose scale runs from 0 to 100%; weak contributions are dimmed. Original bin sensitivity remains available on hover. This measures relative map change under the interval illustration; it is **not a density confidence interval**, a sampling error, or evidence that a feature is physically real. The [sampling review](galaxy_sampling_review.md) explains the remaining distance-model and selection limitations.

## Coverage gaps

For each raster cell, 128 equally spaced midpoint probes traverse its viewing column. Their ICRS directions map to nested HEALPix level 2; their Sun-relative distance maps to the native nine shells. A probe is accounted for only if that pair exists in the **same fully verified checkpoint as the density data**. Verified earlier eight-record samples count as accounted, even while awaiting extension to the larger target. Verified-empty pairs also count as accounted.

The coverage overview and **Coverage** mode use a separate monochrome scale: dark means no accounted probes, intermediate values mean partial verified column length, and the lightest value means every eligible probe is accounted for. Outside the selected native distance range, there is no supported column estimate. There is no hatching across the density image.

A zero density can still reflect sparse sampling or held measurements; use the coverage view and native population inventory before drawing an empty-population conclusion.

Hover percentages describe **approximate geometric column-length coverage**. They are not percentages of stars downloaded or survey completeness. Thin shells and boundaries can be missed by midpoint probes; the raster and depth resolution limit the mask. No division by this coverage fraction is applied. Unsupported display gaps stay empty, and missing acquisition is not treated as zero population. Interval contributions can extend into a column with no accounted probes without making it observed.

## Refresh, storage and verification

Calculations run on a background Rust thread using an immutable reference to the verified catalogue. View changes coalesce; outdated results are discarded. New verified acquisition versions automatically rebuild both density and coverage. Failed imports retain the previous verified catalogue. Density creates **no disk caches or native copies**; it uses bounded in-memory rasters and a GPU texture. Explicit captures/audits write only when requested. Existing snapshot/acquisition disk guards remain active.

```bash
cargo test --locked --offline --workspace
./.venv/bin/python -m pip install -r requirements-catalog.txt
./.venv/bin/python scripts/verify_galaxy_density.py
./.venv/bin/python scripts/verify_galaxy_autorefresh.py --density
```

Rust tests cover area/projection units, shell boundaries, weight conservation under interval spreading and sample enrichment, held-weight preservation, and verified-empty versus unobserved columns. The independent Python verifier pins a checkpoint with temporary symlinks under `datasets/`, reads native Parquet, and recomputes median/spread histograms with NumPy and Astropy Galactic coordinates. Its independent presentation check also verifies kernel weight conservation and unfilled unsupported gaps. Its coverage calculation uses the separate [Astropy HEALPix implementation](https://docs.astropy.org/projects/astropy-healpix/en/stable/index.html). It checks all source-ID cells and all map coverage values.

The GPU verifier checks face-on, median-only, edge-on, distance-effect, raw-bin and coverage frames, with a star budget of one to prove density uses the full acquired sample. It compares raster colours at thousands of pixels, allowing separately overlaid guide lines. The isolated auto-refresh fixture grows from two to four records, rejects a corrupt update while retaining the old view, then verifies recovery, density fingerprint, coverage, selection and camera preservation with zero native/cache writes. Current's default and protected source hashes are checked.

[Verification report](../data/processed/galaxy_preview_verification/density/report.json) · [Density capture](../data/processed/galaxy_preview_verification/density/density-face.png) · [Sensitivity capture](../data/processed/galaxy_preview_verification/density/distance-sensitivity.png) · [Auto-refresh evidence](../data/processed/galaxy_preview_verification/autorefresh-density/report.json) · [Format contract](../schemas/galaxy-density-v1.json).

## Verified implementation checkpoint

The full suite passed **202 Python tests and 35 Rust tests**. Seven importer integration tests also passed after cache-geometry validation was added. The four GPU/reference cases pinned **10,144 acquired model records** and deliberately used a one-star scene budget: all records still contributed to density. Every histogram/coverage bin matched the independent calculations within numerical tolerance; 2,624 sampled pixels per frame passed the colour check with guide-overlay allowance.

The live downloader remained the same process throughout implementation and advanced from **9,376 to 10,400 verified records**. The opened app uses live Density mode with automatic refresh. At the final recorded check there were **173/192 sky cells**, all nine distance ranges, **184/1,728 pairs with samples**, and **36 pairs at the 256-record target**. About **194.4 GiB** remained free. These are dated checkpoints, separate from the pinned verification sample. [Implementation and running-process check](../data/processed/galaxy_preview_verification/density/implementation-check.json).

## Visual revision

The revised renderer removes full-field diagonal hatching, orbit rings and oversized annotations. It uses a muted asinh colour scale, optional conservative display smoothing, exposure control, a compact legend/scale bar, and a registered coverage overview. **Coverage** opens the footprint separately. Raw numerical maps, native weights, units and distance intervals remain unchanged. The sidebar no longer shows irrelevant star-drawing controls in map modes.

The revision passed **202 Python tests and 37 Rust tests**. Six native GPU cases (face-on, median-only, edge-on, distance effect, raw display, coverage) pinned **11,936** model records. Independent calculations verify the original maps, the presentation kernel's conserved weight and empty unsupported gaps, and all original coverage bins. Of 2,368 sampled pixels per frame, 2,366 matched the expected raster colours; separate reference-marker overlays are allowed. The automatic refresh/rejection-recovery test also passed with zero native/cache writes. [Revision check](../data/processed/galaxy_preview_verification/density/redesign-check.json).

[Previous appearance](../data/processed/galaxy_preview_verification/density/density-before-redesign.png) · [Revised appearance](../data/processed/galaxy_preview_verification/density/density-face.png).
