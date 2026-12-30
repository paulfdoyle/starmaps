# Catalogue acquisition plan

Status: updated 23 December 2026. BSC, [Hipparcos acquisition](hipparcos_downloads.md), the [first normalized format/Rust importer](normalized_catalogue.md), and the [bounded Gaia downloader](gaia_downloads.md) are implemented. Gaia's full G ≤12 and nearby SNR ≥10 selections are verified as a separate raw candidate; Gaia v2 normalization and its streamed Rust importer are also verified; Tycho adapters remain pending. Known Gaia job URLs/checkpoints support resumption; byte-range transfer and unknown-submission discovery are not implemented. Candidates do not change the active app catalogue. See the [full catalogue queue](catalog_queue.md).

## Catalogue roles and acquisition order

Use complementary catalogues, not a single replacement file. More records do not imply more naked-eye stars, reliable distances, or distinct physical stars: a source may represent several components, and different catalogues can measure the same object.

| Source | Role | Acquisition | Acceptance before use |
| --- | --- | --- | --- |
| BSC5P, `V/50/catalog` | Bright-star identity, V photometry and component/variability context | Existing full HEASARC export and candidate snapshots | Existing 9,110-HR completeness checks; preserve unresolved photometry decisions |
| Hipparcos, `I/239/hip_main` | First larger dataset and photometric/astrometric reference | Full documented source export, or explicit VizieR table with all fields and verified response status | 118,218 source records; unique HIP IDs, units, masks, component and variability fields. Do not assume HIP IDs are contiguous |
| Hipparcos new reduction, `I/311/hip2` | Optional astrometric update | Separate adapter and snapshot, joined by HIP with coverage report | Validate its own schema/count; retain original photometry and both astrometric measurements |
| Gaia DR4, `gaiadr4.gaia_source` | Main expansion of the 3D population and deeper sky | Asynchronous, partitioned TAP selections; selected columns | Release-specific schema, complete query results, source identity and selection audits |
| Tycho-2, `I/259/tyc2` | Optional wider sky coverage and independent bright/deeper-sky checks | Published multipart files with ReadMe/index, or bounded table partitions | 2,539,913 main-catalogue records; unique three-part TYC keys, partition coverage, native BT/VT units and flags; count supplements separately |

