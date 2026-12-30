# Galaxy storage review and proposed next architecture

Implementation follow-up: the page LRU, on-demand local detail index and reusable
shape assets are now implemented and tested. See [runtime galaxy caches](runtime_galaxy_caches.md).
The findings below describe the pre-change review; the remaining layout,
compression and incremental-publication proposals are still proposals.

This reviews the current source code, active publication manifests, local cache
files and saved measurements. A bounded experiment reads existing spatial pages
and tests alternative layouts/codecs entirely in memory. No installed app,
catalogue, image, active cache pointer or running acquisition job was changed.
The new files are this review, its audit script and its measurement receipt.

**Recommendation:** retain the separation between scientific storage, analytical
queries, spatial drawing data and image assets. Improve paging, lookup and update
granularity before changing the underlying database. The most useful changes
are a real spatial-page LRU, separately scheduled local detail reads, indexed
metadata, a smaller geometry layout, reusable prepared shape assets, and
incremental publication of affected spatial cells.

## What we have now

Sizes below are decimal MB/GB. They describe the active galaxy publications and
the three observed local runtime caches, not the full project or all original
images, native catalogues, old generations, backups or Gaia products.

| Layer | Current representation and location | Observed size / behaviour |
| --- | --- | --- |
| Scientific products | Original release files and verified native Parquet products, mostly external storage | Preserve native fields, precision, nulls and provenance; analytical work uses DuckDB/Parquet |
| Galaxy render publications | Zstd-compressed Arrow IPC; NED, HECATE, GLADE+, SGA | 25,905,049 source rows; 1,384 MB active publications, down from 3,090 MB before compression |
| Integrated population map | Internal SSD; immutable binary octree generation | 24,173,756 placement records; 967 MB leaves, 23.3 MB nodes, 37.2 MB angular-shape metadata; about 1,028 MB overall |
| Legacy GLADE numeric view | Internal SSD; 48-byte records plus manifest | 1,113 MB; retains every original numeric row and reads/validates the whole payload when loaded |
| SGA sky publication cache | Internal SSD; content-keyed gzip JSON | 70.2 MB compressed; the sky loader still parses the complete roughly 482 MB JSON representation |
| Photographs and detail | Original JPEGs, observation receipts, small persistent RGBA thumbnails | Loaded on demand, with resident budgets and a separate selected-image priority slot; total originals were not inventoried in this review |

These three local runtime cache directories total **2.211 GB on disk**. That is
separate from the app's **2 GiB managed resident-memory target**, which is an
estimate and does not cap total process memory or GPU/temporary allocations.

The integrated map already reads the small tree first and spatial leaves as
needed. It does **not** load the entire 967 MB leaf file, all catalogue strings or
all photographs to draw its overview. The full numeric-index load belongs to
the older per-catalogue path. These paths should not be confused when diagnosing
a slow screen.

