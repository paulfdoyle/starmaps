# StarMap — Visual exploration, learning and scientific depth

**Status:** Detailed proposed delivery plan, revised with the owner's UI feedback on 2026-12-29. No UI changes are claimed implemented by this document.  
**Platform:** the existing native Rust desktop application, eframe/egui + wgpu.  
**Next domain:** complete galaxy exploration and its optional learning/science workflow.  
**Related:** [UX specification](STARMAP_UX_UI_DESIGN_SPECIFICATION.md), [current application review](STARMAP_CURRENT_APP_REVIEW.md), [scientific capability backlog](STARMAP_GALAXY_SCIENCE_DELIVERY_PLAN.md), [lesson library](STARMAP_LESSON_LIBRARY.md).

**E0 review artifacts:** [Home, Andromeda, Great Attractor and optional Data previews](STARMAP_EXPERIENCE_PREVIEW_REVIEW.md)
are now rendered using the native Rust/Metal pipelines at 1600×1000. These are
review-only layouts; the proposed UI is not installed or integrated into the
production flow. Owner review and the remaining layout/interaction gates are pending.

**Project-wide sequence:** this galaxy experience is Stages 0–5 of the
[comprehensive staged update plan](STARMAP_STAGED_PROJECT_UPDATE_PLAN.md), with
Stage 6 quality gates applied throughout. That plan also sequences stars,
Solar System, native Mars journeys, reviewed learning, dust/cosmology and BCO.
The E0–E5 requirements below remain the detailed galaxy experience contract.

## 1. Product decision

StarMap should first make someone want to explore, then help them understand
what they see, then let them investigate the evidence in depth. Visualisation,
education and scientific investigation are all core goals. Their interface
depth is progressive; users should not need to understand a catalogue before
enjoying its contribution to the map.

The next milestone remains galaxies. Its first deliverable is an inviting,
legible journey through the existing map, with convincing size and distance,
beautiful supported representations and dependable navigation. It is not a
research dashboard followed by an educational explanation at the end.

Use the same scene, object identities and validated data at every depth:

| Depth | User's question | What appears | Entry and exit |
| --- | --- | --- | --- |
| Explore — default | What am I looking at, and where can I go? | Astronomy canvas, useful names, focus, scale and a few navigation actions | Opens directly; no audience/mode questionnaire |
| Understand — optional | What is this? Why does it look like that? | A short object story, real photograph, a few facts, optional visual guide or short discovery | Information or a contextual learning link; close returns to the same scene |
| Investigate — optional | What measurements support this, and how do sources differ? | Dataset controls, comparison, measurement alternatives, quality, selection and export | Explicit Data action in Layers or Information; close leaves navigation intact |

These are information depths, not three replacement renderers or compulsory
steps. A scientist may open Data immediately. A learner may freely orbit during
an explanation. Returning to a shallower depth hides tools; it does not silently
restore different measurements or discard deliberate settings.

## 2. Concrete default-interface contract

Use this as the next design-review checklist, before adding controls:

- Keep the canvas dominant. Proposed layout targets: at least 75% of the content
  area with drawers closed and 60% with the ordinary Information drawer open
  at 1280×800 logical pixels. Verify smaller windows and large text separately.
- Work within six primary galaxy action groups: **Back, Home, Find, Places,
  Layers, Information**. Reuse the app's Views control; do not duplicate it with
  another permanent navigation rail. Information appears when relevant. Treat
  this as a review budget, not a reason to bury essential actions in submenus.
- Show a compact **Orbiting: [name]** and **View width: [value and unit]**.
  Explain units on request. The width is across the focus plane in perspective;
  the focus name is not a claim that the entire view is inside that region.
- The initial view uses the existing Milky Way/Clouds composition, with a clear
  route to Andromeda and Local Group. No automatic tour, open scientific panel,
  dense reference grid, bubble collection or wall of explanation at launch.
- Places keeps Local Group, closest 1,000 galaxies and named regions easy to
  find. Group secondary destinations under plain names; do not spread catalogue
  acronyms across the primary toolbar.
- Use one contextual drawer at a time for Information, a learning step or Data.
  A task may explicitly expand into a comparison workspace. Avoid stacking
  independent floating explanation, facts and diagnostics windows over galaxies.
- Keep ordinary labels plain: “How far away?”, “Compare catalogues”, “Sources”.
  Place native IDs, coordinate frames, release strings and equations in Data.
