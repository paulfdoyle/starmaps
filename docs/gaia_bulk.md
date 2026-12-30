# Gaia bulk Parquet downloader

`scripts/download_gaia_bulk.py` downloads Gaia DR4 files from the official CDN, verifies them, samples complete sky cells locally and publishes the existing native format for the Rust viewer. It makes no AI calls. Current remains the application's startup default.

## Benchmark and selection

The bounded pilot uses the smallest complete level-2 cell in each of the 12 base HEALPix faces: cells 0, 21, 42, 63, 68, 90, 111, 122, 142, 157, 175 and 181. Its main-source and AP files total approximately 6.76 GiB. The cumulative transfer cap is 8 GiB. This is a geographically spread pilot selected for low transfer cost; its speed is not an all-sky throughput guarantee, particularly in dense regions of the Galactic plane.

The pilot accounts for all nine distance ranges in each complete cell. It scans every row in the listed files, applies the existing positive GSP-Phot distance and star-probability >=0.9 selection, and retains the first random-index prefixes. Population counts cover the complete cell, not a row-group or a single subregion. Consequently, the existing N/k sampling weights remain meaningful within each completed stratum.

The benchmark compares completed 256-star-per-range sampling throughput with the measured TAP baseline. It includes file transfer, full-file checksums, Parquet decoding, row-count/identity checks, sampling, unit/epoch checks and uncertainty association. Original cold cell times are retained across restarts. The switch gate also uses the elapsed pilot time including its validation pause, preventing cached reruns from falsely claiming a speedup. At least one existing TAP sample must agree in every pilot cell. A 25% margin over the TAP baseline is required.

## Running without AI supervision

From the repository root:

```bash
./.venv/bin/python scripts/download_gaia_bulk.py plan
./.venv/bin/python scripts/download_gaia_bulk.py benchmark
./.venv/bin/python -u scripts/download_gaia_bulk.py run
./.venv/bin/python scripts/download_gaia_bulk.py status
```

`run` refuses to start without a successful, verified-faster benchmark. The worker shares the old downloader's workspace lock. Network failures retry with backoff; interrupted files resume with checked HTTP byte ranges. Verification failures stop with a saved diagnostic instead of publishing suspect stars. Restart the same command to resume. The computer must remain awake and connected for transfers to progress.

The 64 GiB cumulative network allowance used for the initial trial has been removed. Ongoing acquisition has **no cumulative transfer cap**. `--transfer-limit-gib N` remains an optional allowance for a deliberately bounded run; the benchmark defaults to 8 GiB. Restarting never resets the received-byte counter.

Each HTTP file request now makes a full retained-data reservation before transfer. During its 4 MiB blocks, conservative byte accounting enforces that reservation and live filesystem free-space checks enforce the writer reserve, with 2 MiB metadata headroom. It no longer walks the whole retained directory after every block. Processing and publication still perform full budget checks. Retries rescan and reserve the exact remaining file size, while checksums and byte-range checks remain mandatory. This assumes the existing exclusive catalogue-writer locks; it does not introduce parallel unbudgeted writers.

An **8 GiB temporary raw-file cache** and the saved retained-data allocation remain enforced. The allocation is refreshed from available disk space while protecting the **10 GiB minimum free space**, concurrent writers and preview writes; the current writer reserve is 13 GiB. Raw cache eviction permits the downloader to stream substantially more data than fits in that cache. The full source/AP input inventory is approximately 876 GB (816 GiB) of network data; selected native measurements are retained instead of a full input mirror.

## Coverage-first queue

The bulk worker recalculates its queue after every verified cell, using actual remaining source **and** AP bytes. It does not use TAP query-count estimates or prepend the pilot cells to every pass. The order is:

1. Sky cells with no accounted distance ranges.
2. Missing cell/range pairs in partially sampled cells.
3. Earlier small prefixes below the 256-star coverage target.
4. Later 1,024/4,096-star detail upgrades.

Within each stage, locally available work comes first. Other cells are ranked by remaining bytes per coverage gain, with extra weight for the distance ranges and HEALPix base faces with fewer accounted pairs. Partial files and processed spools reduce the estimated cost. Fully sampled small or empty populations are already accounted for. Candidate cells are re-ranked after each publication, so the order adapts as gaps close. A deliberately bounded `run --cells ...` restricts the run to those cells.

The cost estimate is a scheduling hint: cached or partial data still undergo every checksum, native-unit, complete-cell population, prefix and uncertainty check. Sampling definitions, measurements, uncertainty intervals and N/k weights do not change. The partial files of a deferred expensive cell remain resumable. Restarting also skips unnecessary rewrites of modern bulk candidate proofs; only older entries missing those proofs are migrated.

`bulk-v1/priority.json` records the queue, target, missing shells, expected pair gain and remaining transfer bytes. `status` includes it, while `run.json` and the live checkpoint identify the chosen priority. These local reports make no network queries. The preview continues to refresh automatically on verified publication, with individual stars visible and Current as the startup default.

