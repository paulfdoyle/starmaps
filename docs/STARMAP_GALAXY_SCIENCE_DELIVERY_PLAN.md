# StarMap — Galaxy investigation: detailed scientific capability backlog

**Status:** Proposed scientific requirements, retained in detail on 2026-12-29. G0–G5 are capability identifiers, not the user-facing delivery order.  
**Baseline:** [Current application review](STARMAP_CURRENT_APP_REVIEW.md).  
**Platform:** existing native Rust desktop app, current eframe/egui + wgpu stack.  
**This planning change:** documentation only; no application/data migration, download, installation or GUI control.

**Project-wide staging:** the optional investigation capabilities below map
to Stages 4–5 in the [comprehensive update plan](STARMAP_STAGED_PROJECT_UPDATE_PLAN.md),
with supporting source/identity work earlier and release checks throughout.
They do not precede the visual/short-learning milestone.

## Delivery priority: visual experience, contextual learning, optional science

The [experience delivery plan](STARMAP_EXPERIENCE_DELIVERY_PLAN.md) governs the
next implementation order: E0 visual/journey review → E1 coherent exploration →
E2 readable fast scale changes → E3 optional short discovery → E4 controlled
catalogue investigation → E5 reproducible evidence loop. This corrects the
previous science-first sequence. Preserve the technical requirements below;
implement their UI only at the appropriate information depth.

The first learning experience does not depend on export, a complete identity
index or a research inspector. G5 below is the later, longer evidence exercise.
G0's source/identity work supports development and later reproducibility; it
must not become a new setup screen or block review of the existing visual journey.

## 1. Scientific outcome

Answer a concrete question: **which apparent structures agree across our galaxy
catalogues, and which differences arise from coverage, measurement choices or
unresolved identity matches?**

Complete one coherent investigation loop using the existing app:

**Find → approach → inspect → compare → select → record/export → reopen.**

Keep the quiet exploratory presentation and original photographs. Scientific
tools reveal additional detail when requested; source IDs and implementation
diagnostics need not dominate ordinary exploration. Maintain keyboard/mouse
navigation and the existing Views, Back/Home and source-selection behaviours.

## 2. Scope for this milestone

Included: native controlled comparison, useful cross-source identity search,
multi-source measurement inspection, explicit volume selection, selection/count
semantics, saved investigations, streaming scientific export and a short guided
galaxy evidence exercise built on those same actions.

Deferred: new bulk DESI/Euclid releases; a full cosmological time/evolution
engine; invented cosmic-web meshes; complete physical group/void catalogues;
multi-survey dust; a general classroom/AI platform; public kiosk and presenter
rollout; framework replacement. Existing features continue to work.

## 3. Backlog and dependencies

| ID | Work package | Reuse | Exit condition |
| --- | --- | --- | --- |
| G0 | Reproducible source baseline and investigation identity | Existing Cargo workspace, manifests, tests and cache receipts | A reviewed source-only checkpoint and portable fixture checks identify the implementation; native record references survive a generation refresh or fail explicitly |
| G1 | Native catalogue evidence comparison | Existing dataset masks, real-position LOD, comparison artifacts and GPU renderer | Great Attractor HECATE/NED/GLADE comparison with frozen matching/positions/camera/appearance and exact membership/count tests |
| G2 | Search and multi-source inspector | Curated named search, native readers, SQLite details, selected-image priority | A supplied native ID/alias can reach its object without a full-catalogue UI-thread scan; inspector shows all available matched measurements and matching limits |
| G3 | Region/cohort selection and evidence context | Existing local-volume/slice/closest-1,000 controls and guide | Explicit, countable selection with quality/type/source policy, membership semantics and available coverage information |
| G4 | Save/reopen and scientific export | Existing in-memory bookmarks, native publications and bounded workers | Reproducible investigation manifest and catalogue-row export; reopen restores settings or reports missing versions without silently substituting data |
| G5 | One guided galaxy investigation and release check | Existing Guide and G1–G4 actions | A short evidence-based path produces a real exported result without AI; regression and performance gates pass |

Implement these capabilities in small changes following E0–E5 in the experience
plan. G1/G2 supply optional E4 tools; G3/G4 and the advanced G5 exercise complete
E5. G0 runs alongside early visual work, with durable references established
before persistent studies. G2's index construction can be designed alongside
G1. Do not create seven duplicate string-heavy catalogues or block interaction
on a global rebuild.

