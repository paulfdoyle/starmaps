# A Gaia sample across the Galaxy

**Rust preview available:** the [native importer and labelled Galaxy preview](galaxy_preview.md) now snapshot completed verified strata while acquisition continues. They preserve native measurements, distance intervals and weights without changing Current as the default. The live preview now checks for verified updates every five seconds and shows cell/distance progress; automatic refresh builds in memory without accumulating snapshot copies.

This is the acquisition for the requested **Galaxy-structure overview**. It replaces the simple all-sky random trial as the current bulk-download plan: sky coverage alone does not ensure a useful distribution of distances for an external map.

The current app, approved nearby 3D core and catalogue default remain available. A partly downloaded sample is not activated as a verified Galaxy scene.

## Selection and coverage

The plan covers **192 nested HEALPix level-2 sky cells × nine distance shells**. The configured first pass selects up to **256 stars per pair** (442,368 maximum), ordered by Gaia's published `random_index`. Only after every pair has been verified does detail increase to **1,024 and 4,096** per pair, for a final maximum of **7,077,888 records**. Empty or undersubscribed strata are retained explicitly, with their population counts; they are not filled with invented stars.

Distance-shell edges, in parsecs:

`0, 300, 1000, 3000, 6000, 10000, 16000, 25000, 50000, 100001`

The last edge includes the 100 kpc upper limit of Gaia's published GSP-Phot model. The seed order interleaves the 12 HEALPix base pixels and rotates distance bands. The live priority queue is recomputed after each result: first untouched distance bands, then sky cells without sampled stars, then unvisited sky-cell/distance pairs before extending existing pairs. Within each tier it recovers the least costly partial requests, with ties favouring less-covered bands/cells and the seed order. A failed cell can be sampled in another band while its failed pair cools down. Empty populations are retained explicitly and do not count as sampled stars for this priority. Failures and empty cells can require more than 192 requests to obtain a visible sample in every sky cell. HEALPix cells use exact integer source-ID ranges, as specified in the [Gaia source-ID definition](https://gea.esac.esa.int/archive/documentation/GDR4/Gaia_archive/chap_datamodel/sec_dm_main_source_catalogue/ssec_dm_gaia_source.html). Coverage means accounting for the selected Gaia population in these directions and model-distance bands, not observing every part of the Milky Way through dust.

The 28 previously verified 256-star strata (7,168 stars) are preserved and satisfy the new coverage target. Smaller completed strata remain visible while they await extension. Existing files, measurements and per-version weights stay unchanged; later passes retain those earlier versions. An outstanding eight-star UWS job is completed once before entering the new coverage queue.

The declared parent population has a positive native `distance_gspphot` and `classprob_dsc_combmod_star >= 0.9`. This class-probability threshold is an explicit selection of likely stellar sources, rather than a claim that every Gaia row represents one single star. No nearby, apparent-magnitude or parallax-SNR cut is applied to this overview acquisition. Native astrometric warning flags remain preserved.

Each stratum records its full population count `N`, sampled count `k`, inclusion probability `k/N`, population weight `N/k`, and maximum selected random index. These are essential for a later density view: distant sparse populations are deliberately represented, and an unweighted plot of equal quotas would distort the observed density. The weights represent this selected Gaia population; they do not correct dust extinction, survey incompleteness or distance-model biases.

## Distances and source metadata

The overview uses **published Gaia GSP-Phot distance estimates**, keeping them distinct from precise geometric parallax distances. The 37 selected native main-source fields include parallax/error/SNR, ICRS J2017.5 TCB positions, proper motions, Galactic coordinates, G/BP/RP photometry, reliability flags, origin/winning IDs, fit statistics, classification probabilities and the native model distance in pc.