## In-app transfer meter

The sidebar and download window show cumulative bytes received, a recent approximately 30-second average in MiB/s, remaining planned input bytes, a remaining-download ETA, a current-cell transfer ETA, and disk free space. Optional bounded runs show their explicit allowance and an ETA to that allowance instead. The live counters are published locally at most once per second, plus phase changes, and use the app's existing five-second progress polling. They make no extra Gaia requests and do not change the catalogue fingerprint or trigger a star reimport.

ETAs estimate transfer time at the recent rate, not time to scientific completion. Processing and verification can add time. Zero-rate, paused, idle, failed and stale snapshots suppress estimates. A fully transferred cell is labelled as verifying until publication completes. Legacy and temporarily invalid telemetry leave the verified star scene usable.

Completed raw cache files may be evicted only after their processed checkpoint is durable. Official checksums, original schema metadata, source URLs and selected native measurements remain. Existing catalogue files and committed versions are never overwritten. An unfinished typed file left by the failed TAP worker is archived byte-for-byte before the bulk route uses its destination filename.

## Verification and provenance

- Official file-size and checksum inventories must have identical entries. Their source/AP region sets must form a complete, nonoverlapping all-sky tiling.
- Downloads must have the expected length and official MD5 checksum; local SHA-256 receipts protect resume and publication. Partial or changed files are never promoted.
- Every Parquet row group is read. Source IDs must be unique, ordered, within the declared region, and nonoverlapping between files.
- VOParquet's embedded VOTable metadata supplies units, descriptions, UCDs and release information. No astronomical unit is guessed or silently rescaled. Full original XML metadata is preserved.
- All 37 main-source fields and eight AP fields are retained for selected stars, including parallax errors and GSP-Phot median/lower/upper distances. Missing or invalid intervals remain stored and follow the existing Rust 3D-hold policy.
- Existing TAP population counts, ordered source-ID prefixes, measurements and uncertainty records must agree. TAP empty strings and Parquet nulls can both encode missing text; their original representations are retained and these equivalences are counted explicitly. Other discrepancies stop the switch.
- Only a fully verified complete cell is eligible for publication. Unvisited cell/range pairs are published before upgrades. Up to 4,096 candidates per pair are retained locally so later 1,024/4,096 passes do not redownload the sky.

The measurement schema and file prefixes are unchanged. The updated Rust importer supports both legacy TAP evidence and explicit bulk evidence. For bulk samples it checks the official file inventories, full-cell region coverage, population totals and an independently stored candidate file against each published random-index prefix. Shared evidence is hashed once per import, with conflicting checksum declarations rejected. Bulk counts are never represented as TAP responses.

Rebuild/restart the viewer once to load this importer update; subsequent verified samples refresh automatically. Normal startup still selects Current:

```bash
./target/release/starmaps-app
```

Select Galaxy preview or press F4. Sampling remains partial even when every cell/range pair is represented; GSP-Phot distances are model estimates, not certified true positions.

## Files and tests

Workspace: `data/raw/in-progress/gaia-structure-v2/bulk-v1/`. `benchmark.json`, `run.json`, `transfer.json`, `priority.json` and `last-error.json` describe the experiment, current work, cumulative transfer, coverage queue and any pause. `cells/` and `spool/` contain verified processing checkpoints; `cache/` contains bounded temporary raw files. Final selected native Parquet and checksum-linked receipts are published alongside the older TAP partitions in the parent workspace.

```bash
PYTHONPATH=src:tests ./.venv/bin/python -m unittest test_gaia_bulk test_gaia_bulk_schedule -q
```

Tests cover interrupted HTTP-range recovery, checksum refusal, byte/disk limits, native units and masks, exact large IDs, complete-cell counts and prefixes, missing AP rows, duplicate IDs, corrupted checkpoints, immutable previous versions and archival of unfinished TAP output. Existing importer and renderer tests also apply to the unchanged native format.

Scheduling tests cover missing cells/pairs before enrichment, weaker-range/face tie priorities, partial and local work, repeated re-ranking, small/empty populations, bounded cell selection, deterministic ties and avoiding redundant proof migrations.

Official references: [bulk repository and access](https://gea.esac.esa.int/archive/documentation/GDR4/Gaia_archive/chap_archive/sec_cu9arch_changes_compared_with_previous_version/ssec_cu9arch_bulk_download.html), [region partitioning](https://gea.esac.esa.int/archive/documentation/GDR4/Catalogue_consolidation/chap_cu9cva/sec_cu9cva_ingestion/ssec_cu9cva_ingestion_partitioning.html), [native VOParquet format](https://gea.esac.esa.int/archive/documentation/GDR4/Catalogue_consolidation/chap_cu9cva/sec_cu9cva_ingestion/ssec_cu9cva_ingestion_format.html).
