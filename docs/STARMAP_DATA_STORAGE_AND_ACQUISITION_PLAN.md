# StarMap — MoveSpeed storage, retrieval and acquisition plan

**Revision:** 2026-12-29, following the owner's storage direction.  
**Purpose:** make source acquisition, migration, retrieval and runtime preparation explicit within the [staged project plan](STARMAP_STAGED_PROJECT_UPDATE_PLAN.md).  
**Policy:** MoveSpeed is the main home for authoritative data stores and retained raw material. The internal SSD prioritises the application and bounded, rebuildable runtime working data.  
**Current work:** planning and read-only review only. Formatting, migration, deletion, writer restarts, bulk acquisition and installed-app control are not performed by this change.

## 1. What changes in the project plan

Performance testing already has a detailed stage/matrix. Storage now needs an
earlier, concrete gate: **make MoveSpeed ready → inventory and verify copies →
repoint stores/writers/readers → prove retrieval and application performance →
retire old copies deliberately**. This precedes new bulk acquisition and final
runtime layout decisions. UI design/review can continue independently.

The earlier plans named candidate surveys; they were not a verified new download
queue. The target register below records existing holdings separately from
unfinished jobs and new scientific products. Naming a source does not start a
download or establish a precise byte/row inventory.

## 2. Current evidence and its limits

- The read-only disk inventory during this review shows the roughly 4.1 TB
  MoveSpeed device, without a mounted target volume. Formatting is being handled
  separately; do not infer its final name, filesystem, UUID or readiness yet.
- At that snapshot the internal data volume had about 39 GiB free and Samsung_T5
  about 27 GiB free. These are transient figures, not budgets or a migration-size
  census. Plan copy/conversion peaks before writing.
- A [previous MoveSpeed cable retest](../datasets/storage-reviews/move-speed-20261228/cable-retest/comparison.json)
  recorded about 368 MB/s reads and 371 MB/s writes on a 256 MiB temporary-file
  round trip. It predates the new format, is not a cache-cold/random-I/O app
  benchmark and cannot establish the new filesystem's performance.
- Many adapters, native publication pointers and cached locators still use
  `/Volumes/Samsung_T5/...`. Examples include galaxy images, SGA, GLADE,
  stellar bulk downloads and publication scripts. A single path change is not
  a complete migration.
- Some saved status/queue files disagree or are old. The galaxy expansion queue
  still calls SGA a candidate, while its native publication is already held.
  The XP bulk snapshot reports 40/42 products at a December 26 timestamp; some
  continuous supervisors report a later storage pause. Reconcile sealed proofs
  and live process ownership before treating a job as running or incomplete.

## 3. Storage tiers and ownership

All authoritative stores, including queryable scientific databases, belong on
MoveSpeed. Local runtime copies are explicitly derived, replaceable and bounded.
Small source manifests, schema definitions, fixtures and documentation remain
with the project; they are not another bulk data store.

| Data class | Main home | Internal SSD policy |
| --- | --- | --- |
| Original catalogue files, FITS/HDF5/CSV, retained responses and source documents | MoveSpeed `sources/` | Remove bulk local copies only after verified migration; retain small fixtures/manifests |
| Verified native/typed scientific products, Parquet and scientific DuckDB/SQLite registries | MoveSpeed `catalogues/` | No automatic complete mirror; project metadata points to logical products |
| Original survey JPEGs, image receipts, rover panoramas/terrain and ephemeris archives | MoveSpeed `observations/` / `domain-assets/` | Cache only needed thumbnails, selected assets and explicitly chosen offline packs |
| Download partials/checkpoints and conversion scratch | MoveSpeed `staging/` / `work/` | No silent bulk fallback to internal SSD when MoveSpeed is absent |
| Complete derived spatial/search/shape publications and rebuild recipes | MoveSpeed `runtime-publications/` | Keep compact roots/search pages/visible spatial cells locally according to measured working set |
| Hot native-detail/shape/texture caches and Home assets | Derived from MoveSpeed, with local cache ownership | Priority use of internal SSD; byte budgets, eviction, checksums and offline/readiness state |
| Saved views, investigation settings and lesson records | Small durable user-data location; export/backup with project data as appropriate | These are user work, not an evictable cache; keep small and independent of large source files |

The names above describe roles, not directories created during this review.
Record the final mounted volume by its persistent identity and a verified
project marker. The displayed label may be `MOVE SPEED` or something else;
do not hard-code a guessed spelling or transient `/dev/diskN` identifier.

Use a shared storage-location configuration for tools and Rust readers:
logical dataset/product ID → version/checksum → relative path under a configured
volume. Migrate each existing adapter to this resolution incrementally. Preserve
original scientific/provenance records; publish revised location metadata or
a new derivative rather than text-replacing old paths inside historical evidence.

## 4. Migration sequence — an early project workstream