ESA documents the Hipparcos and Tycho-2 sizes. These counts describe source catalogues, not the number of distance-qualified renderable stars. [ESA catalogue overview](https://esdcnews.esac.esa.int/news/2020-12/). Tycho's native BT/VT photometry and astrometric conventions need their own adapter; VT is not automatically Johnson V. [Tycho-2 guide](https://archive.eso.org/ASTROM/TYC-2/docs/guide.pdf).

Recommended implementation sequence: full Hipparcos adapter, bounded Gaia adapter, then optional Tycho-2. Keep the existing BSC path working throughout. Defer APASS, spectra, time series, images and per-object SIMBAD enrichment until a concrete requirement needs them. A catalogue download is a separate activity from crossmatching or choosing display photometry.

## Gaia release and selection decisions

As checked on 23 December 2026, Gaia@AIP serves DR4, released on 2 December. Its roughly 400 TB total includes many products unnecessary for a star renderer; that is not an estimate of our selected source-table download. [DR4 overview](https://gaia.aip.de/files/cms/data/gdr4/).

Use a pinned DR4 adapter for new work. Retain DR3 as a separately named optional adapter for reproducibility, never as an automatic fallback. The DR4 schema has additional origin/reliability fields, and names differ from DR3—for example `astrometric_params`. Fetch and store live schema metadata before submission, compare required types/units, and fail clearly on incompatibility. Read `ref_epoch` from the records; do not assume J2000 or a previous release's epoch. [DR4 source schema](https://gaia.aip.de/metadata/gaiadr4/gaia_source/).

Build two independent selections:

- **Deeper solar sky:** initial G ≤ 12 selection, with positions and photometry even when distance is unknown. The full selected query has now yielded 3,052,346 rows; it is not a V=12 sample. Raise the limit only after counting and measuring the previous tier.
- **Nearby 3D population:** initial measured `parallax >= 10` mas, without a Sun-apparent-magnitude restriction. This corresponds to an inverse-parallax estimate of at most 100 pc; uncertainty, selection effects and reliability mean it is not a physically complete 100 pc census. Faint nearby stars matter for the external view and future views from another star.

The saved [sky query](plans/gaia_dr4_sky_g12.adql) and [nearby query](plans/gaia_dr4_nearby_100pc.adql) are **unsubmitted query templates**, not implemented downloader commands. They retain reliability/origin fields rather than silently filtering all problematic measurements at acquisition. Obtain counts before retrieval; partition either query further when needed. Download the two selections into separate snapshots, then deduplicate by release-qualified source ID during normalization.

Neither selection guarantees only stars: retain source classification evidence and define a later stellar-selection policy. Neither is sufficient for a sky from an arbitrary relocated observer. Such a dataset needs a sufficiently deep spatial population around the permitted observer region, with a stated magnitude/volume selection function.

## Download protocol

Keep acquisition in Python initially, extending `scripts/download_catalog.py` with independent adapters. The existing astronomy tooling provides a useful correctness reference while Rust owns the later batch processing and runtime. Rewriting HTTP first would not remove the current per-frame rendering limits.

Each adapter must expose planning, fetching/resuming, verifying and snapshot publication as separate operations. Planned command capabilities are `list`, `plan`, `fetch`, `resume` and `verify`; only the existing BSC acquisition CLI is available today. A plan must show release/table, exact selection, columns, expected rows where available, partitions, estimated bytes with uncertainty, output location and disk budget before it fetches records.

For Hipparcos/Tycho, save source documentation and native exports with the data. A bulk text export plus its byte-by-byte ReadMe preserves meaning; a generic CSV alone does not. The 8 MiB BSC transport limit is source-specific and must not be copied unchanged to a million-row adapter. Stream large sources to disk, then parse in bounded batches.

For Gaia, use asynchronous TAP jobs with saved job URLs, queries and state. AIP documents resumable job handling and splitting selections by sky position or indexed ranges; its scripted path uses an API token. Configure credentials outside manifests and logs when needed. [Scripted TAP access](https://gaia.aip.de/cms/services/scripted-access/). The initial renderer needs the source table, not DataLink spectra or epoch products. Access methods differ by product; never recursively mirror the whole release. [Download routes](https://gaia.aip.de/cms/services/download/).

Proposed job lifecycle:

1. Fetch service capabilities, schema and limits; record metadata and intended selection.
2. Obtain selection/partition counts. Begin with a small deterministic fixture, clearly marked as a sample; a `TOP` sample cannot pass full-selection completeness.
3. Use disjoint half-open RA partitions `[lo, hi)` over `[0, 360)` as the simplest initial strategy, subdividing dense partitions. Record invalid/null-coordinate source counts separately. Later use a documented HEALPix partition scheme; do not assume a source-ID bit layout carries unchanged across releases.
4. Persist a submitted job's URL before waiting. On restart, reattach to that job rather than automatically submitting a duplicate. Handle completed, failed, aborted and expired jobs explicitly.
5. Stream results to `.part` files. Resume HTTP byte ranges only if the service supports them and the entity validator still matches; otherwise restart just that partition. Retain exact original result bytes.
6. Require successful service/query status, no overflow/truncation, declared-table identity, valid field types/units, expected count and unique keys. A successful HTTP response alone is insufficient. Verify counts per partition, disjoint membership and the complete partition union.
7. Publish the immutable snapshot by rename after verification. Save progress at the partition level; bounded retry/backoff and service concurrency limits are independent of local CPU thread count.
8. Delete/archive only our completed remote jobs after local data and provenance are verified. Preserve enough information to reproduce an expired job. Never alter other jobs in the user's account.

Start with one or two concurrent archive jobs, then respect the service's advertised limits and observed failures. Parallelize local processing more aggressively only after the data is local. For a substantially larger selection, compare TAP partition cost with documented bulk files; bulk acquisition still needs a bounded file inventory and available-disk check.

## Snapshot and completeness contract

Proposed layout under `data/raw/candidates/<catalog>/<snapshot>/`:

```text
manifest.json             # source/release, selection, counts, files, checksums, attribution
schema.*                  # original service schema / source ReadMe and our field mapping
query.adql                # exact query, when applicable
partitions.json           # complete planned partition inventory and final outcomes
raw/part-*                # native responses; no replacement of source measurements
verification.json         # counts, uniqueness, masks, units, overflow/coverage results
```

Keep in-progress job state outside finalized snapshots. Manifests include requested/final URLs, retrieval time, source revision/ETag where available, software/schema versions, coordinate frame/equinox/epoch semantics, band definitions, explicit units, null representation, compression, selection limits, attribution and every file checksum. Save the original metadata alongside normalized metadata. IDs must remain integers or exact strings—never floating-point JSON numbers passed through JavaScript. Retain Gaia release plus source ID, HIP, HR, HD and multipart TYC identities separately.

Three different checks must stay distinct:

- **Transport completeness:** all bytes/partitions received without truncation.
- **Selection completeness:** all records satisfying the declared source query/export are present exactly once.
- **Astronomical completeness:** the underlying survey and selection represent the desired population. Source limitations, unresolved multiples, missing bright sources, quality cuts and magnitude limits prevent inferring this from a row count.

This contract replaces neither the 180-entry scientific review nor its unresolved decisions. It makes later investigation reproducible.

## Normalize separately for both views

Raw snapshots feed a versioned normalized dataset, then a smaller render cache. Use partitioned Parquet with explicit schema/units/frame/band metadata for normalized measurements, and Arrow IPC or a versioned packed cache for runtime batches. Preserve null masks and 64-bit identifiers across Python/Rust round trips. Arrow has an established Rust implementation. [Arrow Rust documentation](https://arrow.apache.org/rust/arrow/).

Store identities, astrometry, photometry, distance estimates, crossmatch associations and component/system relationships as distinct tables. A photometric measurement needs band, value, uncertainty/flags, epoch/statistic if known, source record and component/system scope. A distance estimate needs method, uncertainty, source and quality disposition. Do not assign distance zero or an arbitrary radius when unknown.

Keep raw negative/zero parallaxes; they can coexist with valid sky directions. For 3D, initially allow inverse parallax only under an explicit high-signal-to-noise policy; retain rejected measurements and mark position unavailable. Add release-compatible posterior distances later, with provenance. Do not treat every positive parallax as precise or apply a correction from another Gaia release automatically.

Crossmatch before building a combined runtime population: use identifiers and release-appropriate published associations where available, propagate positions to a common epoch, retain component scope and ambiguous/unmatched candidates. Do not simply concatenate catalogues or choose the nearest sky point. Preserve unmatched bright stars. A generic derived `mag` field must never silently combine V, Hp, VT and G.

The naked-eye preset continues to use the current V policy until deliberately replaced. A deeper G-selected survey layer must state its band and have an explicit policy for bright-star overlays and any validated transformations. Geometric rendering prototypes can precede that photometric decision; scientifically labelled combined sky releases cannot.

## Next implementation ticket

Hipparcos acquisition, normalization and first Rust import are verified. Gaia's schema/count/partition, space-guard and known-job checkpoint implementation is now tested, including live metadata/count and two-record transport checks. The requested acquisition uses the full G ≤12 selection and the explicit parallax ≥10 mas, SNR ≥10 nearby selection. Source-ID partitions avoid the live ESA service’s execution limit on RA-only data queries. The selected full Gaia downloads now pass verification, and the [quality review](gaia_quality_review.md) defines a separate 190,782-source nearby static 3D core with complete diagnostics. The [Gaia v2 normalizer and Rust adapter](gaia_normalization.md) now preserve every held measurement and independent sky eligibility under that versioned policy. Catalogue versions remain separately selectable. Tycho-2 follows if it fills an identified coverage need.

Acceptance includes interrupted/resumed jobs without duplicate submissions, missing partitions, overflow responses, changed schemas, wrong units, duplicate IDs, expired jobs, masked astrometry/photometry, exact ID preservation, and unchanged active catalogue inputs. The downloader must not require every star to have a distance. Live smoke tests are small and explicit; ordinary automated tests remain offline.
