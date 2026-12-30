# StarHorse/APOGEE acquisition

The downloader acquires a bounded sample across the published **corrected StarHorse 2023 APOGEE DR17 catalogue**, using VizieR table `J/A+A/673/A155/apogee17`. The parent contains **562,424 records**. This pins one reproducible product; the newer APOGEE DR19 VAC remains a separate future adapter. [Catalogue and correction history](https://cdsarc.cds.unistra.fr/viz-bin/ReadMe/J/A%2BA/673/A155?format=html&tex=true), [authors' data release and DOI 10.17876/data/2023_1](https://data.aip.de/projects/aqueiroz2023.html).

The Harvard VizieR ASU mirror is the implemented endpoint. The primary TAP endpoint timed out during discovery. All connections require verified HTTPS; the downloader does not follow the authors' older `--no-check-certificate` download example. Raw export bytes, HTTP receipts, service identity, publication information, descriptions, UCDs, field types, nulls and native units are retained.

## Sample definition

The complete six-field thin index retains `recno`, `APOGEE`, exact 64-bit `GaiaEDR3`, Galactic longitude/latitude and median distance. Its count and row uniqueness must match the pinned parent. It supports a balanced sample across **24 Galactic longitude bins × eight equal-width sin(latitude) bins**, giving **192 equal-area angular cells**. This is a Galactic rectangular equal-area grid, distinct from Gaia preview's ICRS HEALPix grid.

Distance bins are in native **kpc**: `[0,0.3)`, `[0.3,1)`, `[1,3)`, `[3,6)`, `[6,10)`, `[10,16)`, `[16,25)`, `[25,50)` and `[50,infinity)`. Nonpositive, missing or nonfinite medians use a separate held-distance bin. Unusable directions use a separate held-direction cell. Every populated pair contributes up to **eight records** by default, ranked by SHA-256 of the pinned release, APOGEE ID, native Gaia EDR3 ID and VizieR row locator. The maximum including held strata is **15,440 records**; actual size follows the catalogue's footprint and undersubscribed bins.

Sampling covers the entire published APOGEE footprint without a nearby, magnitude, parallax-SNR or output-quality-flag cut. Empty pairs remain accounted for by the full grid and population inventory. Each populated pair retains its parent count `N`, selected count `k`, pseudorandom-sampling probability `k/N` and record-population weight `N/k`. These weights apply to the selected source catalogue; they do not correct APOGEE targeting, extinction, observational incompleteness or distance priors. Fields targeting the Magellanic Clouds can be present in APOGEE; a sampled record is not a certified Milky Way member.

A second complete thin index after native acquisition must match every first-index selector, identity and mask. All selected full records must match their index entries exactly. ASU batch requests use explicit row locators in groups of at most 256 and request one extra result slot to detect excess membership. A result cannot publish unless the complete selected union is present exactly once.

## Measurements and scientific meaning

All **36 published native columns plus VizieR's `recno` locator** are retained, including:

- APOGEE and ASPCAP identities and the export's **GaiaEDR3** identity. Zero/missing Gaia matches remain unchanged. `recno` is a row locator, not an astronomical identifier.
- Galactic longitude/latitude in degrees; no coordinate epoch is invented or propagated.
- Distance and extinction **5th, 16th, 50th, 84th and 95th percentiles**, in **kpc** and **mag** respectively.
- Mass, effective temperature, surface gravity and metallicity percentiles; age percentiles, including original null masks; all four native input/output/age flags.

StarHorse distances are Bayesian spectro-photo-astrometric estimates using stellar models, spectroscopy, photometry and Gaia parallaxes where available. Their intervals and quality flags must accompany any later rendering. They are distinct from the existing reviewed geometric Gaia core. All five distance percentiles are checked for finite positive ordering, with inconsistent/missing intervals counted as held while their original measurements remain in the candidate. A later normalizer must review output flags and distance quality before approving External positions.

The VOTable omits a unit for `Met16/50/84`; the published ReadMe describes logarithmic `[-]`. The candidate preserves the exported unit as absent and records that documentary distinction, rather than relabelling numeric values. The native logarithmic gravity unit string is preserved. Original VOTables retain the service's complete representation; Parquet field metadata records both native unit presence and its value, descriptions and VOTable field metadata. Every value, null mask, type and metadata item must survive its compressed Parquet round trip.

This downloader produces **candidate data only**. A release-aware Gaia EDR3/DR3-to-DR4 association and a StarHorse normalizer/Rust importer are later work. No existing Gaia record is overwritten and no candidate is automatically added to the viewer. **Current remains the default.**

## Run and resume

From the repository root:

```bash
# Show the bounded selection and conservative disk estimate:
./.venv/bin/python scripts/download_starhorse_apogee.py --plan-only
# Download, or resume cached verified exports and native batches:
./.venv/bin/python scripts/download_starhorse_apogee.py
# Independently reverify an immutable published snapshot:
./.venv/bin/python scripts/download_starhorse_apogee.py --verify data/raw/candidates/starhorse-apogee-dr17/SNAPSHOT
# Monitor the background download started in this session:
tail -f data/raw/in-progress/starhorse-apogee-download.log
```

The working checkpoint is `data/raw/in-progress/starhorse-apogee-dr17-v1/state.json`. It records phase, selection coverage, completed batches, native interval diagnostics and disk measurements. Publication is an atomic rename into `data/raw/candidates/starhorse-apogee-dr17/`; `manifest.json` binds every source/index/selection/typed file by SHA-256 and size. The independent verification report is `data/processed/starhorse_apogee_verification/report.json`.

GET failures can retry with bounded exponential backoff; successful responses and receipts are hash-checked and reused. An interrupted HTTP transfer restarts that GET, while completed exports remain cached. An unreceipted finished response is retained as `.unreceipted.vot` before a new GET. There is no byte-range transfer or automatic deletion. Runner/data file locks prevent concurrent writers to the same checkpoint. Service warnings, overflow, malformed XML, external streams, wrong source identity/schema/units, invalid membership and disk failures stop immediately.

VizieR ASU can omit `QUERY_STATUS` on success. Its dedicated parser requires ASU protocol identity, the expected catalogue IVOID/table, a complete XML document, exactly one embedded result table and a matching `matches` count, while rejecting **every warning, error and overflow**. Independent expected-count and exact-membership checks remain mandatory. TAP's stricter existing status parser is unchanged.

## Shared disk limits

The persisted [parallel allocation](../data/processed/planning/parallel_catalogue_budget.json) reserves **1 GiB for StarHorse** and assigns the remaining acquisition budget to Gaia. The common free-space floor is now **10 GiB**, after the user's explicit expansion; earlier published snapshots retain historical 100 GiB receipts. Each cap includes raw files, typed data, retained checkpoints and publication copies. The default StarHorse plan's conservative upper allowance is about **779 MiB**, including both complete thin-index responses. Full 37-column data is fetched only for selected records.

Gaia leaves 13 GiB free to protect StarHorse's 1 GiB allocation, the 2 GiB preview allowance and the common floor. StarHorse leaves 12 GiB. It checks the running Gaia checkpoint's allocation and combined retained bytes, then guards pending writes. Preview caches retain a separate **2 GiB cumulative cap**. Existing catalogues are preserved.

## Offline verification

```bash
PYTHONPATH=src ./.venv/bin/python -m unittest discover -s tests -p test_starhorse_download.py -v
```

Tests exercise exact large IDs, all native fields/units/flags and masked ages, value/metadata round trips, grid boundaries and held data, deterministic order-independent quota selection, weights, interrupted GET resume without repeating the completed index, changed parent populations, partial/duplicate/extra records, wrong source/schema/units, corrupt checkpoints, ASU overflow/truncation/count failures, disk refusal before download, and the shared Gaia allocation. The labelled three-record source fixture retains its original download receipt; it is not a complete catalogue.


## First verified sample

The [published q8 snapshot](../data/raw/candidates/starhorse-apogee-dr17/starhorse-apogee-dr17-q8-v1-7be8a5ea14c0d74d/manifest.json) contains **9,979 distinct APOGEE records**, selected from both matching complete **562,424-row** thin indexes. It represents **185/192 angular cells, all nine distance ranges and all 1,426 populated cell/range pairs**. Seven angular cells contain no parent rows in this product. The selected records retain **9,849 distinct positive native Gaia EDR3 IDs** and **130 absent-match IDs**, preserving those records by APOGEE identity.

All 9,979 selected rows retain five finite, positive, ordered distance percentiles. This verifies interval fidelity, rather than certifying physical distances. **1,066 records have native output flags**, including **545 with BAD flags**. **31 model medians exceed 100 kpc**; the largest is about 811 kpc. These can require extragalactic-membership or model-quality review and must not be automatically interpreted as Milky Way disc stars. All original values and flags are retained for that review.

The independent [sample verification](../data/processed/starhorse_apogee_verification/report.json) checks full indexes, recomputed selection, raw exports, native Parquet and hashes. The separately implemented [native geometry/coverage audit](../data/processed/starhorse_apogee_verification/native-audit.json) checks selected IDs, weights, cells and units directly from Parquet. Astropy's kpc-to-pc Cartesian norm check has a maximum absolute error below **8.2e-10 pc**; Galactic/ICRS round-trip angular error is below **9.3e-14 degrees**. These are numerical coordinate checks of the published estimates.

```bash
./.venv/bin/python scripts/verify_starhorse_sample.py --snapshot data/raw/candidates/starhorse-apogee-dr17/starhorse-apogee-dr17-q8-v1-7be8a5ea14c0d74d
```

[Parallel-run evidence](../data/processed/starhorse_apogee_verification/parallel-report.json) verifies that Gaia resumed its saved UWS job and progressed from 8,224 to 8,248 stars while this acquisition completed. StarHorse's retained checkpoint plus published evidence use about **323 MiB**, within its 1 GiB allocation. Roughly **173 GiB** remained free at that check. Current's protected source hashes and default remain unchanged. The full Python suite passed **197 tests**, including the new acquisition, resume, metadata, native-null/NaN, completeness and shared-budget cases.
