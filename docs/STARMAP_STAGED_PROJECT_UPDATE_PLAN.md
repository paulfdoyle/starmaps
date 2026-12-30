# StarMap — Comprehensive staged project update plan

**Plan version:** 1.0, 2026-12-29.  
**Status:** Proposed execution plan, based on the current source review and native UI previews. Dates and staffing are not committed.  
**Production target:** the existing native Rust desktop app, using eframe/egui + wgpu.  
**Immediate priority:** complete the galaxy exploration, learning and optional investigation workflow.  
**Current operational constraint:** leave the installed application and its native GUI alone while the other task finishes. This planning change does not implement features, install software, launch a test window, acquire data or push changes.

**Storage/acquisition revision:** MoveSpeed is the main home for authoritative
data stores and retained raw material. The internal SSD prioritises bounded
runtime working data. Follow the [MoveSpeed, retrieval and acquisition plan](STARMAP_DATA_STORAGE_AND_ACQUISITION_PLAN.md)
for migration M0–M6, existing-holding reconciliation, new source priorities,
end-to-end retrieval optimisation and post-format performance testing. New bulk
acquisition waits for qualified storage and a real product inventory/budget.

## 1. Purpose and planning hierarchy

Update StarMap incrementally into a compelling astronomical visualisation,
learning and investigation application. Preserve the working renderer,
catalogues, caches, original imagery, rover work and scientific source detail.

The experience follows **Explore → Understand → Investigate** around the same
scene. Exploration opens immediately. Explanations appear in context. Scientific
tools become available when requested. Each depth uses the same validated
measurements, with concise model/coverage status visible where it matters.

This document is the main execution sequence across the project. Its stages
refer to the existing detailed specifications rather than replace them:

| Document | Responsibility |
| --- | --- |
| [Data storage and acquisition plan](STARMAP_DATA_STORAGE_AND_ACQUISITION_PLAN.md) | MoveSpeed migration, hot/local working data, retrieval pipeline, target register and storage-to-frame benchmarks |
| [Current application review](STARMAP_CURRENT_APP_REVIEW.md) | Dated inventory of implemented, partial and missing capabilities |
| [Experience delivery plan](STARMAP_EXPERIENCE_DELIVERY_PLAN.md) | Galaxy journeys, default UI, progressive disclosure and E0–E5 acceptance |
| [Four native UI previews](STARMAP_EXPERIENCE_PREVIEW_REVIEW.md) | Review artifacts for Home, M31, Great Attractor and optional Data |
| [Galaxy scientific backlog](STARMAP_GALAXY_SCIENCE_DELIVERY_PLAN.md) | G0–G5 source, comparison, identity, selection and export requirements |
| [Native Rust development plan](STARMAP_NATIVE_RUST_DEVELOPMENT_PLAN.md) | Existing stack, module boundaries and native platform direction |
| [Programme roadmap](STARMAP_PROGRAMME_ROADMAP.md) | Wider vision and domain relationships |
| Domain, education and BCO plans linked below | Full scientific/content/venue specifications |

Stages here set delivery order. E/G identifiers remain local to the experience
and scientific plans. Completed source work, a static preview, an offscreen
render test, a usable native interaction and an installed release have separate
status; none automatically establishes the next.

## 2. Starting point and constraints

### Reuse what already exists

The dated source review establishes a substantial app: galaxy navigation and
dataset switches; named destinations and closest-1,000 selection; HECATE,
NED-LVS and GLADE+ spatial data; linked SGA observations; progressive 3D detail;
page, local-detail and reusable-shape caches; star/Earth-sky/Solar System views;
native local Mars driving; and recorded Mars journey assets with a hybrid host.
Recheck the affected modules before each stage because other work continues.

The four new UI previews are native Rust/Metal **review-only** layouts. They use
real local scene data and existing rendering. Their proposed controls, learning
links and coverage workflow are not integrated production features. The Great
Attractor preview's 4,198 linked entries describe a particular 32 Mpc-radius
snapshot, not the full map or a certified physical galaxy census.

### Preserve these decisions

- Continue the root Cargo workspace: `starmaps-core`, `starmaps-catalog`,
  `starmaps-app`, `starmaps-db`. Retain the current toolkit and renderer.
- Keep the default UI small: Back, Home, Find, Places, Layers and contextual
  Information. One contextual drawer at a time; dataset switches stay visible
  while the comparison task is open. Do not copy every prototype screen into
  the launch view.
- Keep catalogue centres, source RGB and measurement alternatives intact.
  Estimated 3D structure and recognition glyphs must be understandable as such.
  SGA imagery is an observation layer, not a second distance measurement.
- Keep 3D galaxy shapes at appropriate detail, including SGA. Original flat
  photographs belong in observation/photo views. Do not load every detailed
  model or image before the map becomes usable.
- Preserve source classifications: nearby blurs, photographs, sky-only records
  and non-galaxy objects are not automatically satellite galaxies.
- Store authoritative catalogues, databases, retained raw material, original
  images/terrain and bulk staging on MoveSpeed. Keep the application and bounded,
  rebuildable hot indexes/pages/detail/shape assets internal. Preserve small
  user-created settings as durable user data rather than evictable caches.
- Keep local operation and bounded background work. Reuse Python for data
  preparation/reference validation; progressively remove required runtime
  webview/service dependencies where native parity is the goal.
