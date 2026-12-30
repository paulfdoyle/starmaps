# Starmaps performance and cache review

**Implementation update:** the three recommendations below have now been
implemented. See [the cache improvements report](cache_improvements.md) for the
active compressed generations, persistent thumbnails, shared memory budget and
validation. This document retains the initial review and its baseline/trial
measurements; statements about pending improvements describe that earlier state.

## Full GLADE+: compact index, on-demand details

Large GLADE collections now use a 48-byte index per native record. Coordinates,
distance, uncertainty and classification codes keep their original precision.
Identifiers, aliases, redshifts, magnitudes and remaining detail fields are read
from the original verified Arrow pages when a list entry or inspector needs them.
The current 23,181,758-record index occupies 1,112,724,384 bytes (1.11 GB).

A full native capture measured **4.66 GB peak process footprint**, versus
**8.68 GB** for the earlier density build (about **46% lower**). Maximum resident
set size in the new run was 3.49 GB. It retained only 12 decoded detail records
and two Arrow pages accounting for 15.49 MB, including a selected object at native
row 1,253,546, outside the initial list page. Its displayed native fields matched
the original Arrow row exactly. The complete inventory and render counts remain:

| Count | Previous and current |
| --- | ---: |
| All source records | 23,181,758 |
| Galaxy-class matches | 22,431,348 |
| Eligible distance-map centres | 21,884,622 |
| Matched records held from that projection | 546,726 |

The new capture took 97 seconds including complete source verification and
external-drive reads. The earlier capture had different cache and system-load
conditions; these runs establish memory/count behavior, not a startup-speed
ratio or a steady-state memory guarantee.

The original source catalogues and derived render parts are preserved. Loading
still checks every part's SHA256, source provenance, schema metadata, units,
native row uniqueness and inventory counts. Open verified file handles support
later detail reads. Keep the catalogue drive connected for uncached details and
text searches.

Numeric filters and rendering use every eligible index record. Text searches
stream through all native identifiers and aliases on a worker, without retaining
the whole string catalogue. Search input is debounced for 250 ms; replaced
filter/load jobs are cancelled at checkpoints. Picking, detail reads and native
identifier lookup run off the UI thread, with stale results rejected.

The bounded detail cache holds at most four Arrow pages, targeting 64 MiB of
unique underlying buffer allocations, plus at most 512 decoded rows. A single
oversized atomic page may temporarily exceed the byte target. Shared IPC buffers
are counted once, including validity buffers. Full GLADE GPU positions and CPU
picking positions remain resident, approximately 350 MB each; the CPU vector
reserves approximately 371 MB for the all-record selection. This is a deliberate
latency/memory tradeoff, separate from the detail cache.

## Preloading and redraws

Shared sky layers now start loading when a view first needs them. Opening native
galaxy catalogues or the spacecraft explorer does not start the illustrated
atlas's shared sky dataset. Switching away cancels pending native catalogue
loads and filters. Image status polling and photograph work are restricted to
the native sources which support photographs. Earth ephemeris ticking runs when
the Earth view is visible.

The existing full-catalogue density overview is retained: every eligible galaxy
contributes to the count, with no spatial sampling. GPU count buffers are reused
until the input, camera or viewport changes. The native catalogue view repaints
once a second while idle, faster while input or work is pending. The separate
stellar renderer still requests frequent redraws; reducing its idle cadence is
a remaining opportunity, while preserving time playback and transitions.

## Image and cross-view caches

Decoded detail images now have a 256 MiB budget per image-cache state, in addition
to the existing 96-entry limit. Accounting includes the retained original
thumbnail and any associated detail model. This does not constitute a global
GPU-memory limit: overview texture atlases, renderer buffers and other views have
separate lifetimes.

The all-images overview uses 32-pixel thumbnails packed into texture pages.
Its texture memory grows with the requested population, and building it decodes
the original images again. Persisting verified derived thumbnails and using a
bounded, view-dependent texture-page cache would reduce repeated CPU/I/O work and
prevent eventual large all-image atlases from consuming unbounded RAM.