- Retain one concise scene status for an important visual assumption, such as
  “Estimated 3D appearance”. Keep required source credits and offer full details
  in one action. Follow each asset's attribution terms; do not hide mandatory
  credits. Never make scientific honesty depend on hovering an unlabeled icon.
- Show deliberate non-default data/quality/slice settings in a compact active
  state with a clear route to review/reset them. No permanent cache totals,
  worker counters or multiple readiness messages in the ordinary scene.

The Guide is useful existing content, but its persistent open window should
not be the price of exploring. Offer it through Information and short discovery
links. A single optional hint may explain the next action and be dismissible.

## 3. Five journeys to design and verify

### A. See our galactic neighbourhood

Open Home → orbit the Milky Way and Clouds → choose Local Group in Places →
notice Andromeda and the intervening space → approach Andromeda → orbit → Back.

Keep the focus named throughout, preserve centres and physical size relations,
and refine detail around the same identity. A readable recognition marker can
help locate a tiny galaxy, but is not its physical extent. Back restores the
saved focus, rotation, scale and settings; wheel-out offers the same return.
Closing Information only closes Information. Camera input interrupts a flight
from its current pose. Reduced motion offers an immediate, oriented transition.

**Pass:** a new user can identify the focus, approach M31 and return without
opening Data or needing Escape. They can distinguish a galaxy from a star-like
location marker. A quiet toolbar alone does not pass if relative size/distance
and the astronomy are still unconvincing.

### B. Find something interesting

Find “Andromeda”, “M31” or an available exact identifier → see a short result
with a plain name, type and available distance → approach → read a concise card.

The ordinary card has the name, one short explanation, source photo when
available and up to three useful facts: type, distance and size. Unknown fields
stay unknown. “Learn about this” and “Data and sources” reveal deeper content;
do not place the full measurement table or long image-processing notes first.
Keep the familiar named list while broader indexed search is implemented.
Search must state its scope; unavailable indexing is not “no such object”.

Around M31, photographs, observations and source-classified objects are not
automatically additional galaxies. Offer nearby observations separately, using
their supplied types or “type unknown”; preserve sky-only objects in an angular
context instead of inventing their distance. Do not promise forty satellites
or identify faint blurs without supporting records.

**Pass:** the user can answer what the object is, approximately how far away
it is and what to do next, before encountering a catalogue acronym.

### C. Discover structure at larger scales

Places → Great Attractor → orbit → optionally show a depth slice → move the
slice → compare with Local Group or closest 1,000 → return to the saved view.

At wide scales, show real positions with readable compact markers or counted
aggregates; at close scales, progressively resolve individual shapes. A plain
explanation introduces foreground/background overlap before exposing slice
parameters. An optional slice has a visible extent/thickness and a clear Off
action. Do not activate hidden population cuts when zooming or choosing a place.

Closest 1,000 means the nearest eligible linked entries with usable distances
under the recorded policy, not the closest 1,000 objects in the universe.
Give a short plain explanation with exact policy in Data. Named regions are
navigation destinations until sourced membership data establish otherwise.
Show observed concentrations and coverage limits without drawing invented
filaments, forced group boundaries or completeness-corrected density.

**Pass:** structure remains visible at ordinary brightness; the user can explain
why an apparent gap may be unobserved, rather than conclude it is certainly empty.

### D. Learn one idea without entering a course

Information → “How far apart are these galaxies?” → a three-step discovery:
notice the Milky Way/M31 sizes; predict whether their separation is a few or
many galaxy widths; reveal a supported size/distance guide and explain the result.

Keep each step to a short prompt and one clear action. Do not require a login,
assessment, export, curriculum choice or AI. Optional definitions explain
light-year, galaxy and estimate. Preserve the starting pose/settings and offer
Return to my view. Any teaching preset that changes overlays is explicit and
temporary. Do not erase the user's subsequent free exploration without warning.

This is a small discovery adapted from JC-01/AD-02, not completion of those
lessons. A second discovery, “Do all catalogues show the same structure?”, can
follow once controlled comparison is ready. Formal teacher-led and university
activities retain their full requirements in the lesson library.

**Pass:** someone can explain one spatial relationship after a 90-second to
three-minute optional activity; the scene does the teaching, not paragraphs of
text. Validate wording and concepts with intended users before claiming success.

### E. Compare the evidence when requested

