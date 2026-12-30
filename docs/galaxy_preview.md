# Rust Galaxy preview

Galaxy preview opens as a **balanced model-distance sample**, with the dense nearby Gaia core disabled. **Current remains the startup catalogue.** The named Gaia view retains its reviewed 190,782-source nearby catalogue; downloaded data and source catalogues are preserved.

```bash
# Current by default; F4 opens Galaxy preview:
cargo run --release --locked -p starmaps-app
# Open the live sample directly:
cargo run --release --locked -p starmaps-app -- --catalogue galaxy-preview
# Specify camera scale and the display quota per cell/range:
./target/release/starmaps-app --catalogue galaxy-preview --view-scale 30000 --sample-per-stratum 8
```

## Balanced display

Rust verifies and loads all completed native strata. The saved acquisition profile selects up to **256 drawable records from every verified sky-cell/distance pair**, ordered by the original Gaia `random_index` and exact uint64 ID. This shows every currently acquired model record. Without a saved profile the conservative fallback is eight. Smaller early batches remain visible until extended; later 1,024/4,096-row batches retain a balanced display cap. CLI/UI overrides remain available. The full acquired records, masks, colours, posterior intervals, diagnostics and original probabilities/weights stay intact.

**Per cell / range** changes this display cap; `--sample-per-stratum` accepts 1–4096. **External budget** applies a round-robin spatial budget after the per-pair cap. When the budget can accommodate at least one point per drawable pair, all those pairs remain represented. A smaller budget necessarily omits pairs; audit metadata reports available and represented pairs separately. Within each retained pair, the display keeps a stable random-rank prefix.

The display's native acquisition weight remains `N / acquired_sample_rows`. A separate diagnostic display weight is `N / selected_display_rows`, reflecting the shorter displayed prefix. It is null when interval holds or optional nearby-core precedence prevent a simple unconditional prefix interpretation. Neither weight is applied to glyph brightness. **This point view is not a density map**; survey selection, dust, distance uncertainties and unknown coverage still matter.

`galaxy_display` in audit/screenshot JSON records the cap, selected model/core counts, represented pairs and per-pair population/acquired/drawable/selected counts and both weight conventions. Camera zoom is explicitly independent of membership.

## Camera and continuous zoom

The default orbit target is the **Galactic-centre reference, 8.2 kpc along Galactic +X from the Sun**. Native star coordinates and source distances remain Sun-relative; only the view transform subtracts its target.

- **Drag / arrow keys** orbit around that fixed target.
- **Wheel / View scale pc** move the perspective camera continuously toward or away from its target, from **100,000 pc down to 0.01 pc** in view scale. Camera distance is three times the view scale.
- Zoom **does not select stars by distance from the Sun**, change the balanced IDs, or remove an entire catalogue shell. Perspective depth and viewport clipping decide which selected points intersect the view.
- The near plane follows camera scale (`max(scale × 1e-4, 1e-8)` pc); there is no Sun-centred far-distance cutoff. Objects behind the camera are clipped.
- **Face-on / H** look down from Galactic north; **Edge-on** views the plane from the side.
- **Orbit Galactic core · 30 kpc** restores the overview target/scale.
- **Click a point** inspects its exact ID, model distance, 16th/84th percentiles, native parallax/error, flags, model diagnostics and acquisition weight. **Show distance uncertainties** draws those intervals; a selected point's interval is always drawn.

`--radius` remains a compatibility alias for Galaxy camera scale. For **Current, Hipparcos and named Gaia External views**, it retains its original Sun-centred selection-radius meaning. Sun sky keeps its fixed-observer rectilinear camera and independent field-of-view zoom.

A small field can genuinely contain no sampled star. The viewer states that rather than adding synthetic stars. Camera scale does not imply that model distances have sub-parsec accuracy. The centre marker and 5/10/15/20 kpc rings are labelled reference geometry, not observed stars or inferred Galactic structure. Native Gaia BP−RP colours remain illustrative; smaller, slightly translucent sample glyphs reduce overlap without changing measurements.

## Verified updates and download progress

The Gaia downloader continues independently. Rust loads/refreshes local files in background threads, using no Python runtime or remote queries. **Auto-refresh verified stars** checks for a changed completed-data fingerprint every **five seconds**. Only a successful native verification replaces the scene. The camera, scale, display quota, brightness, budget and selected star ID survive updates. A failed import keeps the previous scene and retries that checkpoint after **30 seconds**; a newer completed checkpoint can be tried sooner. **Refresh / F4** is also available.

