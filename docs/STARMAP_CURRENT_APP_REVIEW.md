# StarMap — Current application against the programme plans

**Review date:** 2026-12-29.  
**Scope:** local source, manifests and existing verification artifacts; no installed-app launch, control, replacement or new live-GUI certification.  
**Owner-selected next milestone:** complete the galaxy science and exploration workflow.  
**Delivery detail:** [Visual exploration, learning and scientific depth](STARMAP_EXPERIENCE_DELIVERY_PLAN.md), with the full [scientific capability backlog](STARMAP_GALAXY_SCIENCE_DELIVERY_PLAN.md).

## 1. Assessment

We already have a substantial native application. The imported plans were
written against a GitHub tree that did not contain the active local Cargo
workspace. Their instructions to locate the renderer, choose a toolkit, find
the rover and add the first galaxy catalogues need updating. Retain the current
implementation and complete coherent workflows rather than repeat those tasks.

This inventory describes source-tree capabilities, including changes not yet
installed. A feature being present is distinct from being scientifically
validated for every use, accessible to all users, packaged independently of the
development repository, or approved for public/educational deployment.

## 2. Current implementation and evidence

| Area | Present in the current workspace | Remaining gap / qualification |
| --- | --- | --- |
| Native desktop foundation | Root Cargo workspace: `starmaps-core`, `starmaps-catalog`, `starmaps-app`, `starmaps-db`. Rust UI/rendering uses eframe/egui 0.33.3, wgpu 27.0.1 and the Metal backend on this Mac. | Continue this stack. Scene/domain/UI boundaries exist but are not a complete shared command/preset API. Cross-platform, accessibility and standalone packaging need their own evidence. |
| Native navigation | Shared Views menu, star/sky/galaxy/planet/spacecraft routes, focus, camera history, Back/Home, layered controls and named galaxy search. | Cross-domain interaction and state persistence remain uneven; the HTML study is not the implemented native shell. |
| Stars and Earth sky | Bright-star, Hipparcos and Gaia paths, observed faint-sky data, observer/date controls, tracking, constellations and Solar System sky. | Coverage, selection and distance eligibility remain explicit. Some runtime ephemeris work uses a local Python helper; do not describe the whole product as dependency-free. |
| Integrated galaxies | HECATE, NED-LVS, GLADE+ and linked SGA images/shape metadata; dataset toggles; nearby-quality policy; closest 1,000; named navigation regions and wide-scale exploration. | Counts are linked catalogue entries, not a certified census of distinct physical galaxies. Region bookmarks/bubbles are not measured group memberships. |
| Loading and performance | Spatial hierarchy, asynchronous queries, bounded drawing detail, page/shape-metadata LRU, on-demand SQLite details, persistent shape assets and selected-image priority. | Retain and profile these paths. Incremental spatial publication and stable cross-generation identities are future work. |
| Native galaxy comparisons | Milky Way/Andromeda physical-scale composition and optional distance/size guides exist. | These are different from controlled cross-catalogue comparison. The fixed-distance/brightness HECATE–NED–GLADE blink exists as an offscreen artifact/HTML viewer, not a finished native science tool. |
| Search | The native galaxy search filters the curated `Named` collection. Native catalogue views can search their source data. The local detail index stores requested rows and exact aliases. | There is no complete, unified, responsive search across every galaxy identity/alias. A cached-alias miss is not a catalogue absence. |
| Scientific inspection | Native values, source credits, distance-quality controls, explanatory guide, observational tracers and labelled model limitations. | A unified inspector comparing all matched catalogue measurements, reference frames, conflicting distances and matching evidence is incomplete. |
| Velocities / Cosmicflows | HECATE radial measurements plus the CF4gp grouped reconstructed velocity field are implemented, with frame/error labels and bounded on-demand rendering. | A field is not the CF4 individual-distance galaxy catalogue. Its roughly 21 Mpc cells do not resolve cluster cores or galaxy trajectories. Preserve those distinctions. |
| Structure investigation | Real catalogue positions, slices, source filtering and sampling/count audits. | A complete footprint/selection-function product, calibrated density/void analysis, sourced physical memberships and reproducible science exports are missing. An empty plot is not a measured void. |
| Cosmological coordinates | The current map preserves adopted native radial distances and labels their limits. | A versioned common cosmology with comoving/luminosity/angular-diameter distances and lookback-time products is not implemented. Changing camera position does not create an observation from a new cosmic location. |
| Solar System | Planet/moon/dwarf-planet inspection, source-based snapshots, orbital diagrams, clock controls, spacecraft/site browsing and nested return navigation. | Some orbital phases/diagrams are illustrative. This is not a complete historical mission registry, arbitrary-epoch ephemeris service or finished Earth–Sun–Moon teaching lab. |
| Mars local driving | Native Rust/wgpu terrain renderer, articulated rover and bounded measured-terrain driving lab with declared physical limitations. | Hypothetical driving/soil effects remain simulations, not recorded historical motion or measured soil fields. |
| Mars full journeys | Four recorded-route experiences, local-site transitions, panoramas and evidence work exist. | On macOS, `mars_journeys_ui.rs` hosts WKWebView and a Python loopback service. This is an existing hybrid adapter, not an all-Rust journey renderer. Preserve its assets/behaviour while planning incremental native parity. |
| Education | A sourced context-sensitive galaxy Guide and explanatory scenes exist; nineteen lesson specifications and an HTML study were imported. | No complete native lesson package/runner, prediction–measurement–explanation record, authoring/review workflow, teacher release or reusable experiment service was found. Guide prose is not evidence that the lesson library is implemented. |
| Interstellar dust | Observed sky imagery can show dust lanes; Mars has explicitly simulated local dust effects. | Neither is a registered 3D interstellar extinction volume. Edenhofer/DECaPS/Bayestar ingestion, uncertainty/no-data masks and validated attenuation are not present in the reviewed native pipeline. |
| BCO / presenter / AI | Proposed profiles, cue flow and interaction study exist in documentation/HTML. | No verified native presenter/audience delivery, reviewed public content pack, venue acceptance or shared grounded tutor was established. These remain later work. |

