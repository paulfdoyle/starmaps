# Runtime galaxy caches

Implemented in the source tree without installing, launching or controlling
the installed Starmaps app. Native publications and original photographs are
unchanged. Actual-data test artifacts live under
`datasets/performance/runtime-galaxy-caches/`.

## Page and shape-metadata LRU

`extragalactic_page_cache.rs` replaces whole-map resets with byte-budgeted,
individual LRU eviction. Hot-page access history is compacted so repeated
orbiting cannot grow the access queue indefinitely. A borrowed page remains
alive for its reader. The normal spatial target remains 32 MiB, with estimated
entry overhead and access-queue memory reported separately; a single degenerate
oversized leaf is retained alone rather than dropping catalogue records.

The angular-shape lookup cache now evicts individually too (8,192 entries /
4 MiB target). Runtime audit data reports page hits, misses, evictions, resident
bytes, and oversized-leaf exceptions. Managed cache accounting includes actual
page/sample/metadata estimates instead of the former fixed worker allowance.

## Local native-detail index and independent I/O lane

`extragalactic_detail_index.rs` provides an on-demand SQLite index under
`~/Library/Caches/Starmaps/galaxy-details-v1/`. Each row is keyed by the immutable
published part's SHA256, native batch and row. It preserves the same displayed
native strings, Float64 detail values and provenance returned by the prior
reader. IDs remain exact strings/UInt64 values, not floating-point identifiers.
Aliases have a normalised exact B-tree index; ambiguous matches remain separate.

A local hit does not reopen the external source. A miss verifies the native
part's complete SHA256, projects the required Arrow fields, and retains bounded
verified reader handles and record batches (four readers / four pages, with a
32 MiB decoded-page target). Invalid cached payloads are rejected and repaired
from native data. A failed/unwritable cache falls back to native reads. The
SQLite data target is 512 MiB with bounded old-row eviction and reusable free
pages; WAL/checkpoint overhead is separate. Optional cache writes respect the
20 GiB writer reserve.

The index is deliberately populated only as details are requested. It is not a
complete 25-million-row name index, and a cached-alias miss is not evidence that
the catalogue lacks that object. Scientific native products remain complete.

The UI's detail lane has one active read, one queued request and one latest
coalesced pending request. It cannot spawn a thread per selection or hold up
spatial-query processing. Existing selection epochs reject stale results and
the existing selected-image priority loader remains in place. Resolved image
records can supply selected metadata even if the sparse drawing sample did
not include the selected galaxy.

## Reusable light-sample assets

`galaxy_image_shape_cache.rs` stores exact local samples and proxy axes/colour
under `~/Library/Caches/Starmaps/galaxy-shapes-v1/`. Keys include the image and
receipt, exact masked RGBA input, source identity/angular registration,
requested point count and the sampling/evidence algorithm version. Camera,
active radial placement and world-unit choice are excluded because these
assets are in normalised local angular coordinates. Changing the geometry
inputs, receipt, image, detail count or algorithm invalidates reuse.

Entries store Float32 offsets and original sample RGB/light bytes with explicit
little-endian encoding, a version header, key and payload SHA256. Warm loads
skip CDF, proxy and sample generation. They still verify the original image and
decode the display texture; this does not remove all image I/O or texture work.
Original-image corruption and misregistration remain errors even with a warm
derived asset. Corrupt derivatives rebuild without invalidating good originals.

Writes use atomic replacement on the existing background image loader. The
disk target is 512 MiB / 8,192 assets, with oldest-entry eviction. Original
images, native coordinates, RGB, registration and existing depth assumptions
are unchanged. Assets are prepared for requested visible detail, not for the
whole downloaded image catalogue at startup.

During close all-depth views, a bounded foreground metadata lookup (128 leaf
pages / 4,096 tree visits / 2,048 candidate records) keeps nearby downloaded
galaxies independent from the 40,000-point background drawing sample. This
changes only model discovery, not population counts or positions. Metadata
remains on the spatial worker; it does not queue every image.

## Validation and reproduction