The checkbox pauses scene updates while download progress keeps updating. Other catalogues never switch to Galaxy automatically. Switching catalogues restores their previous camera and view settings. `--galaxy-cache DIR` pins an immutable snapshot and disables automatic scene refresh.

The sidebar shows all nine distance bands. **Download progress…** opens the **192-column × nine-row** grid. Hover for population/sample counts; click a sky-cell column to inspect its ranges.

| Colour | Meaning |
| --- | --- |
| Grey | Pending; population not yet known |
| Slate | Verified earlier sample, below the current coverage target |
| Blue | Coverage target reached; detail still planned |
| Green | Final target reached |
| Purple | Verified empty population |
| Orange | Deferred request; an earlier verified version remains usable |

These are downloader checkpoint counts, distinct from the smaller balanced display. The panel reports activity, pass quota, deferrals and disk reserve. Historical failures from retired quotas remain in native evidence but are not shown as current retries. Reading it never downloads data. An invalid checkpoint leaves the prior view intact.

```bash
# Open the grid while retaining Current as the default:
./target/release/starmaps-app --download-progress
```

## Optional nearby-core overlay

The dense core is available explicitly with `--include-nearby-core`; `--no-nearby-core` remains a supported explicit sample-only setting. Normal Galaxy preview does not load or depend on the nearby core cache.

```bash
./target/release/starmaps-app --catalogue galaxy-preview --include-nearby-core
```

The overlay is read in place and validated against its pinned collection/cache/verification hashes, frame, epoch, units, distance policy and exact approved membership. Its immutable `Arc` is reused across refreshes. The two layers retain separate meanings:

| Layer | Position and uncertainty | Sampling |
| --- | --- | --- |
| Nearby core | Reviewed tentative-bias-corrected inverse parallax; original formal ±1σ, reviewed uncertainty and native covariance inputs | Complete reviewed nearby core; no model-sample weight |
| Model sample | Published GSP-Phot median and 16th/84th percentiles with flags/diagnostics | Original acquired population/sample counts and weights; independent display cap |

Exact Gaia IDs deduplicate overlap; core positions take precedence only in the opt-in composed view. Original model measurements, positions and weights remain available. No uncertainties are averaged and a held model estimate cannot suppress an approved core position. The optional **Sun focus · 100 pc view** changes the camera target/scale, with no membership cutoff; `--galaxy-focus sun` provides the same target. Core highlighting uses cyan rings. Optional layer budgeting preserves both layers when possible. [Composition contract](../schemas/galaxy-layers-v1.json).

## Native importer and storage

```bash
# Save a self-contained snapshot explicitly:
cargo run --release --locked -p starmaps-catalog -- import-structure \
  --input data/raw/in-progress/gaia-structure-v2 \
  --output data/processed/candidates/galaxy-preview
```

The importer pins one atomic `state.json` and reads only completed listed partitions. It ignores `.part` transfers and uncommitted files. It verifies every referenced size/hash, spatial/distance membership, before/after population count, count-proven random-rank prefix, exact unique IDs/ranks, per-version sample count/prefix, native units/frame/epoch, main/AP identity join, matching medians and original weights.

| Cache file | Contents |
| --- | --- |
| `acquisition-state.json` | Exact pinned acquisition checkpoint |
| `native/` | Every committed native main/AP Parquet, VOTable, count/rank receipt and UWS provenance file |
| `stars.arrow` | Exact IDs/ranks, stratum, model median/interval in pc, native G/BP/RP, parallax/error, flags, diagnostics, counts/weights, direction and nullable position |
| `manifest.json` | Hashes, source references, policy, input fingerprint and coverage |