Evidence entry points:

- [Cargo workspace](../Cargo.toml), [app dependencies](../crates/starmaps-app/Cargo.toml), [native view routing](../crates/starmaps-app/src/app_navigation.rs).
- [Integrated map](../crates/starmaps-app/src/extragalactic_unified.rs), [native controls](../crates/starmaps-app/src/extragalactic_galaxy_controls.rs), [comparison/search](../crates/starmaps-app/src/extragalactic_galaxy_comparison.rs), [on-demand detail index](../crates/starmaps-app/src/extragalactic_detail_index.rs).
- [Runtime caches and test scope](runtime_galaxy_caches.md), [recorded actual-data results](../datasets/performance/runtime-galaxy-caches/verification-summary.json), [controlled comparison receipt](../datasets/performance/unified-galaxies/region-previews/great-attractor-blink-common-distance.json).
- [Velocity overlay](galaxy_velocity_overlay.md), [CF4 source/runtime manifest](../datasets/galaxy-velocities/manifest.json), [structure guide](galaxy_structure_guide.md), [3D evidence](galaxy_3d_evidence.md).
- [Native local Mars UI](../crates/starmaps-app/src/mars_drive_ui.rs), [native GPU terrain](../crates/starmaps-app/src/mars_gpu.rs), [hybrid journey host](../crates/starmaps-app/src/mars_journeys_ui.rs), [Mars capabilities and limits](mars_rover_simulation.md).
- [Planetary systems](planetary_systems.md), [spacecraft/site implementation](space_exploration_and_fiction.md), [Earth-sky helper boundary](../crates/starmaps-app/src/earth_sky_ui.rs).

The recorded cache walkthrough uses a 24,055,943-entry linked map and real M31
and SGA observations. Its repeat recorded 7.36 ms p95 GPU/render-fence frame
time, excluding native presentation/vsync. That is existing evidence, not a
fresh benchmark of every subsequent UI change or the installed binary.

## 3. Decisions that change the programme sequence

1. **Keep the existing Rust stack and core views.** Do not create a replacement
   shell, new Bevy application or production web frontend to follow the mock-up.
   Reuse UI patterns incrementally in the app already built.
2. **Finish the visual galaxy journey first:** find → approach → orbit/read →
   return. Review Home/M31/Great Attractor before expanding controls. Add short
   contextual learning next; controlled comparison, deeper measurements and
   reproducible save/export follow as optional tools. The previous sequence put
   scientific tools before the basic experience and learning; E0–E5 corrects it.
3. **Do not add another large survey first.** More rows do not fix a confusing
   visual hierarchy, weak scale cues, incomplete matching or uncontrolled
   comparison distances. Reuse the spatial index and downloaded observations.
4. **Preserve Mars work without calling the hybrid path native-complete.** Reuse
   the native local driver and recorded terrain/route assets; plan a typed route
   adapter and native journey parity separately. Do not remove the working host
   before that parity exists.