Visited stellar catalogues and shared sky layers remain cached for quick return.
A global byte-aware eviction policy for inactive datasets is the next memory
improvement after the GLADE change. It should retain the selected object's details
and lightweight source manifests, releasing inactive large models first.

## Compression and disk caches

The native Parquet acquisition already uses Zstd. Published Arrow render files
are currently uncompressed. A read-only experiment on one 500,000-record GLADE
partition produced:

| Codec | Bytes | Fraction of uncompressed | Warm decode/read time |
| --- | ---: | ---: | ---: |
| Uncompressed | 60,113,082 | 100% | 4.16 ms |
| LZ4 | 30,250,074 | 50.3% | 5.49 ms |
| Zstd | 22,331,810 | 37.1% | 6.75 ms |

Schema metadata and serialized decoded batches matched exactly. These are warm
reads of one partition, not a cold-start comparison or a guaranteed ratio for
the entire collection. Compression saves disk space and transfer/read bandwidth;
it does not shrink the fully decoded resident index. Temporary benchmark files
were removed and production render files were not recompressed.

Recommended next step: enable matching IPC codecs in the pinned Rust reader and
Python publisher, publish a versioned compressed generation, verify complete
row/field equivalence, then atomically switch its index. Retain the prior usable
generation until that validation passes. Do not silently overwrite source files.

At the inventory snapshot, active render-index references totalled 3.02 GB.
Another 0.85 GB across 65 Arrow files was not referenced by that particular
index. These are review candidates, not proven disposable files: another
generation or an active publisher can own them. Garbage collection must check
all manifests and active writers before removing derived files. No such files
were deleted in this review.

## System observations and priorities

The machine has 48 GiB of unified memory. Background Gaia importers and image
acquisition were active during this review; their I/O and memory use contribute
to system load. They were left running. Existing swap usage is historical and
does not, by itself, demonstrate current swapping. The loading sample shows
external-drive reads and complete source verification dominating wall time, so
startup measurements must distinguish disk/cache conditions from CPU speed.

A five-second observation after reopening the installed app recorded no new
swap-ins or swap-outs and reported 73% system-wide memory free. This is a short
startup observation, not an idle guarantee. Another process snapshot found the
population importer and Gaia-light builder each using roughly one CPU core.
Schedule heavy imports/derived-data builds outside interactive viewing when
possible; changing the renderer alone cannot remove their external-drive load.

Recommended order after the changes above:

1. Publish validated compressed Arrow generations to reduce external-drive I/O.
2. Persist verified small image thumbnails and bound overview texture pages.
3. Add a global memory budget for inactive catalogues, models and image states.
4. Add an on-disk native-ID/alias search index keyed to source hashes, retaining
   exact full-catalogue semantics without streaming every label for each query.
5. Consider a versioned persisted compact numeric index and incremental loading
   status; preserve complete source verification and fail clearly if backing
   files become unavailable. Preload manifests and nearby detail pages only.

Do not clear the OS file cache, delete build outputs during an active build, or
remove acquisition/source data as a performance measure. Those actions do not
address the rendering or resident metadata costs measured here.

## Evidence and validation

`datasets/performance/system/` contains the process/system snapshot,
`cache-inventory.json`, lossless `compression.json`, native full-catalogue
screenshots and JSON sidecars, and timed run logs. The catalogue test compares
eager and lazy field values bit-for-bit, selection indices/GPU bytes for every
kind/quality combination in sky and distance modes, native search behavior,
cache eviction/reload and cancellation. The optional local-catalogue test runs:

```sh
cargo test --release -p starmaps-app extragalactic_catalogue --lib
cargo test --release -p starmaps-app lazy_details_match_eager_rows_filters_search_and_eviction --lib -- --ignored
cargo test --release -p starmaps-app --bin starmaps-app
.venv/bin/python scripts/benchmark_galaxy_cache_compression.py
```

See [GLADE GPU rendering measurements](glade_performance.md) for the existing
GPU density/individual-marker benchmark and its measurement limits.