| Step | Work | Exit evidence |
| --- | --- | --- |
| M0 — ready target | Wait for the formatting task; inspect final mount/UUID/filesystem, available bytes and required file/locking/atomic-publication behaviour | Readiness receipt; no directory creation under an absent mount; bounded authorised filesystem test |
| M1 — inventory | Enumerate Samsung stores and additional internal raw/bulk stores; classify canonical, derived, partial, database, link and user-created data | Source/destination plan, physical bytes, checksums/proof references, owners, dependencies, expected copy/working-space peak |
| M2 — copy sealed data | Copy immutable sealed products to a staging destination; verify hashes, sizes and complete inventories | Per-store verification receipt, preserved source, no early deletion |
| M3 — consistent writable stores | Coordinate each writer; checkpoint/close or use a supported backup method for mutable databases, WALs and in-progress queues; transfer resumable state without source/version mixing | Consistent database checks and matching queue/partial-file identities; no unsynchronised live database copy |
| M4 — switch locations | Atomically publish verified location mappings; update adapters, database file references, image locators and application publications; retain previous mappings for rollback | New readers resolve the same products on MoveSpeed; native IDs/row counts/image hashes unchanged; writer probe targets MoveSpeed only |
| M5 — qualify retrieval/runtime | Run the matrix in section 7 with separate derived caches and report the new filesystem/storage conditions | Cold/warm lookup and actual-data navigation/detail/arrival results; offline/unplug recovery; no unexplained regression |
| M6 — retire old copies | Produce a reviewable duplicate/obsolete-store list after accepted verification and cutover; remove source copies only within the authorised relocation scope | Reclaimed-space receipt, no remaining live Samsung/internal-raw dependency; rollback/backup decision recorded |

Immutable stores can be copied while unrelated work continues. Writer cutover
must be coordinated so a supervisor does not immediately recreate the old store.
Respect STOP/scientific blockers. Do not silently resume an acquisition merely
because a larger drive becomes available.

Check symlinks, hardlinks, database external-file references, installer/removable
volume wording, scheduled jobs and absolute paths in active manifests. If a
temporary compatibility link is used, verify its destination exists and record
its removal plan; never construct a fake Samsung mount directory.

The installed app remains untouched while its hold is active. Use fixtures,
independent readers and offscreen review builds first. Record native GUI and
installed-launch migration checks as pending until that work is authorised.
Do not delete the currently needed source before those dependencies are resolved.

## 5. Retrieval and optimisation pipeline

For every source, define the path all the way to a useful frame:

**Source → resumable external staging → verified immutable native product →
queryable scientific representation → versioned runtime publication → local
working cache → GPU/scene.**

1. **Retrieve deliberately.** Pin release/URLs/schema/licence and scientific
   purpose. Inventory native bytes, expected conversion/temporary sizes and
   existing reusable products. Use documented bulk/range/query routes, bounded
   concurrency, cooldowns and resumable source identity. No blind full release
   mirror or repeated transfer of complete holdings.
2. **Preserve evidence.** Keep original values/types/nulls/precision and source
   field metadata. Validate publisher checksums where supplied and local hashes;
   distinguish missing publisher checksums from independently verified ones.
   Seal only after row/schema/ID/relationship checks appropriate to the source.
3. **Prepare application-specific derivatives.** Retain full scientific products
   externally, but draw from compact fixed-width spatial pages, counted hierarchy,
   angular indices for sky-only objects and a separate ID/alias lookup index.
   Choose Parquet partitions/row groups for measured projected queries; keep
   DuckDB for analysis and SQLite/detail pages for bounded object lookup.
4. **Optimise using evidence.** Benchmark page sizes, projected columns,
   compression, decode/allocations, spatial locality, search/index growth and
   GPU uploads on the actual workload. Compression must improve end-to-end
   retrieval, not merely shrink files. Avoid scanning every name/image at launch.
5. **Keep hot working data internal.** Prioritise Home, compact spatial roots,
   frequently read spatial/search pages, requested detail, thumbnails and reusable
   model assets. Fetch originals/high detail only for visible or selected objects.
   Prewarm an explicit view/offline pack, not the entire source catalogue.
6. **Publish asynchronously.** Preserve stable identities/coordinates and the
   last valid scene during new arrivals or derivative refresh. Coalesce obsolete
   requests, bound prefetch and publish atomically. No frame-thread filesystem
   scans, native batch decode, model build or generation retirement.
7. **Recover correctly.** Missing MoveSpeed pauses source-dependent retrieval and
   bulk writers. Cached navigation can continue with an accurate availability
   state. Do not turn a missing file/unknown distance into a missing galaxy or
   write new bulk data to internal storage as an implicit fallback.

