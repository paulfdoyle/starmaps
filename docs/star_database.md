# Scientific catalogue database and unattended full-row acquisition

The original Gaia TAP downloader was rechecked with **the same native source-ID intervals, the same 37 fields and the same verification** as bulk Parquet. It did not meet the switch gate. Bulk stays active; no app catalogue default changed.

| Source rows | Bulk download + verification | Original TAP download + verification |
| ---: | ---: | ---: |
| 27,925 | 0.547 s | 15.524 s |
| 113,959 | 1.143 s | HTTP 503; not verified |
| 72,429 | 0.749 s | 15.861 s |

The successful trials matched exact 64-bit IDs, numeric values/nulls and units. Missing-text empty-string/null encodings were compared as explicitly documented equivalents; the raw products retain their original encoding. This is a bounded cold-client main-source experiment, not an all-archive speed guarantee or an AP benchmark. Both successful trials favour bulk, and the original route also failed a trial. The gate requires every trial verified and the alternative at least 25% faster. It remains false. The earlier bright/nearby named Gaia selections were much smaller than the full parent catalogues, so elapsed times alone were misleading.

Evidence: `data/processed/galaxy_sampling_review/structure-and-throughput/20261225T092137Z/transport-comparison/report.json`. To repeat with a **new output directory**, without changing any active acquisition:

```bash
./.venv/bin/python scripts/benchmark_gaia_routes.py --output data/processed/route-benchmark-new
```

## Retention and space

The completed coverage scan retained **6,812,194 model-sample records**, accounting for all 192 angular cells, nine heliocentric distance bands and 1,728 joint pairs. It scanned complete bulk files but retained samples and an 8 GiB raw cache, not every scanned source. Most old full files therefore need transferring again to retain their complete useful columns. The new archive pass reuses the remaining verified cache first.

`scripts/download_gaia_archive.py` now retains **every row** of selected scientific columns from each official bulk file. Two disjoint file queues run unattended. The selection is **37 native source fields** and **16 native AP fields**, including position/parallax errors, GSP-Phot median/lower/upper distances, temperature/gravity/metallicity intervals, and published ESP-ELS type/mode/quality fields. This is a lossless row-complete **column projection**, not the full original Gaia schema. Omitted column names are recorded explicitly. Motion components are retained; their full covariance and error products are not included in this first projection.

For every file the worker:

1. Verifies official inventory size and MD5, and records local SHA-256 and HTTP provenance. Exact HTTP ranges resume interrupted transfers.
2. Preserves native values, types, nulls, field units/descriptions/UCDs, original VO XML and release metadata. Projected Parquet declares its own format; it does not pretend its reduced schema is the original VOParquet table.
3. Checks every row group, row count, strict unique sorted IDs and correct sky-region bounds.
4. Reads the compact output back and compares every retained native value/null and schema, including nullability.
5. Seals its proof before deleting its own disposable raw copy. It never deletes another worker's shared cached input.

All Gaia *source* rows are retained, including objects with uncertain class, missing/negative parallax or no usable 3D distance. Source rows are not necessarily individual physical stars. A display/SQL selection must decide which are star candidates and which have usable distances; unknown distances are not manufactured.

The measured projection ratio across 220 source and 254 AP files estimated **~333 GiB** for the selected columns. Null distributions vary, so this is not a guaranteed final size. The saved plan allocates **360 GiB total compact workspaces**, split **210 / 150 GiB** by the measured source/AP byte load of each queue, plus bounded allowances for the completed sample, database work, preview and StarHorse. Each archive writer checks live free space with a **20 GiB reserve**, leaving margin above the user's **10 GiB physical free floor**. A worker pauses at a limit with its checkpoints intact. There is no cumulative network-transfer credit allowance.

```bash
./.venv/bin/python scripts/download_gaia_archive.py --worker 0
./.venv/bin/python scripts/download_gaia_archive.py --worker 1
```