- Preserve complete domain plans, scientific references and archived material.
  Keep large raw catalogues, images, caches and build outputs outside normal Git
  history. No new bulk survey is a prerequisite for the first milestones.

## 3. Stages and release milestones

| Stage | Outcome | Main dependency | Reviewable result | Existing-plan mapping |
| --- | --- | --- | --- | --- |
| 0 | Reliable baseline, MoveSpeed storage workstream and interaction direction | Existing workspace/previews; drive readiness for migration | Source/data/location inventory, migration/retrieval gates, first implementation tickets | E0; G0 foundation; migration M0–M6 |
| 1 | Simple, coherent native galaxy journey | Stage 0 baseline; four-state review | Home → Find → approach → Information → exact return | E1 |
| 2 | Readable structure and smooth progressive detail | Stage 1 and existing caches | Real-data scale/arrival/refresh walkthrough and performance report | E2 |
| 3 | Useful explanations and one short discovery | Stages 1–2 | Optional galaxy size/distance activity | E3 |
| 4 | Optional Data, indexed search and controlled comparison | Stages 1–3; durable references | Native catalogue coverage/distance comparison with evidence | E4; G0–G2 |
| 5 | Reproducible selections, save/reopen and export | Stage 4 | Complete galaxy evidence exercise and independent replay | E5; G3–G5 |
| 6 | Reliable, distributable native desktop release | Relevant workflow stages | Packaged candidate, recovery/accessibility/presentation evidence | Cross-cutting release gate |
| 7 | Consistent star, sky and Solar System exploration | Shared UI patterns; Stage 6 baseline | Coherent Sun/sky/planet navigation and one visual teaching lab | Stellar/Solar System plans |
| 8 | Native Mars journeys and useful mission history | Existing driver/assets; shared navigation | Recorded route → site/photo → native lab → exact return | Solar System/Mars plans |
| 9 | Reviewed school, adult and university learning packs | Stage 3 pattern; required domain evidence | Small offline lesson packs and reusable learning support | Lesson library |
| 10 | Validated dust and deeper structure/cosmology layers | Stable renderer, storage and science contracts | Bounded data pilots with coverage, uncertainty and numeric validation | Dust/cosmological plans |
| 11 | Staff-operated BCO demonstration | Stable native experience and reviewed content | Cached flat-screen rehearsal and operator recovery | BCO plan |
| 12 | Optional later capabilities | Specific evidence and target decision | Separately scoped AI, touch, web or dome evaluation | Future profiles |

**Milestone A — approachable galaxy explorer:** Stages 0–3 with applicable
Stage 6 checks. A user can enjoy and understand the map without opening Data.

**Milestone B — complete galaxy investigation:** Stages 4–5 with the full
Stage 6 release gate. An investigator can compare, inspect, select, save,
export and reproduce an actual result.

**Milestone C — coherent multiscale education:** Stages 7–9 delivered in small
domain/lesson releases. Existing stars, planets and rover work remain available
throughout the earlier galaxy stages.

**Milestone D — expanded evidence and outreach:** validated Stage 10 pilots and
a separately reviewed Stage 11 demonstration. Stage 12 is optional scope.

Stage numbers give a default order, not an instruction to complete every item
before showing progress. Start hardening in Stage 0 and apply it at every
release. Later content/source audits can proceed independently; integration
work on shared navigation, caches and the installed app must be coordinated.

## 4. Stage 0 — protect the baseline and prepare executable work

**User outcome:** existing work is preserved and the next update has a clear,
testable scope.

Work:

1. Inventory source modifications, untracked Rust/tools/docs, active data
   publications and concurrent work. The active Cargo sources are not yet a
   tracked source baseline in the reviewed repository; verify this again.
2. Prepare a source-only checkpoint proposal: crates, lockfile, required tools,
   small portable fixtures, asset/source manifests and build instructions.
   Inspect ignore rules first. Do not stage entire dataset/cache trees or use a
   broad reset/stash to make the workspace look clean.
3. Record build/source fingerprints, catalogue generations, asset hashes,
   coordinate policies and existing test receipts. Separate portable tests,
   downloaded-data checks, GPU checks and native-window checks.
4. Review the four previews and capture changes in framing, prominence, wording
   and drawer depth. Preserve feedback as concrete changes to the experience
   specification. The previews do not yet establish user acceptance.
5. Define ownership of selection, focus, drawer visibility and saved return pose.
   Specify the first UI slice and its integration boundary. Extend current
   modules rather than reorganise the workspace.
6. Make review artifacts reproducible in a separate output location. Keep
   normal installers and native GUI automation out of this work while the
   installed-app hold remains active.

7. Run the separate MoveSpeed workstream: ready target → inventory Samsung and
   internal bulk/raw stores → verified immutable copy → consistent writable-store
   cutover → location resolution → retrieval/performance qualification → explicit
   old-copy retirement. Do not copy active databases unsafely, use guessed mount
   names or move data while formatting is still in progress. Reconcile stale
   acquisition status/proofs before writer restarts. See M0–M6 in the storage plan.

**Deliverables:** source/data/location baseline, source-checkpoint proposal,
MoveSpeed migration manifest and retrieval-test plan, preview decisions and a
small ordered issue list for Stages 1–3. Formatting/moving/deleting/starting jobs
remain separate execution work, not actions performed by this planning change.