Retain existing per-cache limits initially: 32 MiB decoded spatial pages,
4 MiB shape metadata and 512 MiB persistent shape assets. Inventory total local
runtime disk/RAM/VRAM usage separately, including search, images, WALs and in-flight
work. Set the total hot-cache budget from the measured working set after raw-data
offload; do not consume all newly freed internal space automatically.

Protect the existing minimum 10 GiB physical free floor and normal 20 GiB writer
reserves on every participating volume, with extra per-job working space for
concurrent conversion, copies and old/new publication generations. A large
native→typed conversion may need much more than that minimum reserve. Capacity
planning must include retained originals, derivatives, partials and rollback;
4.1 TB advertised capacity is not all available application storage.

## 6. Acquisition target register

### A. Reuse or reconcile before any new download

| Holding/job | Evidence to use | Planned action |
| --- | --- | --- |
| Selected Gaia main/AP products, HECATE, NED-LVS, GLADE+ and SGA native catalogue | Existing manifests, sealed proofs, source/render generations | Migrate and rebuild/repoint derivatives as needed; do not download again |
| Bailer-Jones EDR3, existing StarHorse, Cepheid/maser/red-clump/RR-Lyrae/RMS and cluster products | [Galactic queue](../datasets/galactic-acquisition/queue.json) plus each publication/completion receipt | Reconcile existing data, migrate and integrate only under source-aware scientific policy |
| Zhang/Green/Rix XP parameter and covariance products | [Pinned bulk plan](../datasets/stellar-bulk/README.md); saved 40/42 status is dated | Establish actual sealed/remaining inventory and process state before resuming the existing plan; no duplicate acquisition |
| HECATE/SGA survey photographs and requested-detail assets | Original image receipts and current sealed indexes, not a stale progress counter | Preserve verified images; resume only remaining eligible work under existing authorisation after location cutover |
| Solar ephemerides, mission routes, terrain and source panoramas | Existing domain manifests and source caches | Move held originals, keep bounded local runtime products and request only missing/updated scoped assets |

These are overlapping publications/measurements, not populations that can be
summed into an independent star/galaxy count. Queue correction is a separate
implementation action; this document does not modify running queue state.

### B. New sources to target in a deliberate order

All rows below are **proposed acquisition targets**, not running downloads.
Official product documentation has been reviewed for the DESI/EDD/Euclid items;
exact native file inventories, bytes, access requirements and app integration
still need per-product preflight. Unknown sizes remain unknown until measured.