All 37 main and eight AP fields remain intact. Positions retain ICRS **J2017.5 TCB** with no epoch propagation. The separate `gspphot_valid_ordered_interval_preview_v1` policy requires finite positive `p16 <= median <= p84`; missing/invalid bounds remain measured records with null 3D position. Native negative parallaxes remain negative and are not inverted to produce model positions. Unknown-distance VBS records stay outside External. Ordered intervals do not establish physical accuracy or precision-core approval. [ESA distance definitions](https://gea.esac.esa.int/archive/documentation/GDR4/Gaia_archive/chap_datamodel/sec_dm_astrophysical_parameters/ssec_dm_ap_xp.html).

Live refresh builds in memory and writes **no native files or snapshot copies**. Explicit snapshot import uses a lock, staged copies/hash checks and atomic rename, preserving prior snapshots. The cumulative preview-cache cap remains **2 GiB**. Concurrent Gaia/StarHorse acquisition follows the [persisted allocation](../data/processed/planning/parallel_catalogue_budget.json), now expanded with a **10 GiB** common free-space floor and additional reserve for concurrent writers. Live refresh does not activate StarHorse data or change Current's default. [Sampling assessment](galaxy_sampling_review.md).

[Display and camera contract](../schemas/galaxy-display-v1.json).

## Verification

```bash
cargo test --locked --offline --workspace
STARMAPS_NORMALIZED_FIXTURE=$PWD/data/processed/candidates/hipparcos-normalized/hipparcos-v1-d3aab4e76e6c \
  PYTHONPATH=src SDL_VIDEODRIVER=dummy ./.venv/bin/python -m unittest discover -s tests -q
./.venv/bin/python scripts/verify_galaxy_sample_view.py \
  --cache data/processed/candidates/galaxy-preview/gaia-preview-v1-e58e796f965a875e
./.venv/bin/python scripts/verify_galaxy_autorefresh.py
```

Rust tests cover 256-versus-eight-row display balance, stable prefixes across source reordering, budget fairness, unchanged native weights, interval holds, zoom continuity/reversibility, camera-depth clipping and a Galactic-centre point staying fixed through 2,500 zoom/rotation steps. Binary integration tests prove sample-only is the default even without an accessible nearby-core collection, and that selected IDs remain unchanged at 30,000, 8,201, 8,200, 8,199, 100, 2, 1 and 0.01 pc view scales.

The GPU verifier independently derives balanced IDs from a real verified Arrow snapshot and checks face-on/edge-on glyph positions and pixels against Astropy. A separately labelled synthetic centre fixture tests actual GPU visibility through the old 8.2 kpc cutoff down to 0.01 pc; it is temporary under `datasets/` and never enters live data. It also checks Current's default sky capture and unchanged source hashes. Reports and generated captures identify their generator and source snapshot.

[Balanced/zoom verification report](../data/processed/galaxy_preview_verification/sample-view/report.json) · [Balanced face-on](../assets/images/generated/galaxy-sample/balanced-face-on.png) · [Balanced edge-on](../assets/images/generated/galaxy-sample/balanced-edge-on.png).

The existing [full model-data verification](../scripts/verify_galaxy_preview.py) remains available. [Combined-core verification](../scripts/verify_galaxy_core_layer.py) explicitly opts into the core and uses an unrestricted per-pair display cap to check all original core/model measurements. Auto-refresh tests cover verified growth, failed-import retention/retry, selection/camera preservation and reuse of the opt-in core while its original fixture cache is temporarily unavailable.


The balanced/zoom milestone passed **199 Python tests and 30 Rust tests**. A pinned real-data snapshot retained all **8,152 acquired model records** while selecting **1,208 display points across all 151 nonempty verified pairs**. Every pair contributed eight points; the nearby-core display count was zero. Independent real-data GPU checks stayed below **0.000046 logical pixel** error. A synthetic centre star remained visible at 30,000, 8,199, 1,000, 100, 2, 1 and 0.01 pc scales with identical selected IDs. Current's 8,390-point sky capture and protected source hashes remained unchanged.

The later [expanded acquisition/profile check](galaxy_sampling_review.md#verified-expanded-run) passed **202 Python tests and 31 Rust tests**, displayed all **8,864** verified model records, and observed automatic growth from 8,608 to 8,864. The progress grid distinguishes retained partial batches from the raised coverage target and excludes retired/satisfied errors from current retries.

## Optional density context and separate coverage

The primary **Stars** view retains individual star glyphs. **Density overlay** is off by default and draws faint weighted context beneath the unchanged points when enabled (12% strength initially, capped at 25%). It follows the same perspective and does not change the viewport, camera, star colours, point selection or membership. Coverage stays in its own view, with no thumbnail over the stars. [Controls, projection and verification](galaxy_overlay.md).

The legacy `--galaxy-mode density` command now selects Stars plus this overlay. The older physical-area map remains available explicitly as `--galaxy-mode density-map` for diagnostics. Automatic verified refresh, Current startup and disk guards are preserved.