Arrow is a sensible typed columnar interchange/cache format. Its IPC compression
is per buffer and supports LZ4 and Zstd; compression adds decoding work, so it
does not make compressed data directly usable without decoding. Parquet's row
groups and column chunks remain appropriate for scientific column selection and
analytical scans. [Arrow format](https://arrow.apache.org/docs/format/Columnar.html#compression),
[Parquet layout](https://parquet.apache.org/docs/file-format/).

## What the evidence says about speed

The saved actual-catalogue spatial probe opened the prepared index in **7.65 ms**
and measured **0.129 ms median / 5.36 ms p95** over 180 moving-camera queries.
That is useful evidence that the octree approach works. It excludes native
window presentation, cold external I/O, image preparation and the first complete
index build. The saved offscreen Metal run measured 7.23 ms p95 including its
render/fence work; it also excludes native presentation/vsync. These are previous
runs, not freshly measured app performance after today's source changes.

Current read-only USB inventory reports the Samsung T5 at **5 Gb/s** and the
other external SSD at **10 Gb/s**. Earlier reports of 480 Mb/s negotiation are
historical, not the current link state. Link rate is not a measured filesystem
throughput guarantee. This review did not benchmark shared external drives or
interrupt their work.

## Specific weaknesses and better structures

### 1. Replace whole-cache eviction with a page LRU

`Store::page` clears the entire decoded spatial-page cache when its 32 MiB
budget is crossed. `shape_cache` likewise clears at 8,192 entries. This can
discard useful neighbours during a small orbit or zoom reversal and cause
repeated reads, decoding and allocation. It is a code-level risk; this review
has not measured the resulting app stutter.

Use a byte-budgeted **segmented LRU or CLOCK cache**, pin the current visible
pages, and evict individual cold pages. Give speculative prefetch a lower
priority than visible pages and selected-object requests. The existing native
detail cache already performs individual LRU eviction and provides a useful
pattern. Include map overhead, the newer overview-sample cache, in-flight work
and retired scenes in accounting; the integrated UI's fixed 34 MiB worker
allowance does not describe every growing cache accurately.

This is the first navigation improvement to implement because it is relatively
small and preserves the current file format.

### 2. Make detail lookup local, indexed and independent of viewport queries

The integrated map's `detail()` reopens an external Arrow file and decodes one
record batch per request. The older catalogue reader retains verified handles
and detail pages, but its name search still scans native label batches. The two
paths have different verification/read policies. In the integrated worker, a
slow external detail read also delays subsequent viewport-query work.

Publish a compact **local metadata/alias index** keyed by exact release/native
ID and stable internal identity. Use SQLite B-tree indexes for exact IDs and
normalised aliases; use an optional FTS5 index only for broader text search.
Retain an explicit native-row locator and provenance reference. FTS5 supports
prefix and trigram searching, but very short identifiers such as M1 should use
exact/prefix indexes rather than rely on trigrams.
[SQLite FTS5](https://www.sqlite.org/fts5.html).

Fetch full measurements from bounded local detail pages when available. Keep
external readers and projected batches in a bounded cache for misses. Schedule
detail I/O separately from the spatial query worker, with cancellation epochs
and a bounded priority slot. Preserve the selected-image priority loader that
already exists. Normal orbiting should need no external file open.

Validation should remain explicit: immutable generation manifests and checksums
for each fetched page permit bounded reads without rehashing a whole gigabyte
on every open. This also offers one consistent validation policy across readers.

### 3. Separate drawing fields from identity/detail fields

Each current spatial record is 40 bytes: Float32 xyz/radius, 64-bit internal ID,
64-bit native locator, source/method/activation/membership flags and padding.
`page()` then expands it into a larger decoded Rust structure. Most visibility
queries need coordinates, radius and flags, not the native row locator.

A feasible next layout is:

| Array | Record fields | Bytes / placement |
| --- | --- | ---: |
| Geometry | Existing Float32 xyz and radius; packed lossless flags | 20 |
| Identity/detail | Exact UInt64 internal ID and UInt64 native locator, aligned by placement ordinal | 16 |

This **could halve geometry-page bytes** relative to the present combined
record. Combined raw payload would be 870 MB rather than 967 MB, before page
directories, alignment and secondary-index overhead. It is a bandwidth/layout
opportunity, not a measured 2× speedup. The audit reconstructed every sampled
display field bit-for-bit. Original Float64 scientific measurements remain in
the native products; no new coordinate rounding or shortened source IDs is
proposed.

Keep the tree topology and precomputed source/method counts, with contiguous
spatially ordered pages. The existing recursive octant layout already provides
spatial locality. A fixed Morton-prefix page directory is a useful candidate
when adding incremental updates; merely calling the existing order “Morton”
does not establish a performance improvement.

Benchmark two readers: read-only mapped uncompressed geometry and explicit
worker-side positioned reads into bounded pages. Memory mapping avoids some
copies, but page faults still cause I/O; cold pages must not first be touched on
the UI thread. Map or block-cache the 37 MB shape table to replace repeated
64-byte seek/read steps in its binary search.

### 4. Compress independently addressable pages, chosen by workload

Do not gzip the entire spatial file: random region access must stay possible.
Use a page directory containing offsets, compressed/uncompressed lengths,
codec, bounds/counts and page integrity information. Test pages in the
64–256 KiB range rather than assuming a single ideal size.

The new experiment sampled **5.24 MB / 0.54%** of existing leaf bytes, in 32
independent 160 KiB spans:

| Sample representation | Compressed fraction | Approximate warm decode per 160 KiB page |
| --- | ---: | ---: |
| Current record layout + LZ4 frame | 55.9% | 0.03 ms |
| Current record layout + Zstd level 3 | 42.5% | 0.11 ms |
| Reversible byte shuffle + Zstd level 3 | 38.5% | 0.12 ms |

All round trips matched exactly. Timings include Python/PyArrow allocations and
restoration, and exclude disk latency, checksums and native application work.
They are **not production Rust timings or a full-file compression forecast**.
Byte shuffling is an experimental cache transform, not a proposed native format.
Hot/cold splitting and compression were tested separately; their savings must
not simply be multiplied.

LZ4 is a promising first candidate for frequently requested runtime pages;
Zstd remains useful for archive/publication size and colder data. Uncompressed
local geometry may still win when CPU or warm latency dominates. Select with
end-to-end benchmarks, rather than selecting the smallest file alone. Existing
Zstd Arrow publications should remain intact.

### 5. Store reusable shape assets and page the SGA metadata

The 32-pixel thumbnail derivative already avoids repeated JPEG decoding,
masking and resizing, but it still verifies the original JPEG. Runtime
photo-derived light samples/proxies can still require preparation after cache
eviction; selected prepared-atlas loading also reparses its shared JSON export.

Add a **content-keyed derived shape cache** with a small descriptor, simple
proxy and independent sample-detail chunks. Key it by image hash, observation
receipt, geometry/evidence inputs and algorithm version. Store local offsets
and source RGB independently of the active catalogue distance and camera so
one asset is reusable across views. Load only the required detail chunk on
approach; keep original photographs and their verification/provenance.
Initially cache only requested assets under a disk budget, rather than building
all downloaded shapes in advance. Because the current sampler depends on
requested count, prefix-based detail reuse must be deliberately versioned and
verified, rather than assumed equivalent to today's output.

Replace the SGA sky layer's monolithic gzip JSON with a typed **paged Arrow
publication**: compact sky/identity/image-registration fields first, large
measurement/credit text pages on demand. The current local compressed
publication cache is a valuable improvement and should remain as a fallback
until parity is proven. This full-JSON issue belongs to the sky layer; it is
not a dependency of the integrated population overview.

Packing tiny thumbnail/shape derivatives into indexed immutable containers can
reduce external file-open overhead. Keep an index/checksum per entry and avoid
repacking the complete container for every new observation. Original JPEGs
remain separate immutable scientific/observational assets.

### 6. Publish changed cells rather than rebuild everything on arrivals

The current publisher fingerprints its inputs and, for a new generation,
rehashes/scans the catalogue parts, rebuilds links, materialises all numeric
placements, and rewrites the tree. Background execution protects the UI thread,
but it does not eliminate CPU, memory, disk work or time until new data appears.

Its internal IDs are assigned by sorted `row_number()` during the build. They
are generation-local; inserting a key can renumber later entries. A durable
identity registry is a prerequisite for efficient reusable caches and deltas.
Preserve source-qualified identities, uncertain links and alternative distance
measurements rather than treating a registry ID as scientific proof of a match.

Use immutable **spatial cell shards plus a small delta manifest**, with stable
registry IDs, changed-source partitions, per-cell counts and background
compaction. Recompute affected identity/alias groups and both old/new spatial
cells when a distance changes. A new duplicate alias can invalidate an old
unique match, so an update is more than appending new rows. Publish a manifest
atomically and retain the last valid scene and rollback generation.

Keep image/shape asset revisions independent from population geometry. The
current population builder already avoids depending on the observation image
store; preserve that separation. Also distinguish logical scientific content
from an encoding change when determining which derived indexes need rebuilding.

This is a larger change, but it directly addresses efficiency during incoming
catalogue data. It should follow the paging and lookup improvements.

## Target structure and implementation order

Use **Parquet + DuckDB for science and imports; SQLite for exact identities,
aliases and asset lookup; paged binary/Arrow geometry for interactive drawing;
immutable JPEGs and cached shape chunks for visual detail**. A single database
for every drawing sample would add indirection without removing the need for
spatial level-of-detail data. A generic R-tree/BVH is worth comparing only if
current measured queries expose a weakness: our tree already combines spatial
culling with exact per-source counts and drawing detail selection.

1. Instrument bytes read, file-open waits, page misses/evictions, decode time,
   allocations, preparation queues and time to first useful map/detail. Add
   proper spatial LRU and independent detail I/O without changing disk format.
2. Add the local exact-name/ID index and bounded local detail pages; persist
   requested shape chunks and retain selected-object priority.
3. Prototype the 20/16-byte split and independently compressed pages against
   the unchanged reader. Prefer a small format extension over a wholesale
   storage rewrite. Include correct memory/disk accounting.
4. Introduce stable IDs and incremental spatial publication when frequent
   catalogue arrivals justify the migration complexity. Retain full rebuild
   and scientific parity checks as a reference.

Persist a bounded first-view overview sample if first navigation proves costly.
Use real galaxy positions with explicit population weights and separate exact
totals. Do not precompute every node × source-mask × detail combination or
replace observed structure with uniform synthetic points. Approximate overview
pixel densities must remain distinguishable from fully resolved counts.

Eliminating alternative placements is a low-return storage optimisation: there
are only **117,813 extra placements, 0.49%** of the current spatial records.
They preserve different catalogue distance policies. The much larger cost is
separate access paths and unnecessary reads/decodes, not seven full copies of
the integrated map. Remove obsolete derived generations only under an explicit
cache-retention policy after replacement readers and rollback are verified.

## Acceptance tests and evidence

Measure first useful map and first selected shape separately, plus frame p95/
p99 and worst frame while orbiting, zooming, toggling sources and crossing detail
thresholds during arrivals. Exercise warm, cold application cache and cold
storage separately; do not describe an offscreen render as native presentation.
Test missing external drives, corrupt pages and stale generations. Preserve
native IDs, precision/nulls, source membership, distance alternatives, region
and nearest-1,000 counts, and original image registration/colour.

Evidence: [current audit and experiment](../datasets/performance/galaxy-storage-review/review.json),
[existing spatial probe](../datasets/performance/unified-galaxies/actual-query-report.json),
[existing offscreen render](../datasets/performance/unified-galaxies/actual-offscreen-report.json),
[compressed publication verification](../datasets/performance/cache-improvements/compression.json).
Code references: `extragalactic_unified.rs` (`page`, `shape`, `detail`),
`extragalactic_numeric_cache.rs` (`load_at`), `extragalactic_lazy.rs`
(`find_label`), `sky_layers.rs` (SGA JSON decode), `galaxy_images_ui.rs`
(`load_requested`), and `scripts/build_unified_galaxy_map.py` (`link`, `publish`).

Reproduce the read-only, bounded audit:

```sh
.venv/bin/python scripts/review_galaxy_storage.py
```