**Exit:** each change can be attributed to known source/data inputs; existing
work has a recovery path; the first native slice has an agreed interaction
contract. Source checkpoint work runs alongside design refinement and is
completed before substantial shared implementation. This planning task does
not itself stage, commit or push source. UI review can proceed while the drive
is prepared; new bulk acquisition and storage cutover require qualified storage
and the migration gates. Keep source locations available until readers switch
and old-copy retirement is authorised.

## 5. Stage 1 — implement the simpler native galaxy journey

**User outcome:** find something, approach, orbit/read and return without
learning the catalogue architecture.

Work:

1. Translate the reviewed hierarchy into the existing native controls. Keep the
   canvas dominant, focus/width readable, and basic actions easy to find. Remove
   duplicate return controls and routine diagnostic totals from the default view.
2. Make Home, Local Group, named galaxies/regions and closest 1,000 discoverable
   through Places/Find. Retain the curated named list while broader indexing
   is developed; describe the available search scope accurately.
3. Keep the selected record independent of the current sampled scene. Closing
   Information only hides it; reopening does not trigger a new camera flight.
4. Use dependable labels/hover/keyboard preview and an object chooser for
   ambiguous close picks. A grouped overview marker approaches a region rather
   than posing as an individual galaxy.
5. Make camera input interrupt approach/return from the current interpolated
   pose. Preserve Back history, wheel-out return, target and rotation. Provide
   reduced motion and keyboard equivalents in the same slice.
6. Put a short description, source photograph and up to three useful facts first
   in Information. Place full source/processing/measurement detail behind a
   deliberate deeper action. Make selected-detail loading/failure/retry useful.
7. Decide drawer-resize framing once and verify it; panel visibility must not
   add history entries or produce an unexplained view change.

**Implementation entry points:** [controls](../crates/starmaps-app/src/extragalactic_galaxy_controls.rs),
[integrated UI](../crates/starmaps-app/src/extragalactic_unified_ui.rs),
[navigation](../crates/starmaps-app/src/extragalactic_galaxy_navigation.rs),
[view routing](../crates/starmaps-app/src/app_navigation.rs).

**Deliverables:** one reviewable native journey, updated screenshots and a
pointer/keyboard walkthrough. Keep the UI change separable from storage/schema
work so it can be reverted independently.

**Exit:** Home → M31 → orbit → close/reopen Information → Back restores the
saved view; repeat through a second galaxy. No Data panel is needed. Controls
remain legible at 1280×800 and 1440×900 logical sizes with large-text checks.
Verify actual accessibility semantics; toolkit capability is not proof.

## 6. Stage 2 — improve structure visibility, detail and loading

**User outcome:** wide-scale patterns are visible, and zooming into a galaxy
reveals detail smoothly while new data continue to arrive.

Work:

1. Tune Home/Local Group composition and label priority while preserving centres
   and physical sizes. Keep recognition glyphs distinct from measured extents.
2. At wide scales draw bounded location markers/counted aggregates; at tiny
   resolved sizes use simple 3D shapes; prepare coarse/detailed photo-coloured
   models only as their screen size or selection warrants.
3. Give detail selection priority, cancel obsolete requests and use enter/exit
   hysteresis around detail thresholds. Keep shape cache entries reusable
   across camera changes. Preserve original photos as separate observations.
4. Keep spatial queries, image decode, shape preparation, cache retirement and
   new publication work off the UI/render thread. Publish validated immutable
   snapshots; render the last valid scene during refresh.
5. Retain the page LRU, local native-detail cache, reusable shape assets,
   compressed SGA publication path and bounded selected-image loader. Audit
   remaining wide reads/allocations before introducing a new storage system.
6. Make Great Attractor and other named regions easy to frame. Offer an explicit
   depth slice with a clear Off action and stated extent. Zoom changes the
   camera, not an undisclosed population cut or distance-quality policy.
7. Closest 1,000 uses documented distance/eligibility and observer conventions.
   Keep catalogue rows, linked identities, observations and drawing samples
   separate in Data. Ordinary exploration receives a short explanation.

**Deliverables:** actual-data walkthrough through Home, Local Group, closest
1,000, Great Attractor, M31 and an SGA target; timing, memory and cache report.

**Exit:** repeat orbit/zoom across detail thresholds while caches refresh and
new galaxies/shapes arrive. Include the 200,000→200,001 fixture and the actual
full linked index/downloaded models. No blank scene, camera jump, wrong
selection, photo-card rotation regression or global detail preparation. Meet
the per-release performance gates in section 17.

## 7. Stage 3 — contextual understanding and the first discovery

**User outcome:** learn one useful idea through the scene without entering a
course or opening a scientific table.

Work:

1. Rewrite first-level descriptions in plain language. Define galaxy,
   light-year, observed/inferred appearance and coverage only where relevant.
2. Reuse the current Guide as optional contextual material. Avoid a permanently
   open explanatory window, repeated source caveats or an age/profile form.
3. Implement “How far apart are these galaxies?”: notice Milky Way/M31 sizes,
   predict the relative separation, reveal a supported visual guide and explain.
   Keep one short prompt/action per step with skip, exit and Return to my view.
