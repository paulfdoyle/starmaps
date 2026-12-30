# Native Gaia archive rendering importer

Galaxy preview / **Milky Way (Gaia)** reads bounded, independently verified Rust caches built from the newly downloaded full-row archive. **Current remains normal startup default.** [Observed population and distance-quality controls](gaia_population_preview.md) now sit alongside the centre-detail mode documented below; Galaxy mode now defaults to **GC-centred spatial sample**, with an explicit 30-kpc GC selection radius and no height restriction. See [GC selection and UI](gaia_gc_selection.md). The original 6.8-million-record sky/distance sample remains selectable separately. No Hipparcos, Current, exoplanet positions or nearby-core overlay is mixed into the archive scenes.

## Run

```bash
cargo build --release --locked -p starmaps-catalog -p starmaps-app

# Already running in this workspace: one unattended native importer.
# Its exclusive watch lock prevents starting a second watcher for this output.
./target/release/starmaps-catalog import-archive \
  --input data/raw/candidates/gaia-archive-v1 \
  --output data/processed/candidates/galaxy-preview/archive-centre-v2 \
  --max-regions 8 --watch-seconds 5

# Normal startup is Current. Choose Milky Way (Gaia) / F4 for the new preview.
./target/release/starmaps-app
# Open it explicitly, with a larger point budget:
./target/release/starmaps-app --catalogue galaxy-preview \
  --galaxy-data archive --archive-sampling centre-detail --max-stars 500000
# Original independently sampled data, for comparison:
./target/release/starmaps-app --catalogue galaxy-preview --galaxy-data sample
```

The importer makes **no network or AI calls**. It runs separately while the two bulk downloaders continue. Native log: `data/raw/in-progress/gaia-render-centre-import.log`. Its authoritative watch PID is in the rendering output's `watch.pid`; `.watch.lock` identifies a live watcher. `--watch-seconds 0` (the default) performs one bounded update and exits. File verification and region processing are incremental, rather than re-reading the whole archive every five seconds.

## Scientific inputs and holds

The importer enumerates only sealed `starmaps.gaia-full-file-projection.v1` receipts. Every entry must agree with the locally checksummed official source/AP file inventories, release, URL, original MD5 receipt, projected SHA-256, native scientific units, exact row count, strict sorted 64-bit IDs and native sky-region bounds. Partial files are never imported.

A region becomes ready when **all official source and AP files for that region** are sealed. The inventory currently contains 1,788 adaptive sky regions; these differ from the original sample's 192 level-2 cells and 1,728 cell/distance pairs. Within each ready region, streaming sorted joins use exact Gaia IDs. Source-only and AP-only rows are accounted for separately, without guessed associations.

The rendering parent is the matched source/AP subset with:

- finite native star probability ≥0.9;
- valid ICRS RA/Dec, reference epoch J2017.5;
- a positive finite GSP-Phot median, matching the native main-source value;
- finite positive lower/upper percentiles satisfying lower ≤ median ≤ upper.

Missing distances, missing AP matches and invalid intervals stay out of 3D. Their original measurements remain in the scientific archive/database. Negative or imprecise parallaxes are preserved; the importer never substitutes an inverse parallax or invents a distance. AP-only IDs, non-stellar/unclassified candidates and held records have separate counters. The source/AP row totals must not be added as stars.

The cache preserves native RA/Dec, distance median and 16th/84th percentiles, G/BP/RP photometry, parallax and its formal error, RA/Dec errors, published ESP-ELS type/quality/mode and source-region provenance. Other retained measurements remain in the original scientific products. Ordered model intervals are a consistency check, **not certification of accurate physical distances**. Visual distance bars show model percentiles; they do not combine all astrometric, calibration and model systematics.

## Build from the Galactic centre

Positions remain `ICRS direction × native model distance`. Only the sampling index and camera reference use Galactic coordinates, with the adopted **Sun=(-8.2,0,0) kpc / centre-guide=(0,0,0)** convention. No star is moved, stretched or generated. The viewport and camera keep the full rectangular projection and Galactic-centre orbit/pan/zoom.

The [face-on / edge-on audit](gaia_archive_structure_review.md) finds a spherical-looking retained sample and a flattened, locally biased weighted parent. It verifies all retained stars render at wider zoom and identifies the published GSP-Phot **100-kpc observer-distance limit** as the outer data boundary. This distance product cannot place Andromeda at its true extragalactic distance; its catalogue reference is documented separately in that review.

Available regions are scheduled towards the centre using native position hints. The downloaders now also prioritise the actual HEALPix directions towards Galactic l=b=0, including source/AP completion. Their original disjoint worker assignments remain fixed: no duplicate transfers or changed scientific cuts are introduced by this reordering. Unavailable central data is not filled with a model.