Each worker holds an exclusive lock; do not launch a second copy for the same worker. These are ordinary downloader processes, with no AI/model calls. PIDs and logs are `data/raw/in-progress/gaia-archive-worker-{0,1}.{pid,log}`. Progress and sealed proofs live under `data/raw/candidates/gaia-archive-v1/worker-{0,1}/`. A raw file or partial result never contributes to a verified-source counter.

Check progress without a model or network request using `./.venv/bin/python scripts/gaia_archive_status.py`. It checks actual worker locks and reports the last lock-owner PID, phase, verified source/AP rows, files, bytes, caps and current free space. A launcher PID file alone is not a health check. On restart, all sealed proofs are inventoried before counters are published, so a change in cached-file ordering cannot temporarily hide already verified records.

## Database identity and measurements

`data/processed/star-database/catalogues.duckdb` is a queryable analytical snapshot, read natively by the Rust `starmaps-db` crate. Unique identity is **(catalogue release, exact native source ID)**. It is not a claim that every catalogue source resolves exactly one physical star. Unresolved binaries and source duplication remain scientific issues.

- `source_objects`: primary-key indexed Current, Hipparcos and reviewed/model-sample Gaia source identities. An overlap in two Gaia selections inserts one identity; conflicting native main-source positions stop the import for review.
- `memberships`: separate bright, nearby, reviewed-core and model-sample selections. A star can have several memberships without duplicate identities.
- `products`: immutable native measurement paths, SHA-256, row counts and scientific schema/provenance. Logical product collections explicitly list their member products and have no fictitious file path.
- `gaia_reviewed_measurements`, `gaia_model_measurements`, `gaia_model_parameters`: original measurements remain queryable. No arbitrary single distance overwrites another method.
- `distance_estimates`: explicit reviewed inverse-parallax and GSP-Phot model methods. Formal linearized errors and model percentiles remain distinct.
- `gaia_strata`: original population counts, sample sizes, inclusion probabilities and N/k weights.
- `gaia_archive_source`, `gaia_archive_ap`: **only sealed verified** full-row products, enumerated explicitly. No wildcard can accidentally include an unfinished download.
- `catalogue_objects`: unique union of indexed identities and additional full-archive main sources. Strict per-file IDs and disjoint ID-range proofs establish archive uniqueness. Overlaps with the indexed Gaia data must agree in position.
- `native_classifications`: published Hipparcos SpType or Gaia ESP-ELS labels, with original quality flags and named provenance. The unique object projection prefers Gaia ESP-ELS where available; other native measurement rows remain queryable. Hipparcos r_SpType is a reference code, retained in the native product, and is not labelled as a quality grade. Current's colour index/prose is not promoted to a scientific type.
- `planet_measurements`, `archive_host_identifiers`, `host_links`: native planet parameters and explicit release-specific host evidence.
- `objects`: convenient query view with native type, quality/source and confirmed-planet link count. A source may appear separately in Gaia and Hipparcos; cross-catalogue identities are not silently merged.

Full-archive measurements stay in Parquet rather than being duplicated into a billion-row primary-key database. Database snapshots are staged and atomically replaced; readers keep a stable old snapshot. Builders use 2 GB working memory and an 8 GB spill limit; refresh preflights a 32 GiB reserve plus its staged copy. The watcher refreshes the database and viewer annotation index every 15 minutes when new sealed files exist. The app reloads a changed verified annotation index locally. Types/host annotations are exported only for the existing viewer source set to bound memory; SQL can query the broader archived objects.

The SQL base Gaia selection is the main-source catalogue. The existing very-bright astrometry supplement remains available in the viewer with its labelled Hipparcos V fallback; its special alias/canonical-identity product is not yet folded into this SQL identity index. This index does not claim a complete Gaia release or a complete naked-eye catalogue.

```bash
./.venv/bin/python -m pip install -r requirements-catalog.txt
./.venv/bin/python scripts/build_star_database.py \
  --exoplanets data/raw/candidates/nasa-exoplanets/pscomppars-v1
./.venv/bin/python scripts/refresh_star_database.py
# Unattended local indexing as verified archive files arrive:
./.venv/bin/python -u scripts/refresh_star_database.py --watch

cargo run --release --locked -p starmaps-db -- \
  --db data/processed/star-database/catalogues.duckdb \
  --catalogue gaia-dr4 --star-type K --planet-hosts --limit 20
```

