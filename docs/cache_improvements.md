# Compressed caches, reusable thumbnails and shared memory budget

Implemented in that order. Native catalogues, original JPEGs and previous render
parts remain intact. The same Starmaps app and Views menu provide every view.

## 1. Compressed render generations

The production Rust Arrow reader now supports Zstd and continues to accept the
previous uncompressed files. The main render publisher writes a separate
`v2-zstd` generation; the SGA publisher writes `render-zstd-v2.arrow` alongside
its original file.

| Source | Records | Previous render bytes | Compressed bytes |
| --- | ---: | ---: | ---: |
| NED-LVS | 2,134,938 | 293,160,018 | 94,400,994 |
| HECATE | 204,733 | 30,325,762 | 14,773,154 |
| GLADE+ | 23,181,758 | 2,701,149,342 | 1,257,899,590 |
| SGA | 383,620 | 65,083,122 | 17,302,242 |
| **Total** | **25,905,049** | **3,089,718,244** | **1,384,375,980** |

The active render data is about **55% smaller**. Previous derived generations
are retained for rollback, so this is not a claim that 1.7 GB has been freed from
the disk. Compression primarily reduces reads/storage of the active generation;
the decoded all-record GLADE index still occupies 1.11 GB.

Every decoded batch and its schema metadata were compared bit-for-bit against
the previous files. The production Rust reader independently compared complete
sky/distance-map selection indices and GPU bytes, and exercised cold detail
pages. SGA's new publication also passed a complete bitwise batch/schema check.
No coordinates, classification flags, aliases, null masks or source identities
were removed. Unknown distances remain unknown.

The main index was switched atomically only after successful validation. The
render publisher was paused using its lock, then resumed with the new writer.
Native acquisition/import jobs were kept running. Source SHA256, provenance,
schema, units, row uniqueness and inventory validation remain enabled.

`scripts/compress_galaxy_render_cache.py` prepares and validates a new generation
without changing the active index. Activation requires a matching Rust report
and unchanged active/prepared indexes and compressed-part hashes. It respects
the 20 GiB writer reserve and refuses an absent external volume.

## 2. Persistent 32-pixel image derivatives

The overview now stores its existing masked/downsampled RGBA pixels in a small
derived cache under each observation store's `derived-thumbnails/v1/` directory.
Each entry is 4,244 bytes, including registration/source binding and payload
integrity information. Its key includes the complete observation-receipt hash,
original JPEG hash and thumbnail-algorithm version.

On reuse the app still validates native identity, registration, provenance and
the original image's SHA256. A valid derivative skips JPEG decoding, alpha-mask
calculation and resizing. Original JPEG reads for integrity checking remain;
this optimization does not promise to eliminate external-drive I/O.

A damaged/missing derivative is regenerated. A damaged or misregistered original
is rejected even if a warm derivative exists. Optional derivative writes use
atomic replacement, respect the 20 GiB reserve and do not make a valid image
unavailable if the cache cannot be written. The full-resolution inspector and
registered image/volume rendering remain available, with unchanged source RGB,
positions, angular registration and current downsampling behavior. Thumbnails
populate on demand rather than loading the full image catalogue at app startup.

## 3. Shared resident-cache budget

The app now has a **2 GiB managed-cache target** across its large datasets and
view caches. It evicts inactive caches in least-recently-used order while
protecting the visible scene. It covers:

- Stellar catalogue datasets and their strings/native measurement layers.
- Native galaxy indexes, selection/picking arrays and GPU point/density buffers.
- The shared sky dataset, counted once even when several views refer to it.
- Detail-image caches, overview texture atlases and coarse volume caches.
- Illustrated-atlas/nearby models and spacecraft surface meshes.
- Gaia sky-radiance and distance-diagnostic arrays/textures.

The manager runs periodically without scanning full stellar strings each frame.
Large dataset destruction runs off the UI thread; cache maintenance does not
wait for a shared dataset that is still loading. Inactive GPU resources and
texture handles are released too. The shared sky singleton can now relinquish
its retained dataset instead of holding a permanent strong reference.

Returning to an evicted view reloads its original data. Camera poses, filters,
constellation choices and stable selected-object identities are preserved.
The stellar reload screen retains view navigation and offers retry if the
backing files become unavailable. No spatial thinning or catalogue truncation
is used to satisfy the budget.

This target is **not a hard whole-process RAM limit**. Active datasets may exceed
it, and allocator overhead, temporary decoding/in-flight work, driver allocations
and other smaller app state are outside the estimate. The existing per-state
256 MiB detail-image limit and bounded native-detail page/row caches still apply.
For development/stress checks, `STARMAPS_CACHE_BUDGET_MIB` accepts 64–16384;
the default is 2048. Normal use requires no additional launcher or setting.

## Validation and measurements

The full native GLADE capture retained **23,181,758** source records,
**22,431,348** galaxy-class matches and **21,884,622** eligible distance-map
centres, with **546,726** held from that projection, matching the prior build.
A selected object outside the initial list page loaded its original details.
Managed resident-cache estimates were approximately 2.00 GB against the
2.147-GB target. The measured process peak footprint was 4.36 GB, illustrating
why that target must not be presented as a whole-process limit.

The native capture completed in 44.5 seconds, compared with a prior observed
97-second uncompressed run. Disk-cache warmth and concurrent work differed;
these observations are not a controlled startup-speed ratio.

Checks include normal binary/library tests, real-image rendering tests, warm
thumbnail equality, damaged derivative repair, damaged-original rejection,
native cache eviction/reload with selection/filter/camera preservation,
constellation-choice restoration, and Metal density-buffer release/recreation.
The installed app also passed a forced 64 MiB roundtrip through NED, Earth sky,
NED again and Earth sky again. Its complete galaxy counts, Orion-only selection,
camera framing, planet controls and Betelgeuse remained available after cache
eviction. The normal 2 GiB target was restored after that stress check.

The Dock launch follow-up confirmed that the installed app can read Samsung_T5
without a permission prompt. The earlier wait was an external file-open delay,
also reproduced in an independent direct-read control. The launch/installation
fix and local numeric index are documented in [dock_launch.md](dock_launch.md).
The Python migration test also verifies that a corrupt prepared generation
cannot replace a valid active index.

Evidence is in `datasets/performance/cache-improvements/`,
`datasets/extragalactic-render/compression-*.json` and
`datasets/sga-2020/compression-verified.json`. Relevant commands:

```sh
cargo test --release -p starmaps-app --bin starmaps-app
cargo test --release -p starmaps-app extragalactic_catalogue --lib
cargo test --release -p starmaps-app lazy_details_match_eager_rows_filters_search_and_eviction --lib -- --ignored
cargo test --release -p starmaps-app --bin starmaps-app galaxy_images_ui:: -- --ignored
cargo test --release -p starmaps-app --bin starmaps-app evicted_catalogue_restores_selection_filter_and_camera_on_reload -- --ignored
cargo test --release -p starmaps-app --bin starmaps-app density_counts_match_reference_pixels_and_cache -- --ignored
.venv/bin/python -m unittest discover -s tests -p test_render_cache_compression.py
```

For a future migration, first pause the render publisher, run
`scripts/compress_galaxy_render_cache.py`, then compare its prepared index with
the original using `target/release/verify-render-cache PREPARED ORIGINAL REPORT`.
Activate with `--activate-prepared PREPARED --rust-report REPORT`, then resume
the publisher. For rollback, pause that writer and atomically restore the
archived index named in `compression-migration.json`; restore the SGA sidecar
from `datasets/sga-2020/render-source-before-zstd.json` if needed. The current
reader can read both generations. Native catalogues never need restoration.