The display cache uses **centre-detail spatial sampling**, rather than equal Sun-centred distance shells. Cell width varies by actual 3D radius from the Galactic-centre guide:

| Radius from centre | Cell width |
| --- | --- |
| 0–2 kpc | base / 16 |
| 2–4 kpc | base / 8 |
| 4–8 kpc | base / 4 |
| 8–16 kpc | base / 2 |
| 16–32 kpc | base |
| 32–64 kpc | base × 2 |
| ≥64 kpc | base × 4 |

The base starts at 250 pc. Each occupied cell retains its first 16 native `(random_index, source_id)` ranks, or all sources in a smaller cell. If candidates exceed one million, the base doubles and cells merge **within the same radial band**. A coarser cell's first 16 can be recovered exactly from its children's first 16. The importer carries the full native eligible population count through each merge, so no rescan or synthetic replacement is needed for coarsening.

The UI reports the current central/outer spacing. Sampling is deliberately finer near the centre, so raw point density is a **detail allocation**, not Galactic mass density. Quantitative Structure analysis uses derived per-cell N/k weights to estimate the observed valid matched parent **inside processed regions only**. It does not correct extinction, unobserved regions, model-distance bias or Gaia's optical selection. Native magnitudes/colours and glyph flux are never multiplied by N/k.

The draw budget takes round-robin detail from cells ordered outward from the centre. It does not cut by Sun distance or camera zoom. All retained points remain available when panning/zooming. A small field can be empty because data is absent or spatially thinned; finer camera scale does not reconstruct the dropped sources. Type/host filters apply to the loaded spatial preview, while the full scientific database remains separately queryable.

## Refresh, counters and disk limits

The native worker commits a batch of regions to a new Arrow file and checksummed manifest, then atomically publishes `latest.json`. Only the current and previous owned generations are retained. The app probes locally every five seconds, reloads a changed verified fingerprint, and preserves the camera and selected ID when it remains retained. Failed verification keeps the previous scene; the importer records `last-error.json` and stops for inspection. Changed input timestamps/sizes cause checksum revalidation of previously processed files.

Separate counters describe:

1. Full-row archive source/AP files downloaded and verified.
2. Source/AP rows processed in complete joined regions.
3. Eligible model-position parent rows and hold reasons.
4. Spatial cache points, at most one million.
5. Selected draw-budget points and actual on-screen glyphs.

Parent counters grow with processed data. Cache-point counts can fall when the base spacing coarsens; this does not remove scientific measurements or decrease download completeness. The sidebar reports **Galactic-centre distance bands**, distinct from the original Sun-centred coverage grid. The original sample remains available under **Advanced sampling diagnostics → Load legacy Sun sky-cell sample**; legacy cache/work/distribution flags select that mode unless `--galaxy-data` is explicit.

Publication respects the shared **2 GiB saved-preview cap**, including existing preview caches, and preflights a **20 GiB live free-space reserve** above the user's **10 GiB physical minimum**. It deletes only obsolete files created by this rendering cache. The existing bulk-worker allocations and native raw measurements remain intact.

## Verification

```bash
cargo test --workspace --locked
PYTHONPATH=src ./.venv/bin/python -m unittest discover -s tests -p test_gaia_archive.py
# Use a fresh output directory; this pins an immutable live generation.
./.venv/bin/python scripts/verify_archive_render.py \
  --output data/processed/galaxy_preview_verification/archive-import/new-verification
```

Rust tests cover centre geometry, exact prefix preservation during coarsening, full row accounting, AP-only rows, native uncertainty/large-ID roundtrips, negative parallax preservation, wrong units, duplicate IDs and changed files. Independent Python/DuckDB/Astropy verification checks **every retained measurement against its original source/AP row**, all native eligible populations and selected prefixes, and the rendered coordinates.

The centre-detail verification snapshot processed **33,439,177 native source rows**, containing **12,138,653 eligible matched model candidates**, and retained **303,062 points**. All retained measurements and cell populations/prefixes matched. The 64 independently checked GPU positions differed by at most **0.000031 logical pixels**. Live refresh was separately observed from **67,432,359 to 70,609,781 eligible parent rows**, preserving the Galactic-centre camera and Gaia-only membership.

Artifacts: `data/processed/galaxy_preview_verification/archive-import/independent-centre-v2/verification.json` and `live-refresh/verification.json`. The nearest processed **model position** in those snapshots lay about 29 pc from the adopted centre guide; its native uncertainty remains attached. That is not a claim of a precisely measured star 29 pc from the physical Galactic centre. Gaia alone does not provide a complete unobscured map of the Milky Way.