### G0 — record references and source checkpoint

Keep `(catalogue, release, exact native ID)` authoritative. Retain source-product
hash and row locator for fetching the pinned measurement. Cross-catalogue
associations need a version, evidence and unresolved/ambiguous states. An
internal generation-local numeric ID is not a durable physical-galaxy identity.
Support changed/split associations without silently relinking saved studies.

The existing leaf membership mask and preferred native locator are not a full
association/evidence table. Retain source locators for matched non-winning and
sky-only measurements too, so the inspector can explain them without inferring
their identities from an image or the currently chosen distance.

Publish a small versioned `InvestigationState` contract containing source
versions, matching and distance policies, focus/native references, camera,
projection, physical width, region/slice selection, display settings and quality
filters. Extend the existing scene/bookmark system rather than moving every
module or forcing all domains through a new architecture immediately.

**Acceptance:** a fixture with conflicting distances, a duplicated alias, an
unknown distance and a changed generation round-trips exact IDs/settings. A
saved reference never resolves to another object because row numbers shifted.
Document development-source fingerprints when a build is not a clean commit.

### G1 — controlled comparisons inside Rust

Provide two explicit modes:

- **Native-distance comparison:** each source retains its own eligible
  measurement solution. Movement is part of the evidence.
- **Coverage comparison:** choose one fixed reference solution per established
  linked identity before the region cut; change catalogue membership only.
  Unmatched entries keep their available estimate and remain labelled unmatched.
  A borrowed reference distance is not an independent measurement by every
  catalogue that contains the identity.

Use the existing offscreen Great Attractor comparison as a golden reference,
not the HTML viewer as production code. The native MW/Andromeda comparison
remains a separate physical-scale exploration feature.

Lock camera, target, projection, viewport dimensions, physical scale, marker
size, colour and count-to-brightness transfer across compared sources. Offer
manual step and a pausable blink, with a static alternative. Never fit each
catalogue independently or auto-normalise brightness during a controlled blink.
Camera/zoom actions affect all compared views together.

The query/index layer must also understand the mode. Current activation-mask
counts select the preferred distance for enabled sources; they are not frozen
reference membership counts. Add a versioned aggregate/page derivative or
equivalent bounded query support keyed by reference policy. Do not implement
the button by scanning all 24 million records on each frame or source toggle.
Use the existing async publication, LRU and generation-retention patterns.

**Acceptance:** common IDs have identical positions in coverage mode; region
membership is evaluated after reference selection; source counts match an
independent fixture/reference; unmatched remains distinct from absent. The
same camera/scale/brightness settings survive step/blink and loading transitions.
Changing only source visibility does not prepare every downloaded shape.

### G2 — find an object and understand its measurements

Keep the familiar named list. Add indexed native IDs and aliases across the
enabled publications, built on a bounded worker and published incrementally.
Show indexing/coverage state: the present SQLite cache contains requested rows
only and cannot serve as a complete catalogue search index. An indexing miss,
an ambiguous match, no 3D distance and no object in a source are distinct results.

The inspector should show, per matched source: original ID/name/classification,
RA/Dec and frame, distance method/value/error or available interval, redshift
and frame where supplied, quality flags, source version and association evidence.
Explain the currently adopted/reference solution. Preserve unknowns and
photometric versus spectroscopic/independent distinctions. Selection must work
even when the object was not retained in the overview drawing sample.

Photographs are observations linked to records, not additional galaxies. Keep
SGA angular/image measurements separate from adopted radial distances. Where
nearby observations or non-galaxy objects are offered, show their supplied types
and independent counts; do not classify every M31 blur as a satellite galaxy.

**Acceptance:** exact ID/alias, duplicate-name and sky-only fixtures behave
correctly; a fresh index cannot falsely report complete search; repeated detail
reads use the local cache; stale generations cannot overwrite the selection.

### G3 — define the sample before interpreting structure

Reuse Local Group, Great Attractor, nearest-1,000 and view/depth controls, but
distinguish navigation scope, selected cohort and visible sampled glyphs.
Label a screen/frustum selection versus a physical sphere/slab explicitly.
The nearest-1,000 eligibility and observer convention must be captured.

Show native source rows, linked identity count, unmatched/ambiguous counts,
distance/quality exclusions and drawing samples as different quantities.
Default population selections exclude non-galaxies; optional source-typed
observations remain a separate layer. Regions/bubbles continue to be navigation
guides unless a versioned published membership product is actually ingested.