| Priority / product | Purpose and official starting point | First acquisition scope / gate |
| --- | --- | --- |
| 1 — CF4 individual distances and relevant group tables | Independent distance evidence and source-qualified nearby structure; [EDD individual-distance catalogue](https://edd.ifa.hawaii.edu/catalog/kallcf4), [catalogue directory](https://edd.ifa.hawaii.edu/catalogs/) | Pin the actual native tables, errors/methods, PGC links and group definitions. Verify download/API or publisher-table route/access. Distinct from the already implemented reconstructed CF4gp field |
| 2 — DESI DR1 redshift catalogue | Deeper spectroscopic structure; [release/data access](https://data.desi.lbl.gov/doc/releases/dr1/), [data model/access](https://data.desi.lbl.gov/doc/access/) | First bounded source/schema/size pilot, then the agreed native catalogue inventory externally. Prepare selected runtime columns with primary-target/classification/quality flags; do not acquire all spectra/images |
| 3 — DESI BGS group catalogue | Published inferred group/member evidence rather than invented region bubbles; [official group product](https://data.desi.lbl.gov/doc/releases/dr1/vac/bgs-groups/) | Preserve group IDs, footprint/edge flags, method and redshift-assignment flags. Some redshifts are assigned from neighbours, photometry or random values; they must not be presented as independently measured spectroscopy |
| 3 — DESIVAST plus relevant DESI selection/mask products | Source-based void/coverage investigation; [official DESIVAST product](https://data.desi.lbl.gov/doc/releases/dr1/vac/desivast/), [DR1 LSS guidance](https://data.desi.lbl.gov/doc/releases/dr1/) | Keep algorithm, selection volume, frame/cosmology, boundary and uncertainty semantics. Survey random catalogues are selection tools, not observed galaxies. No claim these footprints cover every named local region |
| 4 — Edenhofer local 3D dust | First bounded interstellar volume; [project source record](https://zenodo.org/records/10658339), [available-map documentation](https://dustmaps.readthedocs.io/en/latest/maps.html) | Verify exact source/version/units/file inventory before transferring. Store scientific volume externally and prepare multiresolution display bricks plus uncertainty/no-data masks; separate attenuation validation |
| 5 — Euclid DR1-Foundation selected catalogue products | Deeper photometry/redshift/morphology evidence; [official released scope](https://euclid.esac.esa.int/dr/dr1/expsup/) | Catalogue/footprint pilot after coordinate/quality support. Foundation includes image/catalogue/redshift products; do not assume future precision shape, selection-function or cluster products are already in it |
| Later — Bayestar/DECaPS/Planck and other dust products | Complementary 3D/2D coverage in the [dust plan](STARMAP_DUST_INTEGRATION_PLAN.md) | Exact product inventory, overlap/calibration and scientific-use decision after local dust pilot; do not treat integrated 2D reddening as a 3D cloud |
| As required — NASA/JPL/PDS updates and bounded identity/name services | Support the [Solar System/Mars plan](STARMAP_SOLAR_SYSTEM_AND_EDUCATION_PLAN.md) and object discovery | Acquire only a pinned interval/route/site or documented lookup batch. Reuse current assets, follow service limits and retain source-specific identity evidence |

The later updated StarHorse candidate remains deferred where its native release
inventory has not been verified. A paper, archive home page or larger drive alone
does not establish a safe runnable plan.

Each accepted job receives: exact scientific objective, source/release/file
inventory, schema and classification, licence, checksums/validation, complete
or explicitly scoped row population, transfer/peak/retained/runtime byte budgets,
MoveSpeed destination, retrieval strategy, restart/blocker policy, completion
receipt, runtime publication recipe and user-visible benefit. Prefer sources
that answer an existing map/learning question before adding bulk.

## 7. Performance tests — storage through application use

Benchmark after formatting/migration readiness, in a separate workspace and
with known background load. Do not run destructive disk tests or change the
installed app to obtain a result. Repeat the previously supported actual-data
paths; synthetic I/O throughput alone is insufficient.

| Test | Measure | Required result/evidence |
| --- | --- | --- |
| Verified copy/resume | File/byte/hash inventories, partial identity, throughput, failures and space peak | Destination independently verified; interrupted copy resumes; source remains until retirement gate |
| Sequential and bounded random I/O | Read/write/decode latency, useful bytes, device/cache state | New-format baseline; distinguish link speed, OS cache and real file I/O |
| Catalogue queries | Projected/filtered Parquet reads, row groups/files touched, open/parse/decode/allocation time | Scientific values identical; select only useful columns/pages for the operation |
| ID/alias/detail lookup | p50/p95/p99, cold/warm, absent/ambiguous ID, misses requiring external source | Complete index has explicit scope; detail misses do not block viewport work |
| Native preview/photo/shape | Request→coarse preview→full detail, original validation, decode, shape cache hit/miss and GPU upload | Stable identity/centre; actual M31 and SGA detail; original source RGB/registration retained |
| Initial map load | Useful Home/map latency, first indexing/prepare, bytes read, allocations and startup frames | Reuse compact local runtime data; no full scientific table/image pass before the map |
| Interactive refresh | Continuous orbit/zoom through LOD thresholds during new records/images/shape/index publication | Test 200,000→200,001 fixture and actual full galaxy index; record frame p50/p95/p99/worst and cache pressure |
| Concurrent work | App/renderer while download, conversion, checksum/copy or export runs | Bound writer/CPU/I/O concurrency so selected retrieval wins; report contention rather than hide it |
| Drive loss and reconnect | Missing mount at launch/read/write, interrupted detail, new mount path/identity | Pause bulk writes; no shadow mount/internal bulk fallback; last valid/cached scene persists and retries recover |
| Cutover parity | Counts, native IDs, sample values/coordinates, image hashes and reference selections before/after | Moving storage changes location, not the scientific population or measurements |

Use the [main plan's frame/latency gates](STARMAP_STAGED_PROJECT_UPDATE_PLAN.md):
offscreen frame-work p95 target below 16.7 ms, report startup/p99/worst and
investigate unexplained regressions above 20% on equivalent scenes. Report
first-useful-map and selected-detail latency alongside FPS. Native presentation,
DPI and installed-launch checks require later authorised native testing; do not
certify them from offscreen results.

## 8. Completion and next implementation packages

Add these packages alongside Stage 0 and before new bulk downloads:

1. Storage inventory, sealed-proof reconciliation and a dry-run migration manifest.
2. Shared configurable location resolution with volume-identity/mount validation.
3. Verified immutable-copy and consistent-database/checkpoint cutover tooling.
4. Runtime preparation/working-cache budget, with selected-object retrieval priority.
5. After target readiness, migration/retrieval/performance verification and a
   source-retirement proposal.
6. Product-specific preflights for CF4, DESI redshifts/groups/selection evidence,
   then later domain pilots. Publish a job only when its inventory/budget is real.

Complete the migration when new readers/writers resolve the verified MoveSpeed
products, internal bulk originals and Samsung dependencies are accounted for,
performance/recovery evidence passes and retirement is authorised. A copied
directory or fast sequential benchmark alone is not completion. Preserve a
rollback/backup plan; an old copy left deliberately is labelled as such, not
mistaken for another active authoritative store.
