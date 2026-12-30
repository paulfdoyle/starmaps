# Gaia coverage gaps and a larger survey sample

**Updated Galaxy overview plan:** use the [spatially stratified acquisition](gaia_structure.md), which samples both sky cells and distance ranges. The simple random-index trial below is retained as a separate statistical acquisition utility and a superseded checkpoint, rather than the Galaxy-structure dataset currently being downloaded.

The largest gap in the current External view is our **acquisition/review selection**, rather than a shortage of Gaia measurements. The app's approved Gaia core has 190,782 nearby records. Its radius slider cannot display distant rows that have no approved Cartesian positions in that cache.

An [audit of all 4,858,776 acquired records](../data/processed/gaia_coverage_review/report.json) finds **2,193,111 additional records outside the nearby sample** with positive parallax/error, native SNR ≥10, an explicit clear astrometric flag, standard origin/code, matching winning identity and 0 <RUWE ≤1.4. Of those, **1,470,409 have SNR ≥100**. These are pre-screened candidates; the complete goodness-of-fit, blending, covariance and tentative-bias review still needs extending to them. They have not been silently promoted to the existing precision core.

```bash
./.venv/bin/python scripts/review_gaia_coverage.py
```

This verifies the immutable normalized table's checksum, counts all its records and checks fresh exact-ID Gaia evidence for Orion. The original source catalogue and active default remain available.

## What happened to Orion

| Stars | Gaia evidence | Current Rust behaviour |
| --- | --- | --- |
| Betelgeuse, Rigel, Bellatrix, Alnilam, Alnitak | Separate very-bright astrometry; position-only solutions with no parallax | Restored in Sun sky through [VBS](gaia_vbs.md), with labelled Hipparcos V fallback; no invented 3D position |
| Saiph candidate | Parallax 3.69318 ±0.28810 mas, SNR 12.82; clear flag | Already in Sun sky; outside the ≥10 mas nearby cut and below the SNR100 precision policy |
| Mintaka candidate | Parallax 12.97216 ±2.30462 mas, SNR 5.63; unreliable flag, RUWE 3.35, GOF 22.47 | Already in Sun sky; fails nearby SNR10 acquisition and precision checks |

For Saiph, direct inversion gives about 270.8 pc; the native GSP-Phot model estimate is 248.2 pc. They are different estimates with different assumptions. Mintaka's naïve inverse value is 77.1 pc, but its flagged astrometric solution and model estimate of 191.4 pc demonstrate why blindly inverting every positive Gaia parallax would misplace some stars. These associations retain the earlier component/crossmatch caveats.

Gaia's precision and coverage vary by brightness, crowding and processing product. The [official VBS description](https://gea.esac.esa.int/archive/documentation/GDR4/Gaia_archive/chap_datamodel/sec_dm_bright_stars/ssec_dm_bright_source_astrometry.html) explicitly describes the reduced precision and missing Alpha Centauri A/B solutions. A general preference for Gaia cannot supply measurements absent from a particular published solution.

Run the updated native sky view and press H for Orion:

```bash
cargo run --release --locked -p starmaps-app -- --catalogue gaia-dr4 --view sky
```

## Larger sample and disk limits

The new downloader starts with **1,000,000 rows satisfying `0 <= random_index < 1000000`**, without a magnitude, parallax, distance or quality filter. Gaia documents `random_index` as a random permutation intended for representative smaller subsets and visualization. This avoids limiting the acquisition to the Sun's neighbourhood or selecting only the first sky region. It samples Gaia's observed population; it cannot represent every physical Galactic star or guarantee an object in every tiny sky cell. [Native field definitions](https://gea.esac.esa.int/archive/documentation/GDR4/Gaia_archive/chap_datamodel/sec_dm_main_source_catalogue/ssec_dm_gaia_source.html).

```bash
# Start or resume the initial million-row sample:
./.venv/bin/python scripts/download_gaia_galaxy.py
# Explicit later expansion; reuses the first million native partitions:
./.venv/bin/python scripts/download_gaia_galaxy.py --rows 2000000 --max-workspace-gib 16
```

Rows must be a multiple of 10,000; the default operational guard stops above ten million. The same workspace reuses verified partitions, and each published sample stays immutable. Increasing the target extends the random-index interval, so previously downloaded rows remain part of the sample. This is separate from deduplicating overlaps with the existing bright/nearby catalogues during a later import.

The initial disk check found about **175 GiB free**. Defaults impose an **8 GiB cap across the new workspace and its published candidates**, and retain a **100 GiB free-space reserve** on both volumes. A conservative million-row estimate allows about 6 GiB including raw, typed and publication copies; actual sizes are recorded after each partition. Every request is capped at 64 MiB with a 10,001-row limit; pending conversion/publication space is checked before writing. Hitting a budget preserves the verified checkpoint and stops rather than filling the disk. Existing catalogues are outside this new allocation and are never deleted automatically.

A first 40,000-row request hit ESA's 60-second execution limit and returned a trailing TAP error. It was rejected, retained as diagnostic evidence and never counted as downloaded catalogue data. The operational partition size was reduced to 10,000; reaching an HTTP success code alone never establishes a complete partition.

The workspace is [`data/raw/in-progress/gaia-galaxy-dr4-v1/`](../data/raw/in-progress/gaia-galaxy-dr4-v1/); `state.json` reports verified rows, target, phase, disk budget and any published snapshot. The current download log is [`gaia-galaxy-download.log`](../data/raw/in-progress/gaia-galaxy-download.log). File transfers restart at a partition boundary after interruption; byte-range transfer resumption is not implemented.

## Preservation, verification and the external map

All 37 requested native columns are retained in original VOTables and metadata-bearing Parquet: exact source/solution/random IDs; ICRS J2017.5 TCB directions; proper motions; parallax/errors/SNR; G/BP/RP; warning flags, origins/winning IDs and fit diagnostics; Galactic coordinates; classification probabilities; and native `distance_gspphot` in pc. Masks, field descriptions, units, query/HTTP timestamps and checksums remain attached.

The native GSP-Phot distance is a model-derived estimate under a single-star assumption, distinct from geometric parallax. It is retained for a later explicitly labelled distance tier, without granting automatic precision-core eligibility. Unknown distances remain sky-only. The sample can include nonstellar source records; classification probabilities are preserved rather than silently deleting them or claiming every row is a confirmed star.

Completeness requires each partition to contain every integer random index in its declared interval exactly once, exact positive source IDs, both full selection counts, no duplicate IDs across partitions, native unit scales and successful Parquet value/mask/metadata round trips. TAP overflow and malformed responses fail verification. A file lock prevents concurrent writers. Publication copies verified files into an immutable snapshot with per-file hashes; the app is not switched to a partially downloaded sample.

```bash
PYTHONPATH=src ./.venv/bin/python -m unittest discover -s tests -p test_gaia_galaxy.py -v
```

The tests cover exact IDs above 2⁵³, null/negative parallax preservation, missing/duplicate indices and IDs, units/epoch failures, pending-write disk caps/reserves, complete mocked publication, resume without redownload, expansion that preserves the previous snapshot, and corruption rejection.

The next rendering stage is to review the newly acquired distance estimates and the already acquired distant precision candidates, then create a separately selectable Galaxy layer with bounded resident/render counts, larger spatial scales and catalogue-membership highlighting. A complete Gaia catalogue is itself an incomplete survey of the Galaxy, especially through dust and crowded regions. Exoplanet sources remain in the [catalogue queue](catalog_queue.md); this acquisition focuses on expanding the Gaia base first.