Layers → Data → Compare catalogues → Great Attractor → step or blink HECATE,
NED-LVS and GLADE+ → select a disagreement → inspect its measurements → save.

While this task is active, pin the catalogue toggles, current catalogue name,
fixed-comparison status and pause/step controls in view. The toggles are visible
throughout the comparison; they need not occupy every default exploration scene.
Keep the canvas rectangle, camera, projection, zoom, marker colour and brightness
scale fixed as sources change. A brighter display setting applies equally to
all views and stays fixed; it must not recolour original source photographs.

Offer “Compare coverage” with a fixed adopted position for established matches,
and “Compare distance estimates” as a separate explicit choice. Explain those
choices in one sentence before showing detailed reference policies. Do not
silently convert ordinary dataset toggles into a controlled coverage experiment.
Use manual stepping and a paused/static alternative to blinking. Explain missing
coverage and unresolved matches without implying a catalogue absence proves
the physical galaxy is absent.

**Pass:** an ordinary user can see agreement/difference without adjusting three
different brightness controls; an investigator can reach the source evidence.
Exact matching, counts and reproducibility follow the scientific backlog.

## 4. Representation and loading at each scale

| On-screen scale | Draw | Prepare/load | User feedback |
| --- | --- | --- | --- |
| Unresolved wide distribution | Bounded centre glyphs/counted aggregates from the spatial index | Required pages and compact metadata only | Stable scene; concise coverage/active-selection context |
| Tiny distinguishable galaxy | Very simple 3D glyph with supported size/orientation or explicitly estimated shape | Lightweight shared geometry; no full photograph decode | Selected/hover name; distinguish marker from measured extent |
| Approaching a resolved object | Existing coarse 3D model/preview, progressively refined | Visible and selected detail first, bounded neighbouring prefetch | Identity stays visible; selected-detail loading state only if needed |
| Close inspection | Supported detailed 3D light/shape and separate original photo | Reusable shape asset and selected original image | Concise estimate/source status; full explanation in Information/Data |

All 3D galaxy paths, including SGA, use a shape at the appropriate detail rather
than an orbitable photographic card. The source photograph remains a separate
observation. A generic estimated shape never claims measured internal structure;
unsupported size/depth/orientation stays explicitly unknown or illustrative.
Keep unknown-distance observations out of the physical 3D population.

Use the existing page cache, local detail index, reusable shape cache and
background publication. Do not decode every downloaded image or build every
detailed model on startup, source toggles or cache refresh. Prioritise selection,
cancel stale requests, limit prefetch, and use detail-transition hysteresis.
New data refine the same scene without camera jumps, blank frames or a global
rebuild on the render thread. Cache keys include source/shape policy versions.

## 5. Delivery sequence and reviewable outputs

The E stages below govern implementation order. G identifiers in the
[scientific backlog](STARMAP_GALAXY_SCIENCE_DELIVERY_PLAN.md) identify technical
capabilities, not a requirement to build a scientific dashboard first.

| Stage | Concrete work | Reviewable output and exit gate | Dependencies |
| --- | --- | --- | --- |
| E0 — agree the experience | Audit current defaults against this contract; design Home, M31 close-up, Great Attractor and optional Data states; define selection/drawer/return ownership | Four annotated layouts/storyboards and one journey script; assess scene appeal, legibility and control budget before broad UI changes | Current Rust UI and actual-data scene references; no new renderer or catalogue |
| E1 — coherent exploration | Quiet defaults; plain navigation; stable selected identity; dependable picking; basic facts first; close/reopen drawer; interrupted approach and exact return | Journey A/B walkthrough and before/after native previews when app work resumes; no Data needed to navigate | Existing history/search/inspector; source/fixture checkpoint in parallel |
| E2 — readable, fast scale changes | Tune wide markers, simple 3D LOD and close detail; make Places/closest 1,000 useful; explain optional slice and missing coverage; bound work on arrivals | Home→Local Group→Great Attractor→M31/SGA walkthrough on real data; timing and scene-stability report | E1; existing caches/workers; validate any new aggregate/coordinate policy independently |
| E3 — contextual learning | Short object stories and the three-step size/distance discovery; keyboard/static alternative; local return state | One optional discovery with plain-language/content review and observed task walkthrough | E1/E2; current Guide and existing supported measurements; no export/lesson platform prerequisite |
| E4 — optional catalogue investigation | Fixed coverage/native-distance comparison; pinned toggles and shared appearance; indexed IDs/aliases and deeper source evidence | Journey E; controlled Great Attractor and Local Group comparisons; source/count/position fixtures | G0 references and G1 comparison; G2 index/measurement work; preserve E1 default |
| E5 — complete the evidence loop | Explicit cohorts, save/reopen, streaming export and the longer catalogue-structure exercise | Independent replay/export checks, full task walkthrough, performance/accessibility report | G3/G4 and advanced G5; E4; classroom releases need educator review |

