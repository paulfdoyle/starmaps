# Rust rewrite and larger star populations

Status: normalized formats, Rust importers and the [first standalone Rust/wgpu viewer](rust_viewer.md) are implemented. The native viewer covers catalogue switching, both projections, fixed-position mouse look, native-data colours and batched GPU drawing. Later streaming/indexing work below remains planned. The Python app remains the reference; both apps default to Current.

## Goals and existing constraints

Preserve the two primary views: an external 3D map and a sky viewed from the Sun with a fixed observer, mouse look and wheel zoom. Unknown distances remain available in the solar sky and unavailable as external physical points. Keep the current rectilinear projection and 60° default field; catalogue expansion must not reintroduce a whole-sky lens projection. Preserve current controls and star selection before adding new presentation modes.

Distinguish four scale measures in every benchmark: **source records on disk, normalized distinct entities, resident records, and drawn instances**. A million-record catalogue need not produce a million draw calls or visible points. More faint stars belong in an explicitly deeper survey preset; the naked-eye V ≤ 6.5 preset should not become denser just because the catalogue is larger.

The root Cargo workspace contains `starmaps-core`, `starmaps-catalog` and `starmaps-app`. The old `rust_code/` prototypes mentioned in the repository guidelines are not present in this checkout. The importer handles Hipparcos v1 and the [streamed Gaia v2 adapter](gaia_normalization.md). The native app reads current JSON and pinned BSC recovery data directly in Rust, and reads verified Arrow caches for Hipparcos/Gaia. Its CPU f64 projection and batched egui/wgpu mesh are the first renderer milestone; GPU projection and tiled streaming remain later work.

Observed current design:

- `catalog.py` loads a monolithic JSON through pandas/Astropy, prepares Galactic directions and physical positions, and retains per-star descriptive strings.
- `bco1.py:load_custom_star_data` converts mixed text/numeric columns into a NumPy object array. `generate_star_sprites` constructs a Python `StarSprite` for every loaded record.
- The main loop uses a Numba rotation kernel, then loops through selected stars to update sprite positions. `CustomSpriteGroup.draw` performs individual additive blits. The selected set is broader than the on-screen frustum; clipping does not eliminate per-object CPU work.
- These are potential scaling constraints, not a measured ranking of runtime costs. Numeric rotation is already compiled; a language-only rewrite does not establish a speedup. Profile loading, object construction, culling, update, drawing, labels and picking separately.

A local four-load measurement is saved in [the loader baseline](../data/processed/planning/catalog_loader_baseline.json). It records input checksum, machine context, timings and method. This measures only `load_catalog` after imports in one process, not cold disk startup, sprites, rendering, peak RSS or GPU performance. Do not extrapolate its timing linearly to millions of stars.

## Target structure

```mermaid
flowchart LR
    S[Source archives and TAP jobs] --> A[Python acquisition adapters]
    A --> R[Immutable native snapshots and manifests]
    R --> N[Normalization and scientific verification]
    N --> P[Partitioned Parquet measurement tables]
    P --> C[Rust catalogue builder and indices]
    C --> B[Versioned render chunks and metadata index]
    B --> V[Rust viewer with GPU batches]
    O[Python and Astropy reference fixtures] --> C
    O --> V
```

Python remains useful for acquisition and independent scientific checks. Rust incrementally takes over normalization/indexing where justified and owns the final viewer. Avoid per-star Python/Rust calls; exchange tables or entire batches during migration. The final hot frame path should not depend on Python.

Proposed workspace boundaries, created in the first implementation phase:

| Crate | Responsibility | Must not depend on |
| --- | --- | --- |
| `starmaps-core` | Typed identities/units, coordinates, observer/camera transforms, photometry and eligibility | Windowing or GPU state |
| `starmaps-catalog` | Versioned table/cache IO, batch validation, provenance, indices and chunk building | UI |
| `starmaps-render` | GPU buffers, frustum/brightness selection, instanced stars, picking | Source-service network clients |
| `starmaps-app` | Window, input, view state, HUD and background loading orchestration | Implicit catalogue downloads during viewing |