4. Preserve starting scene/settings. Teaching overlays are explicit and
   reversible; subsequent free exploration is not silently discarded.
5. Provide keyboard, static/reduced-motion and readable-text equivalents.
   Record source/review status for every claim and numerical example.

**Deliverables:** one optional 90-second to three-minute discovery, sourced
object summaries and a short observed task review.

**Exit:** a learner can explain one spatial relationship; ordinary exploration
still works independently. No account, AI, export pipeline or general lesson
framework is required. This is a JC-01/AD-02 adaptation, not completion of the
full formal lessons. Milestone A can be evaluated now.

## 8. Stage 4 — optional Data, search and controlled comparison

**User outcome:** understand what each catalogue contributes and why apparently
similar maps differ.

Work:

1. Add one optional Data drawer/workspace. Pin catalogue toggles and relevant
   comparison controls while this task is active; keep full evidence collapsed
   until requested. Closing it leaves the scene state intact.
2. Establish durable `(catalogue, release, exact native ID)` references and a
   versioned association table. Retain every available source locator,
   ambiguous link and sky-only alternative; do not identify a galaxy by a
   generation-local row number or a photograph alone.
3. Add a dedicated, versioned full ID/alias search index, published off-thread.
   The existing requested-row SQLite detail cache remains useful but is not a
   complete search catalogue. Return exact/prefix matches first; keep indexing,
   not-found, ambiguous and no-3D-distance states distinct.
4. Provide **Compare coverage** with one frozen reference position per established
   match, chosen before region selection. Provide **Compare distance estimates**
   separately so catalogue-dependent movement is intentional and explained.
5. Lock camera, viewport, projection, physical scale, marker size, colour and
   brightness across manual step/blink. Provide Pause and a static alternative.
   Do not refit or auto-normalise each source independently.
6. Support those semantics in the query/aggregate derivative, keyed by source,
   matching, reference and quality versions. Reuse workers and caches; no
   full-catalogue scan on every frame/toggle.
7. A deeper inspector compares available measurements, methods, errors, frames,
   source versions and matching evidence. Keep the ordinary summary unchanged.
   Classify nearby observations independently of the galaxy population.

**Deliverables:** Local Group and Great Attractor native comparisons, usable
ID/alias search, source measurement evidence and fixture/count/position reports.

**Exit:** known matched identities retain identical positions in coverage mode;
unmatched and absent are distinct; fixed display settings survive loading,
source changes and drawer visibility. Counts agree with independent fixtures.
Users can explain a difference without mastering every advanced field.

## 9. Stage 5 — selections, saved views and reproducible evidence

**User outcome:** return to an interesting view and reproduce a scientific
investigation using real catalogue records.

Work:

1. Add a lightweight **Save view** affordance recording camera/focus/presentation.
   Keep advanced investigation manifests behind Data; not every bookmark is a
   scientific result.
2. Make scientific selections explicit: sphere, slab or named predicate, quality
   policy, enabled sources, observer and matching/reference version. Distinguish
   physical selection from a screen/frustum selection and the drawing budget.
3. Persist versioned settings and stable native references. Reopen exact pinned
   products or explain which are missing/changed; never silently relink a study.
4. Export selected catalogue rows on a cancellable streaming worker. Start with
   CSV plus a JSON manifest; add Parquet when a concrete use/validation warrants.
   Keep nulls, original measurements and adopted/derived values separate.
5. Count source rows, linked entries, unresolved matches and exclusions with
   clear meanings. Export the query population rather than the 40,000 overview
   glyphs. Respect disk reserves and write complete/final output atomically.
6. Add the longer “Is this structure shared by the catalogues?” exercise using
   those same native controls. Explain coverage and distance differences without
   treating redshift-derived distance as an independent expansion measurement.

**Deliverables:** save/reopen, real selection/export, the G5 evidence exercise
and an independently reconstructed small study.

**Exit:** reopen/export reproduces inputs, selected identities/counts and
settings; cancellation cannot leave a file marked complete; a failed write or
missing drive has a recovery path. Milestone B's workflow is complete once the
applicable release gate passes.

## 10. Stage 6 — native desktop quality, packaging and release

This work starts with Stage 0 and is repeated at Milestones A/B and each later
domain release. It is not a final testing phase postponed until everything else.

Work:

1. Separate development paths from runtime data discovery. Use logical product
   IDs/manifests and recoverable storage locations rather than hard-coded user
   directories. Missing/external storage must not freeze navigation.
2. List runtime helper dependencies. For the native goal, port required small
   services to validated Rust/cached-data adapters incrementally; preserve
   existing working adapters until parity. Package any temporary dependency
   explicitly and describe the remaining boundary honestly.
3. Build a review candidate outside `~/Applications/Starmaps.app`. Version
   app/source, content and scientific derivatives separately. Keep cache schema
   migrations non-destructive; allow old readers/products until safe retirement.
4. Run formatting/lint/tests appropriate to changed modules, portable CI checks,
   actual-data checks, offscreen GPU renders and performance comparisons. Fix
   relevant failures; do not churn unrelated legacy code solely for formatting.
5. When native GUI work is again authorised, test presentation/vsync, DPI,
   small windows, keyboard/VoiceOver, text scaling, reduced motion and actual
   pointer/trackpad tasks. Keep any test window in the background when requested.
