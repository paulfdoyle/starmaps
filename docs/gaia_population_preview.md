# Gaia population and centre-detail star displays

Gaia · galaxy now has two separate native Rust sampling modes. **Current remains normal startup default.** Both modes keep individual Gaia stars, native photometry/colours, distance medians and percentiles, measurement errors, exact release/source IDs and provenance. Neither mode moves stars, substitutes inverse parallaxes or mixes in another catalogue.

## Use the viewer

```bash
cargo build --release --locked -p starmaps-app -p starmaps-catalog
./target/release/starmaps-app
```

Choose **Gaia · galaxy / F4**:

- **Observed Gaia counts** (CLI `population`) is an optional comparison. It takes the first native random ranks across the entire eligible processed parent, without equal quotas in spatial cells. This removes the centre-detail display's overrepresentation of sparse outer volumes.
- **GC-centred spatial sample** (CLI `centre-detail`) is now the Galaxy-mode default. It keeps the existing centre-oriented spatial prefixes, with finer central spacing. Its point density is a detail allocation rather than a population-density measurement.

Both use the [explicit GC-centred selection volume](gaia_gc_selection.md), initially a 30-kpc sphere without a height cut. Switching the sampling selector retains the Galactic-centre camera, zoom and pan. The distance controls remain explicit. Use **Face-on / H** or **Edge-on** to inspect geometry. Mouse orbit/pan/dolly controls and the rectangular viewport remain the same. Density starts off; the points retain native colours without multiplying their brightness by sampling weights.

```bash
# Explicit startup; normal startup above still uses Current.
./target/release/starmaps-app --catalogue galaxy-preview --archive-sampling population
./target/release/starmaps-app --catalogue galaxy-preview --archive-sampling centre-detail

# Optional native measurement cuts, applied before the draw budget:
./target/release/starmaps-app --catalogue galaxy-preview \
  --max-distance-half-width 0.2 --min-parallax-snr 10
```

`--archive-cache DIR` overrides the cache location; its verified manifest determines the actual sampling policy. This preserves existing pinned centre-cache verification commands. `--galaxy-data sample` still selects the original independently acquired sky/distance sample and its earlier sampling controls.

## Distance-quality controls

**Distance quality** contains two independent optional cuts. Both start **off**; enabling a checkbox initializes its editable threshold:

| Control | Initial threshold | Definition and missing values |
| --- | ---: | --- |
| Limit model interval width | 20% | `(p84 − p16) / (2 × median distance) ≤ threshold`; uses native positive ordered percentiles |
| Require parallax signal-to-noise | 10 | Native `parallax / parallax_error ≥ threshold`; missing/nonfinite values, nonpositive errors and negative parallaxes fail an active positive-SNR cut |

**Clear distance cuts** removes quality cuts while retaining the explicit GC volume and other scientific selections. Negative parallaxes remain preserved and can appear with the SNR cut off. The viewer applies these cuts together with published-type/planet-host criteria **before** limiting the number of drawn points. The footer's eligible count describes the filtered retained sample, not the exact full-archive count passing that cut.

These are measurement-consistency/precision filters, not an accuracy certificate or the same selection as the separately reviewed 190,782-source nearby core. No zero-point correction or distance replacement is applied. A parallax cut strongly favours nearby stars; a narrow model interval can still have systematic error. Full native measurements remain in the scientific archive/database. The optional density overlay is disabled for filtered star subsets. Structure analysis now follows the same selections before the draw limit; it shows selected counts alongside unchanged original survey-weight sums, without inventing recalibrated weights for filtered subsets.

## Native population importer

One unattended native population importer runs alongside the existing centre-detail importer and the two Gaia bulk downloaders:

```bash
./target/release/starmaps-catalog import-archive \
  --sampling population \
  --input data/raw/candidates/gaia-archive-v1 \
  --output data/processed/candidates/galaxy-preview/archive-population-v1 \
  --max-regions 32 --watch-seconds 5
```

Do not launch a second watcher for that output; its exclusive `.watch.lock` enforces ownership. `watch.pid` is authoritative. Log: `data/raw/in-progress/gaia-population-import.log`. This process makes no network or AI requests. It reads shared, already verified native source/AP projections; it does not duplicate raw downloads.

The population importer uses the same scientific acceptance and completeness checks as the [archive importer](gaia_render_importer.md): sealed complete native regions, official inventory/receipt matching, checksums, units, strict 64-bit IDs, exact source/AP joins, source/AP hold accounting and ordered native model intervals. It independently scans the eligible parent once and resumes from its own processed-region checkpoint. Early processing favours unvisited/less-processed native sky cells, without row quotas. The actual representation remains a single global prefix of all eligible rows processed so far.