Prefer `wgpu` for graphics/compute, with a window/input layer such as `winit` and a small UI integration selected in the renderer spike. It supports Metal, relevant to this Mac, as well as other native backends. [wgpu documentation](https://wgpu.rs/). Use columnar batch IO rather than serializing millions of objects through JSON; Arrow/Parquet interoperability is available in Rust. [Arrow Rust](https://arrow.apache.org/rust/arrow/). Pin compatible versions and commit Cargo.lock after a small build/render experiment validates the combination; this proposal does not claim untested crate versions work together. An ECS framework is optional, not required for a static array of stars.

## Data contracts to establish first

Scientific tables retain full measurements and provenance. Runtime structures contain only fields needed by the selected view and indices back to metadata:

| Concept | Proposed representation / invariant |
| --- | --- |
| Source identity | Catalogue + release + exact source ID; Gaia numeric ID held as 64-bit integer, JSON interchange as an exact decimal string |
| Internal entity identity | Stable dataset-scoped key with source associations; component and system keys distinct |
| Astrometry | f64 RA/Dec, frame, reference epoch, proper motions with convention/units, optional radial velocity and uncertainties |
| Direction | Derived f64 unit vector at a declared display epoch; independent of distance |
| Physical position | Nullable f64 position in pc with distance method/quality; absent when unknown |
| Photometry | Band, value/flux, uncertainty, statistic/epoch, component or system scope, original source reference |
| Display choice | Versioned policy selecting measurements/transformations; never overwrites source photometry |
| Descriptions and names | Separate indexed/string tables, loaded for selection/labels rather than copied per frame |
| Render cache | Schema version, parent dataset/checksums, frame/epoch, display policy, chunk bounds and rebuildable numeric buffers |

Use small Rust types for degrees/radians, mas/arcsec and parsecs at processing boundaries. Nulls and invalid states remain explicit; do not encode distance-unknown as a position at the origin. Store source epoch separately from equinox/frame and display epoch. An unavailable proper motion is not a measured zero.

Crossmatch associations can be one-to-many or ambiguous. The 41 combined-light review cases and Alrescha are tests for the model: never attach system flux to each component, and never sum an already combined measurement again. Only combine distinct component measurements in a compatible band. Keep a stable lookup from GPU pick IDs back to dataset/entity identity; a pick ID is not a truncated Gaia identifier.

Keep scientific positions and observer coordinates in f64. Convert to f32 only after subtracting the observer/camera origin as appropriate, or when building solar unit-direction buffers. Quantization must pass projection error tests. Camera and observer are separate: moving an external inspection camera must not silently change which observer's apparent magnitudes are displayed.

The future view from another star can reuse the observer transform for objects with physical positions and appropriate luminosities. Distance-unknown solar directions cannot simply be reprojected from that star. Earth-specific horizon, atmosphere, time and location remain later work.

## Rendering strategy

1. Build a compact array of numeric instances; use shared point/glow geometry and instanced GPU draws. Do not allocate an OS/UI object, mesh or texture for each star.
2. Store sky chunks by a documented HEALPix scheme and magnitude ranges, with conservative angular bounds. Find candidate chunks from the camera field before finer frustum selection. Keep the bright subset resident and stream fainter tiles asynchronously. Ensure epoch/proper-motion bounds cannot cull a star that moves into the view.
3. For the external map, use a 3D chunk hierarchy/octree with bounding volumes and distance-quality masks. A sky index alone is insufficient for a relocated spatial observer or a volume selection.
4. Start with CPU chunk culling and GPU vertex projection. Add compute compaction/indirect drawing only when profiling warrants it and the target adapter supports it. A simpler batched fallback should work without requiring every advanced GPU feature.
5. Change orientation and zoom through uniforms. Avoid rewriting all star positions or transferring all metadata every frame. Recompute chunk membership when needed; never block input/rendering on network or file IO.
6. Limit glow area and use levels of detail to control overdraw in crowded fields. Keep important bright points explicit; distinguish statistical background layers from individually resolved catalogue sources. Do not claim a visual density map is a complete list of stars.
7. Use a GPU picking buffer or an indexed screen-space candidate search. Resolve labels and information cards only for a bounded set. Avoid scanning every stored source for every click or label placement.

For the solar sky, rotate the sight direction around the fixed observer; zoom changes field of view, not observer position or brightness. Clip behind-camera stars and use the same projection for labels/highlights. Render observer-visible unresolved systems according to explicit component policy before applying the selection limit. Keep labels and special overlays separate from the bulk star pass.

## Scale and memory budgets

First demonstrate **100,000 records**, then **one million**, then **ten million on disk with bounded streaming**. These are engineering targets, not catalogue completeness claims or promised throughput. The Tycho catalogue's millions of directions do not imply millions of trustworthy 3D distances.

A proposed 32-byte instance contains three f32 position/direction components, one f32 intensity, packed color, a chunk-local picking ID, flags and a size parameter. Derive and verify the actual Rust/WGSL layout before relying on this estimate. A provisional 256-byte scientific working-record budget is for planning; strings, uncertainties, associations and indices can exceed it and should be paged separately.

| Records | One 32-byte GPU instance buffer | 256-byte scientific working records |
| --- | ---: | ---: |
| 100,000 | 3.2 MB | 25.6 MB |
| 1 million | 32 MB | 256 MB |
| 10 million | 320 MB | 2.56 GB |
| 100 million | 3.2 GB | 25.6 GB |

Decimal units; these exclude staging/compaction copies, swapchain, depth/picking targets, indices, source tables and allocator overhead. Apple unified memory does not make duplicate buffers free. Do not estimate compressed download sizes from GPU record sizes.

Start with configurable budgets of 2 GiB CPU cache and 512 MiB GPU allocations for star data, reserving room for other resources. Evict/reduce detail when a limit would be exceeded. The inspected machine has 48 GiB physical memory; that is a hardware context, not permission to consume all of it. Check disk free space before a fetch/build and estimate simultaneous raw, normalized, indexed and temporary outputs.

Provisional viewer goal: 60 Hz at 1920×1080 with the HUD open, while turning, zooming and picking through the million-record tier. Measure p50/p95/p99 frame times, stalls, load latency, CPU/GPU time, peak RSS and resident/drawn counts. State the Mac model, backend, power state, resolution, magnitude limit and dense/sparse sky fields. Headless software rendering establishes correctness, not a Metal performance result. Report failures and revise the budgets or target after the spike.

## Implementation sequence and gates

| Phase | Deliverable | Gate before expanding |
| --- | --- | --- |
| 0 — acquisition contracts | Full Hipparcos snapshot adapter; Gaia schema/count/partition planning | Complete selections and metadata preserved, resumable transfer behavior tested; current inputs unchanged |
| 1 — Rust core/importer | Cargo workspace; typed batch importer for current + Hipparcos data; coordinate/photometry reference fixtures | Same initial view membership and geometry as Python, with explicit differences reported; cache round trips preserve IDs/nulls/provenance |
| 2 — GPU parity viewer | Current dataset in both views; head look, wheel zoom, filters, cards and shared projection | Existing control/geometry invariants ported, constellation checks and target-Mac visual review; old app still runnable |
| 3 — 100k / 1m tier | Larger normalized data, chunk selection, batches and measured benchmarks | Bounded memory and no input stalls; dense-field and picking results recorded; band/system policies agreed before scientific release |
| 4 — streamed larger tier | Ten-million-on-disk dataset, cache eviction, progressive loading and 3D index | Cancellation, rapid turns, tile seams, sparse/dense regions and memory pressure tested; no duplicate flux or unexplained coverage loss |
| 5 — deliberate replacement | Reviewed catalogue/display policy and new default launcher | Correctness/performance report, reproducible build, rollback to named prior app/data bundle |

Do not combine a new source, photometry policy, coordinate convention and renderer in one unreviewable change. Compare Rust to the frozen existing behaviour first, then apply deliberate scientific corrections independently. Further investigation of the 180 bright-set changes can resume once the acquisition and representation contracts make those decisions traceable.

## Validation and benchmark fixtures

Export fixtures from the existing Python/Astropy reference with source checksums and expected units, directions, physical positions/masks, magnitude calculations and projected screen coordinates. Keep the existing Python suite as a migration reference, then implement equivalent Rust assertions without making Python a runtime dependency. The initial headless importer already has a full-record independent Astropy comparison; camera/rendering parity remains future work.

Required cases include the 51 distance-unknown sky stars; synthetic reference-marker exclusion; missing/negative/zero parallaxes; Sirius's arcsec/mas conversion; an absolute-magnitude example away from 10 pc; coordinate poles and RA wrap; high proper motion with epoch propagation; a full turn and inverse turn; north-up/east-left Orion; clipping; distance-independent solar positions; fixed observer during dragging and zoom; FOV bounds on wide/portrait windows; system/component flux and distinct identities larger than 2^53.

For floating-point parity, set tolerances from a pixel/angular error budget rather than binary equality. Start with <0.1 pixel projection deviation at the benchmark viewport and documented photometric tolerances, then tighten when the f32 cache is characterized. Independently validate a few analytic cases so agreement with a Python bug is not the only check.

Benchmark a reproducible camera path in Orion, a dense Milky Way field and a sparse field at each tier, both views, with labels on/off and picking active. Use separately labelled synthetic stress data if a real verified tier is not yet available; synthetic stars cannot demonstrate catalogue completeness. Save manifests and machine-readable measurements with every result.

## Immediate next work

The [full Hipparcos downloader](hipparcos_downloads.md), normalized measurement schema, `starmaps-core` and first Hipparcos Parquet-to-Arrow importer are now implemented. Gaia acquisition, quality review, v2 normalization and streamed import are now verified. The [catalogue collection](gaia_normalization.md#select-and-compare-catalogue-versions) keeps versions independently selectable, supporting catalogue-evolution comparisons. The [catalogue queue](catalog_queue.md) tracks later adapters. A legacy JSON adapter and the first rendering experiment remain separate tasks; compare a batched wgpu point/glow pass with the existing sprite path and choose final scale targets from measurements before deeper catalogue acquisition or expensive GPU culling.