Surface available survey footprints and quality information. When no usable
selection function/footprint product is loaded, say so and avoid labelling the
display a completeness-corrected density map or a certified void catalogue.
An initial footprint display can be qualitative evidence, not an invented
probability of detection.

**Acceptance:** fixed region and quality selections reproduce counts across
refreshes; camera-only changes leave a physical volume selection unchanged;
physical membership and illustrative boundaries are never conflated. No new
density/filament/void measurement ships without a separate validated estimator.

### G4 — make the result reproducible

Save a small investigation manifest locally and reopen it in the Rust app.
Record source and matching versions, distance/reference policy, selected native
identities/cohort predicate, units/frames, camera, scale, filter state and display
transfer. Use logical product identities and checksums rather than requiring
another user to have the same `/Users/...` or external-drive mount path.

Export actual selected catalogue records on a cancellable, streaming worker,
with a CSV first and an accompanying JSON manifest; evaluate Parquet as the
second supported tabular format. Keep null/unknown values, exact identifiers,
source measurements and selected derived/reference values separate. A
40,000-glyph weighted overview is not the export population. Protect free-space
reserves and report export progress without loading the complete cohort into RAM.

**Acceptance:** a small exported fixture reconstructs the same cohort and
settings independently; cancelled/failed exports cannot appear complete;
missing pinned data prompts recovery/version choice rather than silent replay
against newer measurements. Save/reopen works without an AI or web service.

### G5 — longer native evidence exercise after the short discovery

Build **“Is this structure shared by the catalogues?”** using Great Attractor
and a smaller Local Group example: predict → compare → inspect disagreements →
select a sample → export evidence → explain limitations. Reuse the Guide and
the same native actions as free exploration. This supports AD-02 and preparation
for U-04; it does not mark the entire university expansion lesson complete or
claim teacher/curriculum approval.

Do not add a Hubble-constant fit using redshift-derived distances as independent
evidence. That extension first needs a versioned independent-distance sample
(potentially the CF4 individual-distance catalogue), compatible velocity frames,
uncertainties and an explicit treatment of correlated/systematic errors. The
existing CF4gp field and its scalar model dispersion are not that sample.

**Acceptance:** one saved study, one real export and one understandable
explanation of matching/selection/measurement limitations; keyboard operation
and a reduced-motion/static comparison work. No new lesson framework or tutor
is necessary to demonstrate the first complete loop.

## 4. Performance and regression gates

- Continue drawing the last valid scene during queries, indexing, arrivals,
  shape preparation and exports. Keep metadata, image and spatial work bounded.
- Retain current image/resident budgets and exact native RGB/registration. Large
  objects get existing detail; tiny objects do not trigger global model builds.
- Compare against recorded hardware/resolution/view settings. Target p95
  offscreen frame work below 16.7 ms on this machine; record p99/worst frame,
  first useful view and first selected detail. Reject unexplained regression
  above 20% on equivalent scenes; investigate timing noise rather than promise
  one universal FPS number. Retain the existing startup-frame regression guard.
- Separate empty application caches, warm caches, cold filesystem/removable
  storage and first index preparation. A useful warm prepared-index view within
  one second is a target, not a guarantee for every storage condition.
- Exercise the 200,000-object arrival fixture, actual full-index navigation,
  source toggles, M31/SGA detail, cache pressure, missing/corrupt storage,
  selection restoration and export while orbiting/zooming.
- Run native presentation/DPI/accessibility checks later only when app/GUI work
  is authorised; offscreen success is not a native-window FPS certification.

## 5. Later sequence and decision log

After the galaxy workflow: choose one reviewed learning module using these
commands; plan native full-Mars-journey parity by adapting existing route/terrain
assets to the native renderer; then evaluate a bounded dust pilot and selected
new scientific products. Keep optional BCO staff demonstration after native
workflow/content readiness, and defer public touch, web migration and AI.

**Decided:** galaxy science/exploration next; existing Rust app; preserve rover,
Python preparation/reference utilities and original data; no competing frontend.

**Proposed, to refine through implementation:** visual layouts and task flow,
indexed-search publication strategy, exact selection/export schema and comparison
aggregate format. Start with E0/E1 in the experience plan and keep this backlog
as the scientific acceptance contract. The short optional size/distance discovery
ships before the longer G5 exercise. No delivery dates, staffing or external
deployment commitments are assumed.