Do not defer coordinate correctness, source honesty, accessible inputs or
performance until E5. They are gates on each slice. Conversely, an export
schema or complete multi-million-name index is not a prerequisite for reviewing
E0 or improving the existing named-object journey in E1.

Technical work alongside E0/E1: prepare a source-only checkpoint/portable
fixtures; retain native record locators; define minimal durable scene references
where persistence needs them. Extend modules incrementally. Do not reorganise
the workspace or build a general command/lesson framework before this journey.

## 6. Acceptance, performance and evidence

**Visual/usability gates:** inspect the four E0 states at 1440×900 and 1280×800,
large text and reduced motion. Check names/labels against the scene, readable
markers, drawer overlap, physical size cues and a clear next action. Run Find →
approach → read → orbit → Back with keyboard and pointer; verify screen-reader
semantics rather than assume toolkit support. Observe whether a new user can
name their focus and recover Home without coaching. Record confusion and revise;
screenshots and frame counts alone do not establish usability.

**Performance gates:** retain the current bounded memory/cache policies. Record
time to useful map, selected preview and detailed shape; p50/p95/p99/worst frame;
RAM/VRAM; and cancellation/refresh behaviour on agreed hardware/resolution.
For equivalent offscreen scenes, retain the working p95 frame-work target below
16.7 ms and investigate regressions above 20%; these are engineering targets,
not an already measured native-window FPS guarantee. Keep the startup-frame guard.

Exercise empty app caches, warm reopen, first indexing, new arrivals, background
refresh, source changes and the 200,000-object case; also use the actual full
linked index and downloaded M31/SGA shapes. Continuously orbit and zoom through
detail thresholds, including while records and shapes arrive. Retain the last
valid scene; stale workers cannot overwrite a newer selection. Test missing
storage and reconnection. Separate OS/storage coldness from an empty app cache.

Earlier [cache test results](runtime_galaxy_caches.md) are baseline evidence,
not certification of the proposed UI. Native window/DPI/presentation/accessibility
checks remain pending and must wait while native app control is paused.

**Science gates:** stable coordinates across display LOD; unknowns stay unknown;
observations/models and catalogue rows/linked entries/draw samples remain distinct;
counts and matching use pinned manifests. Do not promise a complete census,
validated physical groups or a common cosmological metric before implementing
and testing those products. Scientific evidence is always reachable, without
making every uncertainty table a permanent overlay.

## 7. Fit with the wider programme and newly synced documents

The newly synced [stellar catalogue and coverage plan](STARMAP_STELLAR_CATALOGUE_AND_COVERAGE_PLAN.md)
adds detailed astrometry, incomplete coverage, identity and streaming requirements.
Use those in the data layer and optional stellar evidence tools. They do not
require a Gaia product/quality chooser on the initial galaxy screen or a fresh
bulk acquisition. Validate exact products against local manifests before use.

The [preservation index](archive/STARMAP_PRESERVATION_INDEX.md),
[source register](archive/STARMAP_SOURCE_REGISTER.md) and
[conversation record](archive/2026-12-29/STARMAP_CONVERSATION_RECORD.md) preserve
the wider visualisation/education/science intent and original material. Preserve
them as archival evidence. The HTML/artwork is a visual reference, not a runtime
frontend or a substitute for observed structure. This plan refines delivery
without deleting the detailed domain plans, lesson specifications or sources.

After E1–E3, review the experience before extending the next domain: native full
Mars journeys using the existing driver/route assets; Sun–Earth–Moon learning;
or a bounded dust pilot. The same Explore → Understand → Investigate hierarchy
applies across domains. E4/E5 complete the current galaxy evidence workflow;
new survey acquisition, general tutor/authoring tools, BCO rollout, touch and
web remain separately scoped later work. No dates or staffing are assumed.

**Immediate next build slice:** E0's four states, then E1's single coherent
galaxy journey. This documentation task does not install, launch, replace or
control Starmaps. Keep the installed app untouched while the other task finishes.