6. Exercise offline launch, drive loss/reconnection, corrupt/missing caches,
   failure/retry, interrupted writes, resume and version mismatch. Rebuilding
   a derivative must not require reacquiring the source observations.
7. Prepare release notes, screenshots, known limits, data/licence attribution,
   support diagnostics and rollback instructions. Install/replace only after
   the existing hold is lifted and the release action is authorised.

**Deliverables:** reproducible packaged candidate and a release evidence bundle.

**Exit:** the milestone works outside the development checkout with its declared
data/dependencies; no unexplained performance/scientific/accessibility regression;
failed update can recover the previous app and compatible data references.
Offscreen success alone cannot close native presentation/accessibility gates.

## 11. Stage 7 — unify stars, Earth sky and Solar System exploration

**User outcome:** move between familiar sky, our stellar neighbourhood and
planetary scenes with the same simple navigation and layered explanation.

Work:

- Reuse Views, focus/Back/Home, Find and Information patterns without resetting
  another domain's state. Show the observer, scale and applicable time plainly.
- Separate angular sky observations, usable-distance 3D stars and modelled
  Galactic structure. Offer coverage/quality/epoch detail in optional Data.
  Use the [stellar plan](STARMAP_STELLAR_CATALOGUE_AND_COVERAGE_PLAN.md) against
  actual acquisition manifests; do not download all Gaia products again.
- Retain complementary bright-star/Hipparcos/exoplanet evidence with exact
  identities, photometric meaning and source-specific eligibility. A measured
  catalogue is distinct from an illustrative whole-Milky-Way model.
- Reuse planet/moon/dwarf-planet/spacecraft scenes and cached ephemerides.
  Validate arbitrary-time limits, modelled phases, surfaces and rotation claims
  before implying high-precision support. No ephemeris outside validity silently
  becomes an invented current position.
- Build one Sun–Earth–Moon interaction: seasons or phases. Begin with a short
  visual discovery, then the reviewed JC-02/JC-03 activity. Show educational
  size exaggeration or hypothetical tilt changes explicitly and reversibly.

**Deliverables:** coherent sky → Sun/planet → moon → Back journey; one supported
visual teaching lab; source/coordinate/time regressions.

**Exit:** object/observer/frame/time meanings stay clear across transitions,
existing catalogues remain reachable, and no global time slider conflates
ephemeris time, stellar epoch and cosmological lookback time.

## 12. Stage 8 — native Mars journeys and mission history

**User outcome:** explore a real rover journey, understand the evidence and
enter the native local terrain lab without losing context.

Work:

- Reuse the native local rover/terrain/contact implementation and existing
  recorded routes, sites, panoramas and provenance. The macOS full-journey path
  currently uses WKWebView/Python; port incrementally behind a typed route/
  terrain/photo adapter rather than discard the working experience.
- Start with one recorded journey end to end; establish feature/data parity
  before extending all four routes or retiring the hybrid host. Keep route gaps,
  missing chronology, reconstructed poses and approximate photo matches explicit.
- Preserve original photographic lighting. Separate archived panoramic viewing,
  calculated sky and hypothetical driving. Do not generate unseen driveable
  terrain across an unmeasured gap or turn source photos into fabricated parallax.
- Add a mission registry with clear counted entities: launch attempts,
  spacecraft, arrivals, landings and rovers. Preserve dates/status/unknowns and
  source snapshots. A launch is not automatically a successful arrival.
- Make the ordinary entry visual: choose mission → follow route → inspect site/
  photo → enter measured local lab → return. Data/evidence and sandbox controls
  are optional and have independent state/reset.

**Deliverables:** one native journey parity slice, then remaining supported
routes, a source-linked mission timeline/count query and TY-01/TY-02 pilots.

**Exit:** route/site/sky/frame transforms and displayed counts match pinned
reference data, gaps remain gaps, native local driving still works, and history
returns to the correct journey/site. [Existing Mars evidence](mars_rover_simulation.md)
remains the integration baseline.

## 13. Stage 9 — expand reviewed learning progressively

**User outcome:** choose a short discovery, a classroom activity or a deeper
adult/university investigation without changing to an unrelated application.

Work:

1. Extract the Stage 3 pattern into a small versioned lesson package only after
   more than one activity demonstrates a shared need. Store scene presets,
   prompts, available actions, evidence and review/source versions.
2. Support notice → predict → investigate/measure → explain, with skip, hints,
   reset and return. Keep free exploration available. Use a simple local record
   where useful; accounts and telemetry are not initial requirements.
3. Deliver small reviewed packs in this proposed order, subject to domain readiness:

| Pack | Initial content | Required evidence |
| --- | --- | --- |
| Discovery/adult | Galaxy scale discovery, AD-01 sky, AD-02 cosmic journey | Plain-language review; usable navigation/scale and source status |
| Junior Cycle | JC-01 address, then JC-02 seasons/JC-03 phases | Correct geometry, educator review of outcomes/misconceptions and accessible alternatives |
| Transition Year | TY-01 rover, TY-02 mission history | Native route/site parity and correct historical counts |
| Leaving Certificate | LC-01 Kepler, then LC-04 distance; LC-02/03 later | Validated model/measurement assumptions and cohort-specific curriculum review |
| University | U-01 astrometry, U-02 rover GIS; U-03 dust and U-04 cosmology after supporting products | Source/selection/uncertainty/reproducibility checks appropriate to each lab |

