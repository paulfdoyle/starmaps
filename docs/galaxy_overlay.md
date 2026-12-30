# Individual stars with optional density context

Galaxy preview opens in **Stars** with individual stars visible. **Density overlay** is off initially. Enable it for faint context beneath the points; its strength starts at **12%** and is limited to **2–25%**. The star glyphs, native illustrative colours, click selection and distance intervals remain unchanged and render above the layer.

```bash
# Normal startup remains Current:
./target/release/starmaps-app
# Inspect Galaxy stars, with the density overlay initially off:
./target/release/starmaps-app --catalogue galaxy-preview
# Explicitly enable the optional overlay:
./target/release/starmaps-app --catalogue galaxy-preview --density-overlay
# Optional strength or interval spreading:
./target/release/starmaps-app --catalogue galaxy-preview --density-overlay --density-opacity 0.08
./target/release/starmaps-app --catalogue galaxy-preview --density-overlay --overlay-distance-spread
# Coverage is separate:
./target/release/starmaps-app --catalogue galaxy-preview --galaxy-mode coverage
```

The older `--galaxy-mode density` command now means Stars with the faint overlay enabled. It no longer opens a standalone heatmap. The old area-normalized map remains a [diagnostic](galaxy_density.md), explicitly accessed as `--galaxy-mode density-map`.

## Rendering and data

The overlay uses **exactly the star camera's perspective**, target, viewport and near clipping. Toggling it changes neither the camera nor the star viewport. It remains optional while a new view calculates; points continue rendering during camera movement and verified updates. Orbit rings and automatic coverage thumbnails do not cover the stars.

Every verified drawable model record contributes its original stratum `N/k` weight to a screen-space raster, independently of the point budget or per-pair display cap. Unknown/invalid-distance records remain held, with their original measurements and weights preserved. The dense nearby core is not given model-sample weights. There is no new catalogue activation or source mutation.

This layer shows **relative projected weighted density**, not sources per kpc²: perspective has a depth-dependent apparent area. Its intensity cannot be interpreted as physical surface density or compared quantitatively across zoom levels. The original source units, distances and weights remain intact. Coverage and selection limitations still apply.

The raster has 192 horizontal bins and aspect-dependent height, 48–256. The display kernel conserves the visible projected weight and uses the existing finite 0.85-cell Gaussian for low-frequency context. A muted asinh colour scale and bounded alpha keep points dominant. The primary projection, point positions and brightness are never smoothed or rescaled by density.

The default overlay uses **median positions**. **Density options → Spread distance intervals in overlay** optionally uses the same labelled central p16–p84 illustration as the diagnostic map. **Show distance uncertainties** continues drawing the original intervals on the individual stars, and selecting a point retains its inspector. No full posterior or density confidence interval is inferred.

## Coverage and defaults

**Coverage** opens the separate verified-column map; **Download progress…** opens the exact 192-cell × nine-distance-range checkpoint grid. Neither replaces stars with density or adds hatching to the main star view. Returning to Stars restores the optional density preference.

Both stars and the optional context rebuild from verified checkpoints automatically. An invalid update retains the previous verified data and selection/camera settings. Calculations use immutable references and create no native files or saved snapshot copies. Gaia continues independently under the persisted budget, including the **10 GiB common free-space floor** and extra allowance for concurrent writers. **Current remains the startup default.**

## Verification

```bash
cargo test --locked --offline --workspace
./.venv/bin/python scripts/verify_galaxy_overlay.py
./.venv/bin/python scripts/verify_galaxy_autorefresh.py --overlay
```

The independent verifier pins native evidence using temporary symlinks under `datasets/`. It recomputes median and interval-spread perspective histograms from native measurements with NumPy/Astropy, verifies screen glyphs against Astropy, and compares overlay-on/off face-on and edge-on frames. It checks unchanged viewport, glyph coordinates, colours, membership, visible point counts and undimmed point pixels. It also checks the old density-command alias, separate coverage and Current startup/protected hashes. Headless regression tests verify the opt-in default, unchanged IDs and opacity bounds. The refresh fixture verifies growth, rejected-update retention, recovery and matching star/context source fingerprints without native/cache writes.

[Verification report](../data/processed/galaxy_preview_verification/star-overlay/report.json) · [Stars](../data/processed/galaxy_preview_verification/star-overlay/stars.png) · [Optional overlay](../data/processed/galaxy_preview_verification/star-overlay/overlay.png) · [Refresh report](../data/processed/galaxy_preview_verification/autorefresh-overlay/report.json).

The star-first implementation passed **203 Python tests and 38 Rust tests**. Independent GPU checks pinned 12,960 native records, preserved all checked glyph positions/colours and viewport dimensions on overlay toggles, and matched projected N/k bins against Astropy/NumPy. The same Gaia worker continued to 13,216 verified records during the check, with about 194.2 GiB free. [Implementation and running-process check](../data/processed/galaxy_preview_verification/star-overlay/implementation-check.json).
