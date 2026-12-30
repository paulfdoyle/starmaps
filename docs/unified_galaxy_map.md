# Integrated galaxy map

Implemented in the shared sources. No installation, app launch, native window or GUI control was used for this work. The separate installed-app verification session was left alone.

## Behaviour

The normal galaxy view is now the integrated map (`--galaxies-catalogue combined`, the default). HECATE, NED-LVS, GLADE+ and SGA have independent checkboxes. Toggling them keeps the camera and selects the best admitted distance for each linked entry. SGA supplies angular geometry and observations; its explicit, position-checked PGC links obtain radial placement from the distance catalogues. SGA does not acquire invented independent distances.

The same scene offers the nearest 1,000 eligible galaxies, the named-galaxy list and alias/PGC search, and bookmarks for the Local Group, Virgo, Fornax, Centaurus, Norma/Great Attractor, Perseus, Perseus–Pisces and Coma regions. Region bookmarks are navigation areas, not membership catalogues. Native per-catalogue views and the photograph browser remain accessible.

The starting view now frames a 300 kpc-wide Milky Way neighbourhood with both Magellanic Clouds. Back/Home, animated galaxy focus, zoom landmarks, on-screen labels and a distance-method legend provide navigation. Data contains integrated-source isolation and access to each original native view. View contains the reference grid and explicit depth/structure slabs; normal exploration clips to the rectangular screen rather than a sphere. Slice boundaries are filtered before aggregation, with bounded clipping-count reuse. See [Galaxy Home and structure controls](galaxy_home_view.md) for the current interface and verification.

Far objects use weighted spatial aggregates; zooming reveals individual centres and simple thick 3D shapes. Photographs are never rotated as galaxy surfaces in this map. Up to 128 resolved objects receive geometry per spatial query; at most 12 visible objects request photographic light samples, with two background image requests per batch and a separate selected-object slot. The 503 prepared atlas models, including Andromeda, are loaded individually on approach, rather than loading their complete collection. SGA and survey models use the existing checked observation loader. A loaded photographic volume replaces its basic shape. Unknown sizes use small 3D markers rather than large assumed galaxies.

The map queues **zero overview photographs**, builds no sky texture atlas, and caps photographic samples at 48,000 per frame (24,576 for the selected object). Original-image provenance, source validation, cache budgets and inspector access remain intact. Increasing model detail does not move its catalogue centre: the image's native registration is retained separately from its active distance/position solution.

## Data and identity

The completed actual-data build verified all 50 published Arrow parts: 25,905,049 native records. It produced 24,055,943 eligible linked map entries with all distance sources enabled, represented by 24,173,756 alternative-placement records. These are **not a certified unique-galaxy census**: exact unique PGC/supplied-name links plus 30 arcsec consistency resolve some overlaps; ambiguous/unmatched overlaps remain separate. Native measurements and classifications are unchanged. Non-galaxy object types and unknown-distance entries are held from the 3D population map and remain available in the native catalogue/sky views.

The default placement policy excludes flagged unreliable redshift solutions and particularly uncertain near-zero redshift distances. Independent-distance categories take precedence, then spectroscopic/native solutions ahead of photometric solutions, with catalogue priority and deterministic row locators resolving ties. The nearest-1,000 selection excludes photometric-only solutions and requires an independent-distance category below 2 Mpc. It ranks native Float64 positions relative to the adopted Milky Way centre before rounding display positions.

Photometric-distance estimates remain in the full map and are coloured separately. Selection footprints, measurement errors and unresolved overlaps can create apparent structure. Coordinates preserve native radial distances; luminosity distance is not silently interpreted as comoving separation. This implements the nearby exploration mode from the [review](unified_galaxy_view_proposal.md), not a new cosmological reconstruction or physical group-membership database.

## Performance and refresh

`scripts/build_unified_galaxy_map.py` publishes immutable octree generations into `~/Library/Caches/Starmaps/unified-galaxies-v1`. Source bytes/checksums and row counts are verified before the pointer changes atomically. Seven activation masks retain exact counts and distance fallbacks without expanding the whole string catalogue seven times. Numeric leaf records are 40 bytes. The actual generation has 91,148 nodes, approximately 967 MB of leaves and 37 MB of angular-shape metadata. Native strings and image pixels remain lazy.

The native view has one spatial-query worker, one active query and a coalesced latest viewport. Its decoded leaf-page cache uses individual LRU eviction with a 32 MiB payload/entry target, rather than whole-cache resets. A degenerate oversized leaf can occupy the cache alone; records are never truncated to meet the target. Shape-metadata lookups also use individual LRU eviction. Orbiting/zooming redraws existing world coordinates immediately while another spatial query runs. Native row reads now run on a separate bounded detail lane, backed by an on-demand local SQLite detail/alias index and retained projected Arrow pages. Old scene retirement, source probing and generation opening stay off the UI thread. Source changes start a separate preparation process; the last valid scene remains visible throughout. Missing storage or failed preparation retains the previous index. Preparation uses two DuckDB threads, a 4 GB database working limit and an 8 GB temporary spill limit. The current and previous completed generation are retained; unpublished interrupted builds are removed under the exclusive builder lock on the next attempt.

Photo-derived local samples and proxies are reusable on-disk assets keyed by the original image, complete receipt, RGBA input, angular registration, requested detail and algorithm/evidence version. Original-image verification still precedes reuse. The local detail index fills only requested rows; its alias lookup is not a complete global catalogue search. Nearby metadata is resolved independently of a sparse all-depth point sample, so an approaching downloaded galaxy does not disappear behind the overview sampling budget. See [runtime cache implementation and actual-data tests](runtime_galaxy_caches.md).