At most **1,000,000** points are retained, ordered by `(random_index, source_id)`. Every eligible row increments the full parent count, including rows outside that prefix. As each region arrives, retaining the smallest ranks in the union gives exactly the same result as sorting all processed eligible rows and taking the first million. Previously discarded higher ranks cannot become eligible for that fixed-size prefix later. Smaller draw budgets take an earlier prefix; distance/type cuts are applied before that truncation.

ESA defines `random_index` as a random permutation intended for representative subsets and visualization. This is a sample of the **observed, classified, usable-model-distance parent in processed regions**, not a selection-corrected census of the physical Milky Way. [ESA native random-index definition](https://gea.esac.esa.int/archive/documentation/GDR4/Gaia_archive/chap_datamodel/sec_dm_main_source_catalogue/ssec_dm_gaia_source.html).

The global cache carries constant **N/k** weights of its full unfiltered parent; centre-detail caches retain their separate per-voxel N/k. Sampling policy is included in the global generation fingerprint, preventing identical processed-region lists from confusing the two scenes or Structure maps. Both cache types preserve the same native measurement fields and share the existing **2 GiB saved-preview cap**, current/previous generation retention, atomic publication and live **20 GiB writer reserve** above the user's **10 GiB physical minimum**. No catalogue or raw measurement is deleted by the display filters.

Each display refreshes from its own verified fingerprint every five seconds. The population scan can lag the centre scan while catching up with existing data; each reports its own processed source/parent/region counts. Selecting a mode does not silently substitute the other footprint. Downloaded source rows, eligible parent rows, retained sample points and drawn/on-screen stars remain separate counters.

## Verification

```bash
cargo test --workspace --locked
./.venv/bin/python scripts/verify_population_preview.py \
  --output data/processed/galaxy_preview_verification/population-new-audit
```

Use a fresh output directory. The independent Python/DuckDB/Astropy verifier pins an immutable generation, hashes the native input files, recomputes native eligible counts and the global cutoff, proves that no lower-ranked eligible ID is missing, and compares **every retained measurement** against its native source/AP row. It also checks ordered IDs above 2^53, units and nulls, all five filter/type combinations before the draw budget, and real face-on/edge-on GPU coordinates. Hard-linked source bytes in verification snapshots must never be edited.

The first independently verified snapshot contains **1,000,000 retained points** from **61,932,883 eligible model candidates**, after **140,514,297 native source rows** in **160 regions**. Every retained native measurement and global prefix membership matched. All five filter/type selections agreed exactly with independently calculated counts and first-50,000 IDs. Native Galactocentric-radius bin fluctuations were within **1.99 standard deviations** of the processed parent. Sixty-four glyphs in each of three real GPU captures agreed within **0.000046 logical pixels**, with the Galactic-centre camera preserved and no core overlay. These are snapshot-specific counts; the live scan continues.

Artifacts: `data/processed/galaxy_preview_verification/population-v1-20261225/verification.json`, `face-on.png`, `edge-on.png`, `quality-both.png`. A separate actual live-refresh test observed the parent grow from **96,231,014 to 108,160,088** while retaining both quality thresholds, the edge-on camera, zoom and Galactic-centre target: `data/processed/galaxy_preview_verification/population-live-refresh/verification.json`.

The Rust workspace has **61 passing tests**, including exact population prefix/order invariance, native join/count roundtrip, centre-prefix coarsening preservation and the interval/SNR boundary, missing-value, negative-parallax and combined-cut cases. Current's original inputs/registry remain protected.

## Scientific limits remain visible

The [matched-input face-on / edge-on comparison](gaia_population_comparison.md) now compares both modes and both quality settings on the same 746.7-million-source eligible parent. It confirms the flattened but locally biased population distribution, the centre-detail allocation's rounded appearance, and the strong local bias introduced by SNR ≥10. It includes a local side-by-side gallery and independently checked native captures.

This changes the display sampling, not Gaia's optical selection or the distance product. The independently checked population snapshot still has **82.4% within 1 kpc of the plane** and **79.6% within 5 kpc of the Sun**, inside its incomplete footprint. Such a local bias is now represented rather than compensated by equal-volume point quotas. Missing regions, extinction and model-distance bias remain.

The GSP-Phot distance range remains **1 pc–100 kpc from the Sun**, so a spherical outer support boundary can remain even with a population-representative display. Andromeda at its true extragalactic distance cannot be placed by this field. See the [face-on / edge-on and Andromeda review](gaia_archive_structure_review.md). No arms, far-side stars or other absent structure are filled in.