5. **Keep full dust, mission-history, classroom and exhibition programmes later.**
   They can reuse the resulting scene/snapshot/measurement interfaces, without
   becoming prerequisites for finishing galaxy exploration.

## 4. Foundation issue: the active source is not yet a shared Git baseline

At review, `git ls-files -- Cargo.toml Cargo.lock crates` returned no tracked
files. GitHub `main` contains the new plans, while the working native workspace
and much local documentation remain untracked. An upstream commit alone cannot
identify the source that produced the current app or performance results.

Before a substantial new implementation, prepare a reviewable **source-only
checkpoint**: the active crates, dependency lock, necessary scripts/schemas,
small fixtures and source/licensing manifests. Review ignore/retention rules
first; do not run `git add .`, stage catalogue stores, image collections, caches
or `target/`, or copy large raw scientific data into Git. Separate portable
fixture checks from tests requiring local downloads, a GPU or a venue. This
review does not stage, commit, push or move any of that work.

## 5. Scientific work that must stay explicit

- Native distances, a frozen comparison distance and cosmological derived
  distances are different policies. Preserve the measurements and expose which
  policy is active; a source toggle must not silently change a coverage study.
- Curated names, linked identities, unresolved matches, galaxies, other
  astronomical objects and image observations are different entities. A blur
  near M31 need not be another galaxy. Keep source classifications and unknowns.
- Density-looking patterns can reflect survey footprints, magnitude limits,
  photometric-redshift errors or unresolved duplicates. No geometric filament,
  void or group boundary should be invented to make the view look structured.
- An expansion/peculiar-velocity exercise must not reuse a distance inferred
  from the same redshift as if it were independent evidence. Radial velocities
  and reconstructed 3D fields also have different frames and error semantics.
- Calibrated dust attenuation must not be added a second time to already
  reddened observed photometry. A dust map's missing cells are not zero dust.

The imported release tables are planning inputs, not acquisition manifests.
Record exact release/product/quality choices before adding data. For example,
ESA's [Euclid DR1-Foundation documentation](https://euclid.esac.esa.int/dr/dr1/expsup/)
separates its released images/catalogues/redshifts from later precision shape,
selection-function and cluster products. A detection total is not the number
of objects with usable 3D distances. No new download is authorised by this review.

## 6. What success looks like for the next milestone

A new user opens an inviting galactic neighbourhood, recognises the Milky Way
and Clouds, approaches Andromeda, reads a short useful explanation and returns
to the same view. Places leads to Local Group, closest 1,000 and Great Attractor;
zooming progressively resolves detail without stutter. A short optional discovery
explains size and distance without exposing a research panel.

On request, an investigator can blink catalogue coverage at fixed positions,
camera and appearance, inspect measurement disagreements, select a cohort and
save/reopen/export real evidence. The dataset toggles stay visible during that
comparison. This depth shares the same scene and data; it does not become the
default screen. Original photographs and classifications remain preserved.

The [experience plan](STARMAP_EXPERIENCE_DELIVERY_PLAN.md) specifies journeys,
control/layout budgets, implementation sequence and visual/usability/performance
gates. The [scientific backlog](STARMAP_GALAXY_SCIENCE_DELIVERY_PLAN.md) retains
exact source, selection and reproducibility requirements.

## 7. Additional GitHub documents synced in this review

Commit `57315aa` adds seven files: the standalone
[stellar catalogue and coverage plan](STARMAP_STELLAR_CATALOGUE_AND_COVERAGE_PLAN.md),
[preservation index](archive/STARMAP_PRESERVATION_INDEX.md),
[source register](archive/STARMAP_SOURCE_REGISTER.md), preserved conversation,
original dust document, artwork and image provenance. They add detailed context;
they do not add application capabilities. The archival files remain unchanged.

The new stellar plan's streaming, quality, unknown-distance and source-identity
requirements fit the existing local-first architecture. The current Gaia
acquisition/render paths already exist, so its pilot-ingestion outline is not
an instruction to download the release again. Reconcile exact acquired tables,
columns and eligibility against manifests; a selected main-source projection
is not every release product or a uniformly reliable 3D census. Its coverage
inspection belongs in optional Data, while an ordinary learner gets a concise
explanation of what is observed and what is unknown. The preserved discussion
also explicitly supports shared Explore, Learn and Investigate goals. The new
experience plan makes that hierarchy concrete without reducing the original
scientific/educational specifications to summaries.
