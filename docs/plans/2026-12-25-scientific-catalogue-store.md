# Scientific catalogue store and viewer work

## Requirements retained from this session

- Use actual scientific records only. Do not invent stars, positions, types, planet hosts or unseen Galactic structure.
- Galaxy mode currently contains Gaia observations only. Keep other catalogue measurements and future comparisons/transitions separate.
- Keep Current as normal startup default; individual star glyphs and automatic verified refresh remain active. Keep at least 10 GiB physically free.
- Retain useful native scientific fields, uncertainties, nulls, units, release/source metadata and verification receipts. Discard disposable full raw input only after verified compact retention.
- Build a queryable database for catalogue membership, measured properties, native star types, exoplanet tags and subsets. Preserve unknown classifications.
- Download NASA exoplanet data and link only verified release-specific host identities; do not assume Gaia identifiers are stable between releases.
- Use published Gaia ESP-ELS type labels/flags, Hipparcos SpType and other native classifications. Colours are not spectral classifications.
- Use the full rectangular star viewport. Diagnose the curved edge separately from any distance selection. Provide full-canvas/fullscreen controls.
- Give external catalogue views common orbit/pan/dolly controls. Sun sky stays a fixed-position head-look view. Repair or replace misleading Current distance guides.
- Include the requested native 2×2 Structure analysis interface: face/edge-on retained-sample versus N/k-expanded survey counts, kpc axes, logarithmic legends and no smoothing, using the same verified Gaia data and updating with it.

## Completed during the active work

- Bulk file guard profiling: old full-tree scan took ~0.105 seconds per 4 MiB; optimized request reservation plus conservative per-block byte accounting and live free-space checks. Worker restarted with this code; 22 focused tests passed. Full Python suite: 235 run, 231 passed and four existing opt-in importer tests skipped.
- Observed post-fix one-minute transfer: 2.07 GiB at 35.2 MiB/s, versus ~18–20 MiB/s before. Actual network conditions vary; microbenchmark is not an end-to-end speed guarantee.
- The 876 GB source/AP bulk inventory scan completed. All 1,728 observer-centred cell/range pairs are accounted for; local native prefix enrichment is continuing. These are retained samples, not all Gaia stars.
- Read-only structure audit proves equal heliocentric quotas create an artificial Sun-centred point-density peak. A 403,872-record snapshot had vertical/in-plane RMS ratio ~1.02 unweighted, versus ~0.39 with native N/k expansion; 82% of expanded survey counts lie within 1 kpc of the plane. Gaia/AP selection and model-distance bias remain.
- Added `scripts/review_galaxy_structure.py`, Galactocentric R/azimuth/z coverage diagnostics, scientific plots, and `requirements-analysis.txt`. Audit never alters native data.
- Added native Rust `--galaxy-distribution coverage|population` and matching UI buttons. Population recovers the global random-index prefix that is provably available inside verified strata. Invalid distances remain held and nearby-core mixing is disallowed. Three new Rust tests pass; live GPU verification/deployment is still pending.

## Completed implementation and verification

- Rebenchmarked the original Gaia TAP route on identical native IDs/37 fields: bulk 0.547/0.749 s versus TAP 15.524/15.861 s for 27,925/72,429 rows; a third TAP trial returned 503. Alternative gate failed; retained bulk. Reproducible bounded script and receipts saved.
- Native population captures verified. Completed sample has 6,812,194 records across all 1,728 pairs; recovered global prefix has 120,702 source records. Independent Astropy sums match the native four-panel histograms, and 64 native glyphs match within 0.000046 logical pixels. Native values/positions/units are unchanged.
- Full rectangular/full-canvas star view, Tab/F11, shared External orbit/pan/dolly, selection radius separate from camera scale, and three solid/dashed ICRS guide circles. A real Current star rendered at (1368,855) on a 1440×900 canvas outside the inscribed ellipse; membership unchanged from 100 pc to 0.01 pc camera scales. Sun sky stays fixed-position.
- Native live four-panel unsmoothed Structure analysis with physical axes, logarithmic legends, Sun/GC guides, pixel hover and verified-data refresh. Maps are explicitly the full parent sample, separate from star subset filters.
- Queryable DuckDB/Parquet store with unique release/source identity, overlapping view memberships, native products/logical collections, separate distance methods, published types/quality and exact NASA host identifiers. Immutable database snapshots are read through a native Rust SQL client. Compound keys and conflicts tested; multiple classification measurements cannot duplicate objects.
- NASA snapshot verified: 6,488 unique confirmed planets, all 704 native fields including references/errors. Counts before/result/after agree. Unsupported/cross-release host identifiers stay unmatched. Legacy colour/prose is not a native spectral classification.
- Two unattended resumable full-row projection workers retain every row of selected 37 source / 16 AP columns, preserve native metadata/units/nulls/types, prove strict unique IDs/counts and compare every retained value after readback. Disposable raw input is removed only after sealing. Remaining cache reused first; earlier sampling discarded most full raw files, so further transfers are necessary.
- Measured projection estimate ~333 GiB; same combined 360 GiB archive allowance split 210/150 GiB by the unequal source/AP queue sizes. Live 20 GiB writer reserves and fixed other allocations protect the 10 GiB physical floor. Source and AP counts are separate, not summed as stars. Resume inventories all sealed proofs before publishing counters.
- Database watcher refreshes sealed products/annotations every 15 minutes; native UI reads progress and verified changed annotations locally. Native published-type and exact planet-host subset filters work in star views, with unknowns explicit and density overlay disabled for filtered points.
- Full Python suite: 245 run, 241 passed, four existing opt-in tests skipped; focused DB/archive checks passed after final changes. Rust workspace: 49 passed. Existing reference verifier passed all three catalogue projections/colours. Current registry, source and pinned BSC bytes remain unchanged. Current is still normal startup default.
- Added the [native archive rendering importer](../gaia_render_importer.md): sealed complete source/AP regions, exact-ID streaming joins, preserved native distance intervals/errors/types, adaptive centre-detail spatial prefixes and atomic live generations. The archive is now the Galaxy preview default, with the old sample separately selectable. Gaia-only membership, Current startup default and disk guards remain enforced. The Rust workspace has 56 passing tests. Independent source/AP checks matched every retained value, cell population and random prefix in a 12,138,653-parent snapshot; 64 native GPU positions agreed within 0.000031 logical pixels. Actual new regions triggered automatic refresh without moving the camera.

## Further work, kept explicit

- Expand the verified rendering footprint as more complete source/AP regions arrive. Keep archive counts separate from retained/drawn points; centre-detail sampling is not a physical density reconstruction or a claim of complete Milky Way coverage.
- Fold the reviewed very-bright astrometry alias/canonical-identity product into the SQL identity index; its existing Rust Sun-sky supplement remains working and separate.
- Full proper-motion/radial-velocity error/covariance products are outside this first 37-field archive projection. Existing reviewed source measurements remain preserved; omitted archive columns are declared explicitly.
- Complementary catalogue comparisons require separate distance-quality and release-aware identity review. No fabricated far-side Galaxy or catalogue-derived spiral model is introduced.

## Important scientific distinction

Coverage-balanced points, population sampling and physical Galactic completeness are separate. A Galactocentric grid can expose gaps but equal quotas there also distort density. A population view represents the observed selected Gaia/GSP-Phot parent; it cannot create the obscured or unobserved far side. Complementary catalogues need separate quality review and provenance before comparison or transition features.