The actual-data pressure test uses the real 24,173,756-placement index, including
all 50 source parts, and an isolated 1 MiB page target to force eviction through
90 region/camera/zoom/source changes. It checks exact pre/post Great Attractor
geometry and counts, discovers the downloaded SGA target independently of the
background sample, and verifies a reopened local detail lookup needs no native
batch read. See [page/detail report](../datasets/performance/runtime-galaxy-caches/actual-page-detail-report.json).

The offscreen Metal test starts with the wide catalogue view, approaches M31
and SGA PGC1059782 / SGA_ID45609, orbits and repeatedly zooms through detail
thresholds, and reopens the spatial worker while navigation continues. It can
retain the full line-of-sight background during close inspection. A separate
process repeats the path against the same detail/shape cache directories.
Reports include first useful map/detail times, initial-frame times, render
p95/p99/worst frame, frames while detail I/O is pending, prepared versus drawn
sample counts, cache reuse, source errors and resident-image bounds.

These are real catalogue/image data and real GPU render/fence timings, without
a native window, presentation or vsync. Empty new detail/shape caches do not
mean cold filesystem/driver caches or rebuilding the scientific spatial index.
Asynchronous source scheduling can admit a few additional background images on
repeat visits; a new asset build then means a newly requested key, not failure
to reuse the keys already stored.

Latest measured runs ([verification summary](../datasets/performance/runtime-galaxy-caches/verification-summary.json)):

| Actual-data run, 720 frames each | Empty derivative caches | Reused caches, new process |
| --- | ---: | ---: |
| First useful wide map | 838 ms | 795 ms |
| Post-startup render p95 | 7.63 ms | 7.36 ms |
| Post-startup render p99 | 9.35 ms | 8.57 ms |
| Worst post-startup frame | 12.23 ms | 12.26 ms |
| Worst of first 20 frames | 8.93 ms | 8.89 ms |
| Render p95 while detail I/O pending | 5.83 ms | 4.73 ms |

Both runs retained the full background population during approach, rendered
M31 and the downloaded SGA target, prepared 24,576-sample detail and reopened
the spatial worker. The repeat reused 99 stored shape assets, built two
additional request keys, and served both native details locally with zero
native batch reads. Peak recorded image residency on the repeat was 63.2 MB,
below its 256 MiB budget. These measurements do not establish a general
cold-versus-warm speedup ratio; filesystem warmth and asynchronous admission
vary between runs.

All 117 normal library and 92 normal app tests passed. The separate 200,000 to
200,001 arrival test passed through two fixture generations while building
headless UI frames and orbiting/zooming (0.50 ms p95 UI construction; excludes
GPU work). The actual original-image RGB/checksum/registration test also passed.

Core regression checks cover LRU recency/byte pressure/history bounds; offline
detail reuse, exact large IDs, stale-part rejection and corrupt-row repair;
sample/proxy byte equality, receipt/count invalidation and unit-independent
reuse; original-image RGB, checksum and registration checks. Existing 200,000
object and image-loading tests remain available.

```sh
cargo test --release -p starmaps-app --lib extragalactic_unified
cargo test --release -p starmaps-app --bin starmaps-app galaxy_images_ui::
cargo test --release -p starmaps-app --lib actual_runtime_caches_preserve_counts_positions_and_offline_details -- --ignored --nocapture
cargo test --release -p starmaps-app --bin starmaps-app observed_pixels_are_unchanged_and_corrupt_or_misregistered_images_are_rejected -- --ignored
```

For offscreen runs, set `STARMAPS_DETAIL_CACHE` and `STARMAPS_SHAPE_CACHE` to
isolated directories and `STARMAPS_CACHE_TEST_OUTPUT` to the desired report
directory. Set `STARMAPS_CACHE_TEST_GLOBAL_OVERVIEW=1` for the wide initial map
and `STARMAPS_CACHE_TEST_KEEP_BACKGROUND=1` to retain unrelated line-of-sight
objects during close inspection. Run:

```sh
cargo test --release -p starmaps-app --bin starmaps-app integrated_actual_offscreen_orbit_zoom_and_detail -- --ignored --nocapture
```

Use the same cache directories and a new output directory for the second
process. No installation or app launch is needed. Leave existing production
publications and cache generations in place.
