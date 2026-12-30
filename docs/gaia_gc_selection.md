# Galactic-centre selection and the Sun-centred pattern

Galaxy exploration now selects positions around the **Galactic centre (GC)**. This is separate from changing the camera target. **Current remains normal startup default.** The full scientific archive is retained; selecting a volume never deletes records or changes their measurements.

## The two main choices

| Viewer choice | What it preserves | How to interpret it |
| --- | --- | --- |
| **GC-centred spatial sample** (Galaxy default) | Existing verified GC voxel prefixes, with finer central spacing | Explore positions across spatial cells. Dense-looking areas partly reflect detail allocation; raw point density is not physical stellar density. |
| **Observed Gaia counts** | Existing global native random-index prefix | Compare the distribution of the observed, classified, usable-model-distance parent. Nearby stars remain strongly overrepresented relative to the physical Galaxy. |

Both use actual Gaia records only. The original Sun-centred equal-quota sky/distance sample is under **Advanced sampling diagnostics**. It is an acquisition diagnostic, not the default galaxy representation. The distinct top-level **Gaia · bright / nearby** catalogue still supports the Sun sky; **Gaia · galaxy** is the archive-based external view.

## Explicit GC volume

- Default selection: **3D distance from GC ≤30 kpc**. This is an editable analysis boundary, not a measured Galactic edge. It can be disabled.
- Optional **height |z|** selection starts **off**. No thin disc is imposed.
- Use the project's existing guide convention: rotate Sun-centred ICRS positions to Galactic axes and subtract 8,200 pc on x. Sun=(−8.2,0,0) kpc; GC guide=(0,0,0). This does not introduce a new Solar-height or tilted-frame correction.
- Apply GC volume, type/host and optional quality cuts to retained verified records **before the draw limit**. Selection uses the native model median; retained distance percentiles may straddle the boundary.
- Camera zoom, pan and orientation do not alter membership. Camera near-plane/rectangular viewport projection can change which selected stars appear on screen.
- **GC sector occupancy** counts the selected retained records in twelve 30° azimuth sectors and GC distance bands. Occupied sectors are not evidence of complete coverage or uniform survey sensitivity.

**Structure analysis** uses the same selected retained model records before the draw limit. It shows unsmoothed face-on/edge-on record counts alongside sums of their original survey weights. Weights remain unchanged and are not recalibrated for subsets, extinction, missing observations or distance bias. The full-parent density overlay is disabled while selection cuts are active, to avoid mixing two populations.

```bash
# Normal startup remains Current:
./target/release/starmaps-app

# GC-based galaxy exploration, 30-kpc radius, no height/quality cut:
./target/release/starmaps-app --catalogue galaxy-preview

# Inspect the innermost 1 kpc using the same verified positions:
./target/release/starmaps-app --catalogue galaxy-preview --gc-radius-kpc 1 --view-scale 3000

# Observed-count comparison with an explicit optional height restriction:
./target/release/starmaps-app --catalogue galaxy-preview \
  --archive-sampling population --gc-radius-kpc 30 --gc-half-height-kpc 1

# Full retained extent, without the 30-kpc analysis boundary:
./target/release/starmaps-app --catalogue galaxy-preview --gc-radius-kpc all
```

## Why the Sun was prominent

There were different selections with different purposes:

1. The original sky-cell/distance quotas were centred on the Sun. Similar numbers in differently sized heliocentric shells distort apparent point density.
2. The observed-count cache preserves the observed Gaia/model-distance population. The [full-archive audit](gaia_galaxy_feasibility.md) already showed its strong nearby concentration even without a viewer draw cap. Changing the origin cannot fix the survey's selection function.
3. Parallax-SNR cuts favour nearby measurements. Narrow formal model intervals also do not guarantee accurate distances; see the [ESA GSP-Phot documentation](https://gea.esac.esa.int/archive/documentation/GDR4/Data_analysis/chap_cu8par/sec_cu8par_apsis/ssec_cu8par_apsis_gspphot.html).
4. The separate [young-star tracer pipeline](gaia_young_stars.md) deliberately selects nearby candidates within **5 kpc of the Sun**, with height and parallax-consistency cuts. Its **226,807** nearby candidates cannot map the far side of the Galaxy. That standalone layer has not been silently substituted into the Rust galaxy viewer.

A local selection-ablation review found **309,424** OB candidates when removing the young pipeline's heliocentric-volume and height restrictions while keeping its other cuts. Removing parallax precision/consistency restrictions as well gave **385,159**, including uncertain model-only distances. These are exploratory counts, not newly verified arm tracers or an activated selection. A GC-centred view must not imply that these distant model estimates establish spiral arms.

The spatial sample may make the GC visually prominent because its cells are finer there. This is explicitly labelled. Neither primary mode, nor a spherical analysis boundary, is proof of a physical bulge, halo shape or full spiral structure. Positions, photometry, uncertainties and original weights remain unchanged; obscured or unobserved stars are never invented.

## Verified local state and checks

The checked generations process **all 1,788 archive regions**, containing **2,000,033,276 native source rows**, with **975,641,818** classified candidates meeting the importer's native model-position criteria. These are not 975 million certified accurate distances. The GC cache retains **261,465** points; the observed-count cache retains **1,000,000**. Within the default 30-kpc GC selection, they contain **191,463** and **981,035** points respectively. Both occupy all twelve GC azimuth sectors; this is retained-sample occupancy, not completeness of the physical Galaxy.

```bash
cargo test --release --workspace --locked --offline
cargo build --release --locked --offline -p starmaps-app
./.venv/bin/python scripts/verify_gc_selection.py \
  --output data/processed/galaxy_preview_verification/gc-review-new
```

The verifier pins checksummed immutable cache files and uses independent Astropy coordinates. It checks exact selected IDs, GC radius/height, sector/radial counts, both sampling modes, combined native quality cuts, filtering before a small draw limit, unchanged membership under zoom, real Metal/GPU face-on and edge-on coordinates, selected structure-map totals, unchanged Current inputs/default, and the 10-GiB disk floor. It makes no network requests.

The earlier population-only verifier explicitly uses `--gc-radius-kpc all` to keep its original unfiltered-parent comparison. Historical reports describe their pinned generations and are not overwritten.

## Face-on and edge-on structure review

The [native-view assessment from the restarted app](../data/processed/galaxy_preview_verification/gc-structure-20261225T162946Z/assessment.md) compares the same 30-kpc GC selection in both retained samples. Its individual-star captures have no height cut or distance-quality cut. Raw centre-detail points are nearly spherical (vertical/in-plane RMS 0.984), while original survey weights and the independent observed-count sample both give a flattened distribution (0.383 and 0.378). About 84% of the represented observed sample lies within 1 kpc of the plane. The bright raw central ball reflects display allocation and does not establish a physical bulge or spiral arms.

```bash
./.venv/bin/python scripts/review_gc_structure.py \
  --output data/processed/galaxy_preview_verification/gc-structure-NEW
```

This read-only review pins cache generations and verifies exact selection/draw plans, native GPU face/edge-on cameras, visible counts, projected glyphs and raster evidence. It compares geometry before the draw limit, preserves the original weights, and exports a separate unsmoothed count diagnostic without changing the app's individual-star view. Current and the 10-GiB disk floor remain protected.