For every selected exact Gaia ID, acquisition also obtains the original `gaiadr4.ap_xp` median distance, **16th and 84th percentile bounds**, model-library name, mean log-posterior, MCMC spread and acceptance rate. It checks exact source membership and agreement of the main/AP median. The original measurements, masks, units, descriptions, queries, HTTP timestamps and checksums remain in native VOTables and metadata-bearing Parquet. [ESA's AP distance and interval definitions](https://gea.esac.esa.int/archive/documentation/GDR4/Gaia_archive/chap_datamodel/sec_dm_astrophysical_parameters/ssec_dm_ap_xp.html).

The single-star model and its prior can produce uncertain or biased distant estimates. Missing or inconsistent intervals remain preserved for a later hold decision; no model estimate is silently added to the existing precision core. Native negative parallaxes remain negative measurements and are not inverted to fabricate positions. Unknown-distance VBS stars remain absent from External view.

A [live indexed pilot](../data/raw/reviews/gaia-galaxy/indexed-distant-pilot.source.json) retrieved 32 distant rows near the Galactic-centre direction, including native model estimates beyond 10, 25 and 49 kpc. A [separate exact-ID AP query](../data/raw/reviews/gaia-galaxy/indexed-distant-pilot-ap.source.json) matched all 32 medians and retained their intervals. Some intervals are wide; the pilot is transport/distance evidence, **not an already complete Galaxy-wide sample**.

## Run, monitor and space limits

```bash
# Inspect the complete spatial plan and current disk budget:
./.venv/bin/python scripts/download_gaia_structure.py --plan-only
# Start or resume:
./.venv/bin/python scripts/download_gaia_structure.py
# Watch the already started background run:
tail -f data/raw/in-progress/gaia-structure-download.log
# Independently audit all completed strata without stopping acquisition:
./.venv/bin/python scripts/verify_gaia_structure_progress.py
# Show joint coverage, missing cells/ranges and next queue priorities (no TAP calls):
./.venv/bin/python scripts/review_gaia_coverage_priority.py
```

The [saved plan](../data/processed/planning/gaia_structure_plan.json) declares all 1,728 strata and the pass quotas. The [checkpoint](../data/raw/in-progress/gaia-structure-v2/state.json) reports `coverage_complete_strata`, `detail_complete_strata`, `active_pass_quota`, completed rows and disk use. The [PID file](../data/raw/in-progress/gaia-structure-download.pid) identifies the background worker; a file lock rejects concurrent writers. Errors are saved as `last-error.json`, and the same command resumes verified native results without resubmitting them.

Failed pairs record their request stage/query, elapsed time, HTTP status, safe response headers, a bounded 2 KiB error excerpt, and a next-retry time. Cooldowns start at 30 seconds and increase for repeatedly failing pairs, respecting `Retry-After`. A cooled deferred pair may re-enter ahead of untouched work if it fills a missing cell/band and needs fewer requests. Each pair gets at most two attempts per acquisition invocation; a deferred pass cannot advance to detail.

The client makes **one serial request at a time**, with a 70-second socket timeout and no rapid internal retries. Three consecutive transient failures, HTTP 429, `Retry-After`, or a response explicitly reporting queue overload cause a global pause. The runner uses 30–300 second exponential backoff, or a longer service/pair delay. Its eight-failure budget counts consecutive failures **without verified progress**; a successful increase in rows or accounted strata resets that budget. This permits sustained useful acquisition without repeatedly hammering a service that is making no progress. Validation, membership and disk failures still stop immediately. `--attempts 1` disables acquisition-level retries; the runner lock covers backoff too. The default transport now uses resumable asynchronous UWS jobs. `--query-mode sync` retains the synchronous fallback; an outstanding asynchronous job must be resumed first.

Each query now has an fsynced `NAME.uws.json` write-ahead journal with its exact ADQL, MAXREC, byte cap, unique RUNID and saved job URL. The URL is recorded from the creation redirect **before** its GET is followed. A restart polls that same job and retrieves its result; it resumes the active pair ahead of other work even during its cooldown. Only one UWS job is outstanding locally. Poll intervals grow from one to ten seconds; a five-minute wait budget yields to runner backoff while preserving the job. Server execution, queue and expiry limits still apply. [ESA UWS examples](https://www.cosmos.esa.int/web/gaia-users/archive/programmatic-access).

The result checksum is fsynced before atomic promotion, allowing recovery across the result/receipt boundary. Final job journals and created/start/status XML join the native partition checksum inventory; live status is replaced in place and phase history is bounded. An interrupted result GET restarts only that result transfer from the saved job. There is no byte-range transfer. The disk guard applies before job creation, polling, result transfer and journal writes, in addition to the existing partition/publication checks.

An uncertain creation with no returned URL stops without submitting a duplicate. Inspect its saved RUNID in the service job history and reconcile a matching URL with `--adopt-async-job QUERY_NAME JOB_URL`; adoption requires matching exact query, RUNID and MAXREC. Terminal ERROR/ABORTED or expired jobs stop for review, with one bounded recovery described below. Completed native results from the earlier synchronous worker are reused unchanged. The source selection, six-stage membership/count verification and progressive quotas are unchanged.

For exact-ID measurement and AP requests only, a confirmed `ABORTED` descriptor containing `Maximum execution time` permits deterministic bisection of the requested IDs. A durable `NAME.split.json` records both child ID lists, the original query/limits/job URL, and hashes of the parent journal and descriptors **before** the active pointer is released. The failed job remains intact; its partial result is never used. Children run serially and resume their own saved jobs. Socket errors and running/uncertain jobs never trigger a replacement. A single-ID timeout, another terminal error, or a count/rank timeout still stops for review.

Every leaf retains its native VOTable and receipt. Local assembly requires exact, unique ID membership per leaf and identical field metadata/units across leaves. The assembled Parquet provenance is explicitly labelled `local_exact_id_batch_assembly` with component receipts; it is not represented as a native server VOTable. All split plans and failed/successful job evidence enter the partition checksum inventory. The original random-prefix selection, independent rank/population counts, AP association and sampling weights remain mandatory before a pair becomes visible. This recovers slow batches without changing the scientific sample or disk guards.

New exact-ID measurement requests omit server-side `ORDER BY`; rows are sorted by `random_index` locally and this operation is labelled in the Parquet acquisition metadata. Existing saved queries, including ordered ones, replay verbatim. Rank selection still uses the original ordered prefix and independent count proof.

During recovery of cell 63, the service contradicted its earlier `ABORTED` phase by returning `EXECUTING` together with a past end time and fatal execution-time error. Two reviewed ABORT requests returned HTTP 500. The single stalled job was archived locally, removed with DELETE (HTTP 303), and its absence confirmed by GET (HTTP 404). Only then was its exact-ID split released. Such an explicit retirement requires hash-bound deletion/absence receipts for the same job URL, the earlier ABORTED history, and the fatal timeout/end-time descriptor. A conflicting phase alone never releases a job. **The downloader does not automatically delete jobs.** The incident evidence is in `data/processed/gaia_structure_verification/remaining-cells/` and the partition's native checksum inventory.

Successful receipts now retain elapsed times and retry history. `active_request`, `request_metrics`, `last_partition_network_requests` and `last_verified_utc` make the bottleneck and useful progress inspectable without parsing console output.

The expanded plan keeps **at least 10 GiB free**. `scripts/configure_galaxy_download.py --reserve-gib 10` measures free space and retained acquisition files, then saves a fixed allocation after allowing for the **2 GiB** preview cap and a **2 GiB** planning cushion. StarHorse retains 1 GiB; Gaia receives the remaining acquisition budget. Gaia's write guard leaves 13 GiB free, protecting the shared floor plus the other two writers; StarHorse leaves 12 GiB. Every pending write is also guarded. The current 4,096-target plan has a conservative allowance of about **54.25 GiB**, including previous passes and native/typed/publication copies; it is not a measured final size. Existing data is never deleted automatically. [Persisted allocation](../data/processed/planning/parallel_catalogue_budget.json).

The older unstratified random-index attempt is retained as a separate, superseded checkpoint. Its 40,000-row response hit ESA's 60-second limit and was correctly rejected; later direct random-index requests timed out. Indexed spatial queries succeeded in the distant pilot. None of those partial results was activated.

The standard working directory reads `--coverage-quota 256 --quota 4096` from the saved profile. Explicit CLI values override those targets within disk limits. Custom directories keep conservative standalone defaults. Final targets can increase in place after committed files are verified; reductions are rejected. `state-before-q4096.json` preserves the old checkpoint, and `legacy_quota_per_stratum` retains the meaning of older partitions without a per-version quota. Legacy checkpoints migrate in place with an exact `state-before-coverage-v2.json` backup. Existing completed strata are hash-verified and reused. New versions use quota-specific file prefixes, while prior versions and their native files remain immutable in `partition_history`.

On enrichment, a new first-k rank query must contain the entire previous prefix unchanged. Only additional IDs are fetched from the main and AP tables. Their native values/masks/field metadata are appended to the earlier Parquet data after strict schema/unit checks. New Parquet acquisition metadata links to the prior file and its checksum; the evidence inventory includes all original VOTables and receipts. Counts, prefix completeness, exact AP association, revised `k/N` and `N/k` are verified before atomic replacement of the completed version. Interrupted or rejected upgrades leave the previous version usable.

## Completeness and verification

Each stratum requires matching before/after population counts; exactly `min(N, sample_quota)` unique rows in the correct sky cell and distance shell; increasing unique random ranks; and a separate count proving every eligible rank through the selected cutoff was returned. AP records must match all selected exact IDs. Every native value, mask and metadata item must survive its Parquet round trip. Source IDs must be unique across strata. A final manifest is published only after all 1,728 strata reach the final target, including genuinely empty strata. The separately labelled Rust preview can import any verified coverage checkpoint without activating it as Current.

Queries first find the ranked IDs using a bounded random-index ceiling, expanding that ceiling until the required count is present. Exact-ID requests then retrieve the larger measurement rows. This avoids sorting every measurement column over millions of parent rows and preserves the same first-k selection, verified by the independent rank count. Asynchronous query creation carries ADQL in a POST, avoiding URI-length limits. Creation POSTs are never blindly retried; the explicit synchronous fallback also uses a POST for long exact-ID requests. The [format contract](../schemas/gaia-structure-v1.json) records these invariants.

```bash
PYTHONPATH=src ./.venv/bin/python -m unittest discover -s tests -p test_gaia_structure.py -v
```

Tests cover the complete sky/distance tiling, early balanced coverage, coverage before detail, reuse of legacy dense strata, delta-only enrichment with immutable provenance, deferred failures, shell rejection, exact large identities, AP intervals, weights and resume without redownload. Rust tests import mixed quotas and verify refreshed snapshots while preserving older ones. Shared acquisition tests reject unit changes, missing/duplicate IDs, partial TAP errors, corrupt checkpoints and disk-cap/reserve breaches. `test_gaia_async.py` injects creation/redirect, poll, RUN, transfer, rename and receipt interruptions; checks resume without a duplicate job, parameter-bound adoption, one-job priority, native evidence publication and disk refusal before submission.

The [independent progress audit](../data/processed/gaia_structure_verification/progress.json) checks completed file hashes/units, exact AP identities, distance intervals, sampling weights and ICRS/Galactic geometry with Astropy. Its first verified stratum contains 256 records at 10,003.9–15,888.7 pc with 256 finite ordered 16th/84th percentile intervals. Thirty native parallaxes are negative and remain preserved as such; they are not the source of the model distance. This is a checked partial acquisition, not certification of 256 physical distances or a complete Galaxy sample.

The [coverage audit](gaia_galaxy.md) separately finds over two million already acquired distant pre-screened candidates held outside the nearby review. They remain a route to extending the precise geometric layer. The [Rust preview](galaxy_preview.md) now preserves the different distance method and achieved spatial coverage. Weighted density and highlights from Current, Hipparcos and exoplanet catalogues remain later work. The overview stays labelled as a survey/model-distance sample.

The Galaxy preview has a spatial render budget and radius controls up to 100,000 pc. It retains faint distant strata when budgeted, while the named catalogues preserve their original bright-sky and nearby selections.


## Deferred-request investigation and reuse of existing Gaia data

The [before/after queue review](../data/processed/gaia_structure_verification/deferred-review/report.json) began with 128 verified pairs, 117 sampled sky cells and 42 deferrals. Every historical deferral was HTTP 503; those older receipts did not retain the body. A new captured response explicitly reports **server overload: the maximum of 150 synchronous queued jobs was reached**. This diagnoses the captured rejection, rather than proving the cause of every historical 503. Previously failed count queries subsequently succeeded, so these failures do not establish that the stars are missing from Gaia.

Seven deferred pairs already had main measurements and AP evidence and needed only their final population count. The new queue recovers such work rather than postponing all deferrals until the end. Cached evidence is always hash/schema/count validated before commit; a cached filename is only a scheduling hint. No completeness test, measurement or uncertainty is skipped for speed. [ESA's extraction guide](https://www.cosmos.esa.int/web/gaia-users/archive/extract-data) describes the synchronous service's time limits; current service rejection details are recorded locally.

```bash
./.venv/bin/python scripts/review_gaia_coverage_queue.py
PYTHONPATH=src ./.venv/bin/python -m unittest discover -s tests -p test_gaia_structure.py -q
```

The earlier [catalogue overlap check](../data/processed/gaia_structure_verification/deferred-review/catalogue-overlap.json) found that the named Gaia view and model-distance preview were separate. Galaxy preview now [adds the existing reviewed 190,782-source core as a labelled layer](galaxy_preview.md#nearby-core-and-model-distance-layers), deduplicating exact Gaia IDs and preferring core positions on overlap while preserving both measurements and uncertainties. No additional core download is required. Model acquisition progress and weights remain separate; sky-only and otherwise held Gaia distances are not promoted.


### Live asynchronous migration verification

The [saved migration review](../data/processed/gaia_structure_verification/async-migration/report.json) records the first live run: all 150 previous verified partitions stayed identical, and a real worker interruption resumed the same AP job URL/RUNID to completion. The next two missing-cell pairs passed the existing population/rank/native/AP checks, increasing coverage to 152/1,728 pairs, 141/192 sky cells and all nine distance ranges, with 8,160 model-sample stars. Those are a checkpoint measurement, not a completion claim. The open Rust preview incorporated the updates automatically. Acquisition retains one outstanding local UWS job and the original disk limits. Offline checks passed 185 Python tests and 26 Rust tests; the independent progress audit remains available above.


### Concurrent StarHorse allocation

The original parallel allocation was 7 GiB Gaia + 1 GiB StarHorse with a 100 GiB common floor. It is superseded by the explicitly expanded [persisted allocation](../data/processed/planning/parallel_catalogue_budget.json), with a 10 GiB common floor and extra protection for concurrent writers. Historical snapshots keep their original receipts. Current's default is unchanged.

## Sampling review

The [sampling audit and controlled reconstruction test](galaxy_sampling_review.md) diagnose the two dense early patches and support the larger coverage target. Equal point quotas are not a density map: later population reconstruction must use N/k and distinguish unobserved pairs from empty populations. Native distance priors and uncertainties still constrain physical interpretation.

## Coverage-first scheduler v4 and rank-search hints

Scheduler v4 keeps an outstanding asynchronous job first. After it completes, missing distance bands and sky cells without sampled stars have priority. Within that coverage tier, **unvisited cell/range pairs precede enrichment of existing pairs**, including cheap eight-to-256 upgrades. Cached partial evidence is recovered before fresh work within the same tier; ties favour less-covered ranges and cells. Existing empty populations remain accounted for, while their directions can still be tried in another range for visible stars. Service cooldowns, at most one active UWS job and the requirement to finish the current coverage target before detail passes remain unchanged.

The first rank-query bound now uses the measured stratum population and a conservative hint from several verified prefixes: `median((max_rank + 1) * (N + 1) / k)`, with a factor-two sampling margin. This is a query-cost hint, not a population measurement, distance filter or completeness assumption. If insufficient, the bound still expands. Every result still requires exactly the count-proven first-k prefix, stable before/after population, exact unique IDs/AP joins, native units/metadata and unchanged previous prefixes.

Previously saved rank bounds are replayed in order before applying a new hint. This includes UWS journals without a downloaded result, preserving NAME/ADQL/job URL and avoiding duplicate submissions if the estimate changes after interruption. Old native versions and their hashes remain intact. Migration records `state-before-priority-v4.json`; source selection and quotas remain 256, 1,024 and 4,096.

The update passed **207 Python tests**. A sparse-rank control needed three rank queries with the original bound and one with the hint, selecting identical IDs; replay with another hint required no network requests. Fault injection resumed an interrupted rank job with its exact URL/query after the hint changed. Tests also cover unvisited-pair priority over cheaper enrichment, missing directions, empties, cooldowns and all existing completeness/disk failures. These are control results, not a guaranteed service speedup.

[Latest verified coverage inventory](../data/processed/gaia_structure_verification/coverage-priority/report.json) · [Native unit/coordinate audit](../data/processed/gaia_structure_verification/coverage-priority/native-audit.json). These are pinned checkpoints; the background download continues. Marginal coverage of 192 directions and nine ranges does not mean all 1,728 joint pairs are covered. Stars remain the primary viewer layer, and Current remains the startup default. The common free-space floor remains **10 GiB**, with Gaia's additional writer reservations intact.
