# Bounded Gaia DR4 downloads

For the separately acquired **complete very-bright-star astrometry product**, its units/provenance, completeness tests and Rust Sun-sky integration, see [Gaia VBS](gaia_vbs.md). The selections below remain unchanged.

The Gaia adapter plans, checkpoints and verifies selected rows from `gaiadr4.gaia_source`. It preserves native units, exact source IDs, masks, G/BP/RP photometry, reference epochs and quality flags. Candidates never replace the current app catalogue. Gaia normalization and Rust import are separate future adapters; do not pass these files to the Hipparcos-only normalizer/importer.

The default is the **official ESA TAP service**, `https://gea.esac.esa.int/tap-server/tap`. It was checked to expose DR4 and the required 23 fields. AIP also documents DR4 and TAP access, but its query backend returned HTTP 503 during this work. Services can be selected explicitly with `--tap-url`; no fallback to another release occurs. [Gaia source field definitions](https://gaia.aip.de/metadata/gaiadr4/gaia_source/).

## Space estimate before downloading

Live ESA count responses are saved under `data/raw/fixtures/gaia-dr4/`, with original queries/citations embedded in the VOTables and checksums in `source.json`. The [estimate report](../data/processed/planning/gaia_dr4_download_estimate.json) records the measurements and assumptions.

| Selection | Source records |
| --- | ---: |
| All-sky G ≤12 | 3,052,346 |
| Measured parallax ≥10 mas, no quality cut | 8,670,689 |
| Measured parallax ≥10 mas and parallax/error ≥10 | 1,864,797 |

| Combined acquisition | Raw transfer estimate | Working space estimate | Recommended free space including reserve/margin |
| --- | --- | --- | --- |
| Sky + explicitly screened nearby pilot | 1.17–4.69 GiB | 19.26 GiB | At least 22 GiB |
| Sky + unfiltered nearby selection | 2.79–11.18 GiB | 45.22 GiB | At least 50 GiB |

The original pre-download check measured about **190.8 GiB** free. Actual retained sizes and later free space are recorded below. Both options fit, but the unfiltered acquisition exceeds the default 5-million-row pilot guard. These are conservative **estimates**, not observed full-download sizes. They use 256–1,024 bytes per selected row for the 23-column VOTables, plus working copies, typed output, the ID index and conversion space. The samples overlap, and that overlap is counted in acquisition/storage because each selection is retained separately. Retries can increase transferred bytes. Actual free space is rechecked before fetching and before publication, including when output is on another volume.

A signal-to-noise cut changes the selection; it is **never applied silently**. For precise 3D placement, SNR ≥10 is a useful first screening rule: quoted parallax error is at most 10% of parallax, corresponding approximately to at most 10% fractional distance error under simple inversion when errors are trustworthy. It is not a distance posterior, a guarantee of membership within 100 pc, or protection against every systematic/binary/spurious solution. The `unreliable_astrometry` and other native quality flags remain available for the eventual 3D eligibility policy. The independent sky selection does not require parallax and keeps stars whose distances are unknown or unusable.

## Commands

No additional Python package is needed beyond the existing application dependencies. Planning submits read-only schema/count queries; only fetching creates source-data jobs.

```bash
# Offline: inspect the default row-cap budget and current free space.
./.venv/bin/python scripts/download_catalog.py --catalog gaia-dr4 --estimate-only

# Plan the explicitly SNR-screened first pilot; no bulk data jobs submitted.
./.venv/bin/python scripts/download_catalog.py --catalog gaia-dr4 \
  --partition-axis source_id --nearby-min-snr 10 --plan-only --timeout 120

# Fetch that explicit selection into a separate candidate, after planning it.
./.venv/bin/python scripts/download_catalog.py --catalog gaia-dr4 \
  --partition-axis source_id --nearby-min-snr 10 --timeout 120
```

The **unfiltered** defaults retain the original G ≤12 and parallax ≥10 mas definitions. They do not automatically raise budgets when counts are large. Planning those defaults records the estimate and stops at the 5-million-row guard before any data jobs. To deliberately plan the full raw selections:

```bash
./.venv/bin/python scripts/download_catalog.py --catalog gaia-dr4 \
  --partition-axis source_id --max-total-rows 15000000 --max-download-gib 16 --plan-only --timeout 120
```

Remove `--plan-only` to explicitly fetch that larger selection. `--sample sky` or `--sample nearby` acquires just one selection. `--sky-limit-g` changes the G cutoff; `--nearby-radius-pc` sets the inverse-parallax threshold `1000/radius_pc` in mas, **not** a true-distance cut. The default 100 pc means 10 mas, with no light-year/arcsecond conversion ambiguity.

Use `--partition-axis source_id` for ESA. Live RA-only data queries hit its anonymous 60-second execution limit even below the row cap; a source-ID range returned 33,024 rows in about 8 seconds. Partitioning changes query access paths, not scientific membership. IDs and range boundaries remain exact integers, including above 2⁵³. The legacy `ra` planner remains available (and is the default for saved configuration compatibility). Source-ID plans cover `[0, 2⁶³)`; missing/nonpositive/out-of-range identities fail verification rather than becoming silently omitted records.

The command prints its checkpoint directory. To continue a planned or interrupted job, substitute the printed directory for `WORKSPACE`:

```bash
./.venv/bin/python scripts/download_catalog.py --catalog gaia-dr4 \
  --resume WORKSPACE --timeout 60
```

For source-ID plans, `--split-timed-out` also recovers **confirmed service execution-time-limit failures**. It first observes every outstanding job to a terminal state, checks its query and error message, saves the old checkpoint/job records, then bisects only failed ranges using exact integer boundaries and a retained count query. Verified partitions and completed prefetched results remain reusable. The recovery stops for unrelated aborts/errors, indeterminate submissions, single-row failures or more than 12 split levels; it does not raise service limits or retry an unchanged aborted query. Recovery lineage and its implementation checksum are retained in the candidate's job metadata.

```bash
./.venv/bin/python scripts/download_catalog.py --catalog gaia-dr4 \
  --resume WORKSPACE --split-timed-out --timeout 120 --retries 5
```

Resume uses the saved service, selection and budgets; those flags cannot be overridden. It reuses recorded UWS job URLs and already verified local partitions. `--job-wait` limits the wait for each remote job (default 600 seconds), `--max-partition-rows` bounds each data query (default 200,000), and `--max-download-gib` bounds retained raw result bytes (default 8 GiB). The native source result is additionally bounded to 512 MiB per partition. The job plan respects the advertised hard service row limit: ESA advertised 50,000 rows, so each data partition contains at most 49,999, leaving one extra requested row to detect unexpected additions. At most two source-data UWS jobs are prefetched. Read-only GETs have bounded retries; timeouts and retry counts use the existing launcher flags.

ESA's public route worked for the transport smoke test. For a service using AIP-style Token authentication, an optional `GAIA_TAP_TOKEN` environment variable supplies the token; it is not saved in manifests or query logs. Other authentication workflows are not implemented. Redirects/job/result requests must stay on the configured HTTPS host, checked before an authorization header can be forwarded. [AIP scripted access and job lifecycle](https://gaia.aip.de/cms/services/scripted-access/).

## Plan, checkpoint and completeness contract

1. Retain the service capabilities XML and a `SELECT TOP 0` schema-only VOTable for the exact 23 requested fields. Require correct field names/order, logical datatypes and **unit scale**, including mas versus arcsec. The source schema comes from the chosen live service, not a hardcoded substitution from DR3.
2. Obtain full count queries for each explicit selection. Estimate space and stop if row, raw-byte or available-space guards fail. No `TOP` sample is treated as complete source membership.
3. Count adjacent bins in one grouped query per selection, then merge them into disjoint `[lo, hi)` ranges within the per-query row budget. Source-ID bins use exact integer boundaries spaced by 2⁵⁰ over `[0,2⁶³)`; RA bins use one-degree boundaries over `[0,360)`. Subdivide an oversized bin using exact parent/left counts and complementary right counts. RA plans retain null/out-of-range-RA records in a separate counted partition; source-ID plans retain them alongside their original identities. All count responses remain in provenance.
4. Persist the intended job/run ID **before submission**, then the returned UWS URL **before starting it**. Poll the saved job, verify its query matches the plan, and retain job descriptions and result HTTP metadata.
5. Require TAP `QUERY_STATUS=OK`, including any trailing status after the data. Reject overflow/errors, missing status, external VOTable streams, multiple tables, wrong datatypes/units, invalid IDs, count mismatches and records violating the selection or partition. IDs are parsed as integers and indexed as exact decimal strings; no float conversion is permitted.
6. Preserve every result's original VOTable. Write explicit gzip ECSV with field units, masks, descriptions, UCD/utype/datatype metadata, source query and native per-row epoch context. Read back and compare every value, mask, type kind, unit and metadata item.
7. Enforce unique `source_id` within each sample across partitions using a disk-backed index. Permit and count overlap between sky/nearby samples. Require the partition union to match planned counts and repeat full counts after acquisition. A changed count fails publication.
8. Recheck the active catalogue checksum and candidate-volume free space, then copy verified material into a staging directory and publish by rename. All published files have checksums and sizes in the manifest. Earlier candidates remain unchanged; resuming a published checkpoint verifies its files rather than submitting more jobs.

These are source-query completeness checks, not independent proof of the astronomical population. They do not use a separately anchored full-release identity list like the small Hipparcos catalogue. Counts, predicates and disjoint/unique responses can establish fidelity to the declared query under a stable published source; they do not prove every physical star has been surveyed or correctly classified. G is not Johnson V, and measured parallax is not an unquestioned distance.

## Output and failure handling

Workspaces live under `data/raw/in-progress/gaia-dr4/`; candidates publish under `data/raw/candidates/gaia-dr4/`. `--gaia-work-dir` and `--output-dir` select parent locations. A workspace contains `state.json`, original capabilities/schema/count responses, partition queries, UWS metadata, original `.vot` results, `.ecsv.gz` tables and `source-ids.sqlite`. A candidate additionally contains `queries-and-jobs.json`, `verification.json` and `manifest.json`. Table fields retain G/BP/RP separately, all requested error/reliability/origin fields, and native `ref_epoch`; no distances or display magnitudes are inferred.

Interrupted or failed jobs keep their checkpoint and verified data; they never publish a partially verified candidate. GET retries restart a file; byte-range transfer resumption is not implemented. A successful response is not enough if counts/statuses/units fail. Lost acknowledgements of a **job-creation POST** are marked indeterminate and are not blindly retried, to avoid duplicate remote work. If the job URL is unknown, locate the run ID on the service before any manual recovery; automatic discovery of an unknown submission is not implemented. Expired/aborted/error jobs stop clearly; the explicit `--split-timed-out` option recovers the narrowly defined execution-limit case above.

Remote jobs are not automatically deleted, allowing resumption while the service retains their results. Their URLs and run IDs are recorded for later account cleanup. Only the user's newly created jobs are relevant; the downloader does not enumerate, rerun or delete unrelated jobs. Workspace cleanup after a verified candidate is a separate manual disk-management action; the estimate includes the simultaneous copies.

For a second, read-only audit of a published candidate, use the saved acquisition baseline and the printed candidate path. The audit rereads every raw and typed partition, verifies every manifest checksum/size, compares values/masks/units/source metadata, rebuilds the exact-ID membership index, and checks that all active app inputs still match the baseline. Its report includes missing/nonpositive parallaxes, native reference epochs and reliability-flag counts. Write the audit report outside the immutable candidate:

```bash
./.venv/bin/python scripts/verify_gaia_snapshot.py \
  --snapshot CANDIDATE \
  --baseline data/processed/planning/gaia_dr4_acquisition_baseline.json \
  --output data/processed/planning/gaia_dr4_acquisition_verification.json
```

## Verified acquisition and tests

- Live ESA schema validation: all 23 fields and units checked.
- Live exact counts for the three selections in the estimate table.
- A [two-record live UWS transport smoke test](../data/raw/reviews/gaia-dr4/transport-smoke-e9996133/state.json): job creation, start, polling and retrieval succeeded. **It is explicitly a capped transport test, not a complete sky/nearby candidate.**
- Offline tests cover full mocked planning/publication, disjoint boundaries, masks including booleans, metadata/ECSV fidelity, exact large IDs, overflow/truncation, wrong units/selections, duplicate IDs across partitions, disk/row guards and resume without duplicate submissions.

The full requested selections were downloaded on **23 December 2026** into the [verified candidate](../data/raw/candidates/gaia-dr4/gaia-dr4-f35366208f2e/manifest.json):

| Complete declared selection | Verified rows |
| --- | ---: |
| All-sky `phot_g_mean_mag <= 12` | 3,052,346 |
| Nearby `parallax >= 10 AND parallax_over_error >= 10` | 1,864,797 |
| Source IDs shared by both samples | 58,367 |
| Distinct source IDs across both samples | 4,858,776 |

All **115 final partitions** passed exact counts, selection/boundary checks, unique IDs per sample, TAP success statuses and full raw/typed round trips. Fresh source counts after acquisition matched those before it. The [download verification](../data/raw/candidates/gaia-dr4/gaia-dr4-f35366208f2e/verification.json) and original queries/job descriptions are included in the immutable candidate. The [independent full-file audit](../data/processed/planning/gaia_dr4_acquisition_verification.json) records a second full pass and active app input checks.

The audit confirms native units: RA/Dec in degrees, parallax and its error in mas, proper motions in mas/year, radial velocities in km/s, and G/BP/RP/colour in mag. All downloaded rows retain native reference epoch **J2017.5**; no propagation was applied. Exact integer IDs and all 23 fields' descriptions, UCD/utype/datatype metadata and masks survive conversion. The sky sample retains **207,473 missing parallaxes** and **2,434 nonpositive parallaxes**; those records were not discarded from acquisition.

Source-query completeness does not establish reliable 3D content. Even with SNR ≥10, **1,551,960 nearby records (83.2%)** have `unreliable_astrometry=true`; **278,018** have `false` and **34,819** have a missing flag. The nearby sample also contains **1,110,504** records with `unreliable_g_photometry=true`. These source flags are retained without further filtering. Review a release-specific quality and distance policy before normalizing for 3D eligibility; the SNR cut alone is insufficient. A false reliability flag is not an independent guarantee of distance accuracy or physical 100 pc membership.

Interpret these counts with the native `astrometry_origin` and winning-source fields. [ESA's DR4 field documentation](https://gea.esac.esa.int/archive/documentation/GDR4/Gaia_archive/chap_datamodel/sec_dm_main_source_catalogue/ssec_dm_gaia_source.html#unreliable_astrometry) describes the astrometric flag as an elevated-risk indicator that also marks useful solutions; it requires judgement rather than blanket rejection. No additional quality cut has been applied to this acquisition.

Actual retained native results occupy **1,130,816,861 bytes (1.053 GiB)**; typed gzip ECSV occupies **473,643,508 bytes (0.441 GiB)**. The entire candidate, including the ID index and provenance, occupies **1,769,403,228 bytes (1.648 GiB)**. Candidate plus retained checkpoint occupy about **3.296 GiB**; about **177.7 GiB** remained free at publication. These are retained sizes, not a wire-traffic meter; retries and failed remote queries are additional work. The original conservative estimate remains a dated planning record.

The [indexed checkpoint](../data/raw/in-progress/gaia-dr4/gaia-dr4-3a3d8dcc7159/state.json) is published and resumable for checksum verification. Nine recovery events replaced 11 confirmed timed-out parent queries; all failed-job records and count-backed child ranges remain in provenance. The [superseded RA attempt](../data/raw/in-progress/gaia-dr4/gaia-dr4-4292795d1041/failure-review.json) separately records the original access-path diagnosis. No partial data was activated. Existing BSC, Hipparcos, Rust and active app inputs remain unchanged. Gaia normalization, distance/quality policy, crossmatching and Rust import are the next separate steps.

Validation for this change: **99 Python tests passed**, including **14 Gaia tests** covering both planners, exact ID boundaries, completeness, units/masks, full-file audit, and recovery that reuses completed jobs and rejects unrelated aborts. The independent audit checked every published file and all 115 final partitions, and verified the launcher, renderer, catalogue loader, sky camera, active JSON and pinned BSC source against the original baseline.

```bash
PYTHONPATH=src ./.venv/bin/python -m unittest discover -s tests -p test_gaia_download.py -v
PYTHONPATH=src SDL_VIDEODRIVER=dummy ./.venv/bin/python -m unittest discover -s tests -v
```

## Quality review follow-up

The [completed nearby quality review](gaia_quality_review.md) explains the 83.2% flag rate by origin and brightness, verifies the published mechanisms with stratified probes, and retrieves complete additional diagnostics for 217,866 pre-screened IDs. The resulting conservative static 3D core contains **190,782 source records**. The full acquired samples remain intact; no normalization, import or activation occurred. Use its versioned policy and manifests for the next Gaia implementation.