Avoid rebuilding while the database watcher is running. An interrupted staged build is left for inspection; it does not replace the usable database. Rust uses a read-only connection and fixed parameterized SQL. Other criteria are accessible directly with DuckDB, for example:

```sql
SELECT catalogue_id, spectral_group, count(*)
FROM objects GROUP BY ALL;

SELECT source_id, distance_pc, lower_pc, upper_pc, method
FROM distance_estimates
WHERE catalogue_id = 'gaia-dr4' AND lower_pc IS NOT NULL;

SELECT source_id, ra, dec, parallax, parallax_error,
       distance_gspphot, classprob_dsc_combmod_star
FROM gaia_archive_source
WHERE classprob_dsc_combmod_star >= 0.9
  AND distance_gspphot BETWEEN 10000 AND 25000
LIMIT 1000;
```

## Exoplanets and published types

`scripts/download_exoplanets.py` downloads the NASA confirmed composite catalogue. The verified first snapshot has **6,488 unique planet rows and 704 native columns**, including errors, units and per-parameter references. The service returned additional native columns beyond TAP_SCHEMA; all were retained and listed explicitly. Before/result/after counts agree, TAP success/overflow status is checked, and the typed Parquet roundtrip preserves values and nulls.

Host tags use NASA's explicit **Gaia DR4** and **HIP** identifier columns. Gaia DR3/DR2 IDs are not treated as DR4 IDs. Unsupported names, decimal-rounded IDs and absent identifiers stay unlinked. Multiple planets on one star produce one star with several links. No host tag does not mean a star has no planets. Composite parameters may combine references; the native reference columns remain available. See [NASA columns](https://exoplanetarchive.ipac.caltech.edu/docs/API_PS_columns.html) and [NASA TAP](https://exoplanetarchive.ipac.caltech.edu/docs/TAP/usingTAP.html).

Gaia type filters use the published **ESP-ELS** label and preserve its quality flag/process mode; they are not derived from BP−RP colour. See [ESA AP XP fields](https://gea.esac.esa.int/archive/documentation/GDR4/Gaia_archive/chap_datamodel/sec_dm_astrophysical_parameters/ssec_dm_ap_xp.html). Labels/flags can be missing or low quality. `UNKNOWN` means no available published annotation or not yet enriched, not a new physical spectral class. Hipparcos grouping uses the leading native O/B/A/F/G/K/M label where present, preserving the full original string for composites/peculiarities.

## Verification

```bash
PYTHONPATH=src ./.venv/bin/python -m unittest discover -s tests
cargo test --workspace --locked
./.venv/bin/python scripts/verify_scientific_store.py \
  --output data/processed/star-database/verification-new
```

Checks cover overlap de-duplication, different releases, conflicting positions, exact IDs above 2^53, native units/nullability, unsealed-file exclusion, changing NASA counts, unknown types, host provenance and native Rust queries. The independent real-data audit verified **30,719,840 unique release/source keys** (30,592,543 Gaia, 118,218 Hipparcos, 9,079 Current), zero duplicate keys/orphan memberships, and 51 naked-eye native Hipparcos O-type sources. Counts are snapshot-specific and increase as the archive/index progress. Current registry, source catalogue and pinned BSC bytes remained unchanged.

The [native Rust rendering importer](gaia_render_importer.md) now feeds Milky Way (Gaia) from complete verified source/AP regions of the full-row archive. It preserves native model-distance percentiles and measurements, uses finer spatial sampling near the Galactic-centre guide, and publishes atomic generations for live refresh. Archive rows, eligible parent rows, retained spatial points and drawn glyphs remain distinct counters. The original independently verified 6.8-million-record sample is selectable separately. Unknown/invalid 3D distances stay held. Gaia's optical selection, extinction and GSP-Phot distance bias can keep the observed population Sun-centred; no code fills obscured regions with invented stars or assumed spiral arms. Current remains normal startup default.