Retain all nineteen [lesson specifications](STARMAP_LESSON_LIBRARY.md). This
order is a delivery proposal, not a deletion of other topics or a claim of
official curriculum coverage. Do not require scientific exports for the short
public activity, or remove quantitative evidence from a university lab.

**Deliverables:** a few complete offline packs with teacher/adult guidance,
source/review dates, accessible equivalents and feedback from intended users.

**Exit:** every released activity teaches a stated concept and works without
AI; evidence distinguishes observations from simulations. Validate curriculum
claims with educators before publishing them. Avoid formal-assessment answer
generation as a product objective.

## 14. Stage 10 — add scientific layers through bounded pilots

**User outcome:** see what is known, inferred and missing beyond the baseline
view, while the default map remains simple and fast.

Run the following as separate, independently reviewed increments. Do not make
a complete multi-survey universe a prerequisite for any earlier milestone.

| Increment | Build | Acceptance and dependency |
| --- | --- | --- |
| Local dust display | One registered, bounded local 3D dust volume with tiled/LOD loading and no-data/uncertainty masks | Verify units, frame, distance range, source licensing and representative values; missing cells are not zero dust |
| Validated extinction | A separate calibrated attenuation calculation and comparison task | Verify extinction convention/wavelength and avoid applying dust twice to already reddened observations; retain a reversible observed baseline |
| Independent galaxy distances | A pinned individual-distance product where needed for the planned lab | Preserve errors/frames and independence; the implemented CF4gp reconstructed velocity field is a different product |
| Common cosmological coordinates | Versioned derived distances/lookback values under explicit cosmology | Distinguish comoving, luminosity and angular-diameter distance; retain native measurements and numeric reference tests |
| Groups/structure evidence | Published memberships/footprints and a defined density estimator where support exists | Selection function, volume/metric, uncertainty and method validation precede physical density/void claims; illustrative region guides remain distinct |
| Further surveys | A small selected-column DESI/Euclid or other product pilot | Verify exact released product, quality/selection, licence, overlap and cost before acquisition; extend only after benefit and performance are demonstrated |

Use the full [dust plan](STARMAP_DUST_INTEGRATION_PLAN.md) and
[cosmological plan](STARMAP_COSMOLOGICAL_MAPPING_PLAN.md) for detailed science.
Simulations and statistically modelled populations remain separate layers with
their own identities. Do not connect real points with invented filaments or
present modelled evolution as recorded history.

**Deliverables:** one validated layer at a time, source/transform receipt,
performance budget and an optional explanatory activity.

**Exit:** overlays align, unknown coverage is recognisable, values agree with
reference data and toggling a layer does not alter the underlying observations
or cause a global startup load. Reassess storage before scaling beyond the pilot.

## 15. Stage 11 — local BCO demonstration, then venue-specific work

**User outcome:** a facilitator can tell a clear astronomical story using the
same native app and reviewed cached content.

Work:

- Begin with a staff-operated flat display, a small approved scene pack and
  a rehearsable cue sequence. Use the existing visual/learning hierarchy.
- If needed, add native private operator and audience outputs with separate
  state. Keep notes/diagnostics off the audience screen. Provide pause, Home,
  an emergency still and deterministic offline fallback.
- Rehearse the proposed twenty-minute journey and one learning activity.
  Measure real screen/back-row legibility, motion, performance and recovery.
- Confirm venue requirements, accessibility, content/asset permissions and
  operational ownership with BCO before installation or public use.

**Deliverables:** local rehearsal pack and a venue review report.

**Exit:** reviewed content works offline; an operator can recover predictably;
science and learner messages remain clear. Public kiosk, unattended operation,
touch and dome are separate decisions in the [BCO plan](STARMAP_BCO_EXHIBITION_PLAN.md).
No venue adoption or hardware access is assumed.

## 16. Stage 12 — optional later capabilities

| Capability | Prerequisite | First evaluation |
| --- | --- | --- |
| Grounded AI assistance | Deterministic scene actions, reviewed content and source lookup | Small optional hint/explanation feature; previews before scene changes; all core tasks still work without it |
| Touch/kiosk | Stable native workflows, target device and accessibility/venue requirements | Native touch interaction and physical reach/idle recovery pilot; no automatic web migration |
| Web delivery | Identified audience/use case, data distribution budget and a stable native/domain boundary | Bounded client/GPU/storage prototype reusing validated contracts; separately assess feasibility and maintenance |
| Dome output | Agreed venue projection/hardware requirements | Specific rendering adapter/rehearsal; a flat-screen preview is not dome certification |
| Research expansion | Validated coordinate/selection/evidence products | One concrete analysis need before adding more tools or another large catalogue |

These are scope options. No framework switch, cloud dependency, device purchase
or deployment is committed by this plan.

## 17. Shared engineering and acceptance requirements

### Data and storage architecture