Refinement prioritises the focus rather than fixed octant order. Subpixel cells and small projected leaf regions remain aggregated, preserving broad structure rather than spending the draw budget on nearby points first. Draws stay near/below 40,000 instances, with a small allowance for splitting very large integer weights exactly. Coarse locations are approximations, clearly labelled; counts are preserved. Conservative frustum bounds use the far depth for culling and the near depth for detail estimation.

The integrated GPU pipelines compile on a device worker. A cold offscreen test exposed a 79 ms synchronous compilation frame before this change; subsequent tests exercise the asynchronous path. This does not claim that all operating-system/driver startup costs are eliminated.

## Verification

No installed app was replaced and no native presentation/vsync measurement was made. Verification uses source tests, the actual published catalogues, headless egui and offscreen Metal rendering.

Measured on this machine (Apple M5 Pro): actual offscreen rendering had 4.71 ms median, 7.23 ms p95 and 11.24 ms maximum across the warm frames; the initial frames peaked at 8.46 ms. Downloaded 3D detail appeared for 285 frames, including 97 SGA frames, with at most 26,112 photographic points drawn. The 200,000-object arrival test measured 1.61 ms p95 for headless UI construction. These scopes differ: the arrival test excludes GPU work, and neither test includes native window presentation. The independent Milky-Way-centred 200 Mpc scan and spatial query both counted 813,938 admitted entries.

* Python tests exercise identity ambiguity, distance fallbacks, all source-mask count invariants, nearest eligibility, source preservation, failure retaining the previous pointer, and a clustered 200,000-object hierarchy.
* The isolated 200,000-object/380,000-source-record fixture and its 200,001-object arrival generation exercise the actual UI worker while orbiting, zooming and changing datasets. See [headless UI timings](../datasets/performance/unified-galaxies/headless-ui-report.json). No photograph is queued by its overview.
* The actual-catalogue probe verifies all 16 source toggles, all nearest-1,000 masks, 180 moving/zooming queries, reopening the cache and a 200 Mpc volume. See [actual query timings](../datasets/performance/unified-galaxies/actual-query-report.json). An independent streamed scan checks the volume count against the spatial query.
* An offscreen Metal test runs the real UI, GPU callbacks and downloaded models, including Andromeda's prepared guide and a linked SGA observation, through zoom/detail changes and worker reopening. See [actual render timings](../datasets/performance/unified-galaxies/actual-offscreen-report.json), [overview](../datasets/performance/unified-galaxies/actual-overview.png), [Andromeda detail](../datasets/performance/unified-galaxies/actual-detail.png) and [SGA detail](../datasets/performance/unified-galaxies/actual-sga-detail.png). These timings include rendering/submission/fence but exclude native window presentation and vsync.
* GPU read-back tests compare weighted and legacy unweighted counts, in distance and sky projections, against an independent CPU projection.

Commands (none opens a window):

```sh
.venv/bin/python scripts/build_unified_galaxy_map.py
.venv/bin/python -m unittest tests.test_unified_galaxy_map
.venv/bin/python scripts/verify_unified_galaxy_map.py --with-arrival
cargo run --release -p starmaps-app --bin unified-galaxy-probe -- \
  "$HOME/Library/Caches/Starmaps/unified-galaxies-v1" \
  datasets/performance/unified-galaxies/actual-query-report.json
.venv/bin/python scripts/verify_unified_galaxy_map.py --reference-cache \
  "$HOME/Library/Caches/Starmaps/unified-galaxies-v1"
cargo test -p starmaps-app --lib extragalactic_unified
cargo test -p starmaps-app --bin starmaps-app integrated_headless_orbit_zoom_and_arrival -- --ignored
cargo test --release -p starmaps-app --bin starmaps-app integrated_actual_offscreen_orbit_zoom_and_detail -- --ignored
cargo test -p starmaps-app --bin starmaps-app density_counts_match_reference_pixels_and_cache -- --ignored
```

First-time index preparation still scans the native catalogues and can take time; it is background work rather than a frame dependency. Warm opening uses the compact cached nodes and nearby leaf pages. The prebuilt actual-data index is present on this machine. `STARMAPS_UNIFIED_CACHE` selects an isolated cache and disables automatic source rebuilding, for reproducible headless verification. Existing native/illustrated CLI modes remain available explicitly.

## Shared-distance catalogue coverage comparison

The standalone Great Attractor blink chooses the existing all-source distance
solution once per explicitly linked identity, fixes its full position, and then
applies the same 32 Mpc sphere cut. Each frame filters those fixed positions by
native galaxy-type catalogue membership. This includes linked members whose own
distance is missing or ineligible; appearance does not imply an independent
distance measurement. Unmatched records retain their available eligible solution.
Conservative crossmatching remains incomplete, so an unmatched point is not proof
that the other catalogues lack that physical galaxy.

The display retains the preceding preview's camera, target, viewport, bright
three-pixel markers, common colour and brightness reference (three entries per
original pixel). Marker enlargement is for visibility. Counts above the reference
saturate; there is no per-frame brightness normalisation. This uses native radial
distance estimates as a comparison reference, without changing source data or
claiming a new comoving reconstruction. The comparison canvas is separate from
the evolving app controls, so its viewport remains exactly reproducible.

Rebuild without opening or modifying the installed app:

```sh
.venv/bin/python scripts/build_galaxy_coverage_comparison.py
cargo test --release -p starmaps-app --bin starmaps-app integrated_great_attractor_common_distance_comparison -- --ignored --nocapture
.venv/bin/python scripts/make_galaxy_blink.py --common-distance
```

Artifacts and verification receipts are written to
`datasets/performance/unified-galaxies/region-previews/`. The preparation checks
byte-identical positions for every shared ID in the actual GPU input files; the
offscreen test checks GPU counts and the fixed brightness reference; the blink
builder checks that decoded animation frames match their input PNGs exactly.