| Layer | Keep/extend | Rule |
| --- | --- | --- |
| Authoritative publications | Immutable native/typed products, databases and manifests on MoveSpeed | Preserve precision, IDs, units, errors, licences and hashes; migrate held products and avoid re-downloading them |
| Runtime spatial data | Complete derived publications on MoveSpeed; compact roots/hot pages in bounded local runtime storage | Stream required cells; share immutable generations; no full-table UI scan or full raw-store mirror |
| Identity/search | Dedicated full native-ID/alias derivative plus association evidence | Distinct from transient detail cache; lossless IDs; version matching and ambiguity |
| Detail lookup | Existing bounded on-demand SQLite cache and independent I/O lane | Resolve selected rows promptly; a cache miss is not source absence |
| Image/shape detail | Existing registered originals, compressed metadata and reusable shape assets | Selected/visible first; shape keys depend on asset/geometry policy, not every camera pose |
| Scene/learning state | Small versioned user/settings manifests | Persist references/predicates, not copied catalogues or machine-specific paths |
| Export | Streaming selected source rows with manifest | Atomic completion, cancellation, null/units preservation and free-space policy |

Keep the current 32 MiB decoded-page and 4 MiB shape-metadata targets, and the
512 MiB reusable-shape disk target unless measurements justify a reviewed
change. These are individual cache targets, not a total app-memory promise.
Track SQLite/WAL, resident image/GPU resources and in-flight work separately.
Budget the new full search index explicitly rather than hiding it in a cache.

Workers prioritise selected detail, visible detail and narrowly predicted next
views before broad background preparation. Coalesce obsolete requests. Validate
and publish a new generation atomically, retaining live readers and the last
valid scene. Use double-precision scientific values/local origins where needed;
bound any compact render-coordinate error independently.

### Source targeting and retrieval preparation

Use the [prioritised target register](STARMAP_DATA_STORAGE_AND_ACQUISITION_PLAN.md)
for held products, unfinished jobs and genuinely new acquisitions. Initial
new candidates are CF4 individual/group distance evidence, DESI redshifts and
published groups/void-selection products; bounded local dust and Euclid catalogue
pilots follow their domain requirements. Product documentation is not yet a
runnable inventory. Pin exact files, bytes/peak storage, validation, destination
and user benefit before scheduling a new job. Existing complete Gaia/SGA/NED/
HECATE/GLADE and Galactic tracer products are reused.

Each acquisition includes the complete source → external verified native store
→ queryable representation → optimised spatial/search/detail publication → local
working cache → GPU retrieval path. Measure I/O, projection/decode, lookup,
allocation and frame delivery together; file compression alone is not the goal.

### Performance and loading evidence

Targets below apply to matched hardware/resolution/source settings. Establish
and record a baseline for each new rendering domain; do not infer native FPS
from an offscreen test or compare different populations as equivalent work.

| Measure | Working gate |
| --- | --- |
| Local input feedback | Proposed p95 under 100 ms; immediate response/progress for longer work |
| Ordinary cached native launch | Proposed useful Home under 3 seconds; measure startup separately from prepared-map query time |
| Prepared map warm reopen | Preserve approximately one-second useful-map target on this machine; report actual result and cache state |
| Offscreen render/frame work | Target p95 below 16.7 ms; report p50/p95/p99/worst and startup frames; investigate unexplained regressions above 20% on equivalent scenes |
| Native presentation | Aim for smooth 60 Hz interaction at tested resolution with a documented lower-detail fallback; measure presentation/input once native tests resume |
| First selected detail | Report time to preview and full detail separately, including storage/cache conditions; stable coarse representation throughout |
| Memory and disk | Respect explicit resident/in-flight/derived-cache budgets and existing free-space reserves; no silent growth proportional to all downloaded images |
| Refresh | No known 35–75 ms synchronous cache/model preparation pass on the frame path; verify during continuous orbit/zoom and arrivals |

The existing [runtime cache report](runtime_galaxy_caches.md) is baseline evidence,
not fresh certification of each UI change. Distinguish empty app caches, warm
reopen, first index preparation and OS/removable-storage coldness. Record external
load and do not mix a heavily loaded run with an unloaded performance claim.

### Test matrix for each applicable release

| Area | Cases |
| --- | --- |
| Navigation/UI | Home, search, ambiguous pick, interrupted approach, close/reopen drawer, Back through multiple objects, resize and reduced motion |
| Data correctness | Independent coordinate/reference fixtures; source masks/counts; exact IDs; unknown distance/type; conflicting/ambiguous matches; source RGB/registration |
| Scale/detail | Actual M31 and SGA shapes, tiny/simple/detailed transitions, wide structure and explicit slice; no orbitable photo-plane regression |
| Arrivals/refresh | 200,000→200,001 fixture, actual full-index publication/reopen, new shape arrivals, stale result rejection, continuous orbit/zoom |
| Resource/recovery | Cache pressure/eviction, interrupted build/export/copy, disk reserve, missing/corrupt cache, offline storage, disconnect/reconnect, volume identity and version mismatch |
| MoveSpeed/retrieval | New-format sequential/random I/O, cold/warm projected queries and ID/detail lookup, verified cutover parity, concurrent download/conversion/checksum/export load and no internal bulk fallback |
| User access | Pointer/trackpad, keyboard, screen reader semantics, 1280×800/1440×900 logical sizes, Retina/DPI, large text and static alternatives |
| Scientific replay | Same reference positions, selection/count parity, fixed appearance/camera comparison, save/export/reopen and independent reconstruction |
| Domain-specific | Ephemeris validity/frame/epoch, rover route gaps and provenance, dust units/no-data, lesson concept/outcome and presenter privacy/recovery |

Keep unit/portable fixtures independent of full local downloads. Run actual-data
and Metal checks deliberately with pinned inputs. Native GUI tests remain
paused while the installed-app hold is active; record them as pending rather
than mark a release complete from offscreen results.

## 18. Small implementation packages and coordination

Start with these packages; each should have a screenshot or other concrete
result and a focused regression check. Split further if shared-state changes
or review feedback make the package difficult to assess.

| Package | Scope | Required proof |
| --- | --- | --- |
| A | Source/data/location inventory, ignore review, portable recipe and MoveSpeed migration manifest | Reproducible baseline, consistent copy/cutover/retrieval qualification and recoverable local changes |
| B | Preview revisions and UI state contract | Four states plus explicit focus/selection/drawer/return rules |
| C | Quiet native toolbar/Home/Information hierarchy | Before/after review render; basic facts precede advanced evidence |
| D | Selection ownership, picking, interruption and return | Multi-object navigation and close/reopen regression |
| E | Places/closest 1,000 and explicit scope language | Destinations retain policy/state and avoid hidden cuts |
| F | LOD and background-arrival budget audit/fixes | Actual-data continuous zoom/orbit/refresh timing report |
| G | Short size/distance discovery | One optional activity with source and accessible return behaviour |
| H | Durable record/association references and full search derivative | Lossless identity, ambiguity and incremental-index fixtures |
| I | Native fixed-position comparison query and optional Data UI | Great Attractor/Local Group geometry, count and appearance parity |
| J | Deeper measurements and reproducible cohort predicate | Source alternatives, unknowns and independently checked membership |
| K | Save/reopen and streaming export | Small independent reconstruction, cancellation/recovery and schema receipt |
| L | Packaged candidate and milestone evidence | Declared runtime dependencies, performance/accessibility status and rollback |

Packages A/B can proceed together; C/D form the first native integration slice.
E/F follow that shared state; G completes the initial learning slice. H's data
design can proceed alongside the visual work without adding controls to it.
I requires H's reference semantics; J/K require the complete comparison/selection
contracts. L is rehearsed for Milestone A and repeated for B. Later domain work
receives equally small packages when its stage starts.

Assign responsibilities rather than assume staff availability: implementation,
visual/interaction review, scientific validation, content/educator review and
release verification. A small team may share roles. Keep one integration owner
for a shared feature; coordinate source-file and native-app access to avoid
interrupting another task. An issue records its owner, source/data versions,
acceptance evidence, known limits and next dependency.

## 19. Risks and responses

| Risk | Response / decision trigger |
| --- | --- |
| UI becomes a scientific dashboard again | Six primary action groups, one drawer, short facts first; review all four states before each broad control expansion |
| Technically correct scene feels empty, faint or confusing | Review composition/marker readability with actual data and intended users; preserve centres/sizes and expose recognition assistance honestly |
| Stutter returns when data/models change | Frame-path allocation/I/O audit, bounded workers, immutable publication, detail hysteresis and arrival/refresh benchmarks |
| Survey selection is mistaken for physical structure | Explicit active scope/coverage, reference-distance policy and independently validated density/group products |
| Source identities drift between generations | Exact native references, versioned associations and explicit migration/missing-version behaviour |
| Full search/index growth exhausts local storage | Benchmark selected schemas/derivatives, set a separate budget/reserve and publish incrementally; no duplicate string-heavy in-memory catalogues |
| Native migration breaks the working rover | Typed adapter and one-route parity first; preserve the hybrid path until replacement acceptance |
| Lessons are only prose panels | Each released activity uses a scene interaction, prediction/evidence and a demonstrable concept outcome |
| Existing performance/preview evidence is overstated | Label source-tree/offscreen/native/installed status separately and attach fresh evidence for the changed workflow |
| Broader scope delays useful delivery | Milestone A ships the coherent visual/learning slice; optional evidence tools and domain pilots have independent gates |

## 20. Definition of completion and next action

A stage is complete when its user journey works, its applicable numerical,
performance and accessibility checks pass, evidence is saved, and remaining
limits are explicit. Source code alone, an attractive screenshot or a passing
microbenchmark cannot substitute for the whole stage's gate.

For each milestone retain: build/source identity, data manifests, screenshots,
task walkthrough, relevant portable/actual-data/GPU/native reports, resource
measurements, scientific/content review notes, migration/rollback instructions
and a short user-facing change description. No promise of universal FPS,
all-catalogue completeness or curriculum/venue approval follows from a local run.

**Immediate next work:** finish Stage 0's source/storage inventory and preview
decisions; qualify MoveSpeed after formatting and prepare verified migration.
Continue independent UI work while storage readiness/copy is coordinated, then
implement packages C/D as a separate review build. Complete the ordinary
Home → Andromeda → Information → Back journey before expanding the Data UI.
Continue into scale/loading and the short discovery, then the optional evidence
workflow. Keep the installed app untouched until its existing hold is lifted.

Estimate the first implementation packages after baseline and scope review;
re-estimate after the first real native slice. Later stages remain ordered scope
with explicit dependencies, not unsupported calendar commitments.
