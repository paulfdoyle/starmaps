# Galaxy interaction UX review — 28 December 2026

## Verdict

No: the present galaxy experience is not the best we can do, and I would not call it a finished exploration interface. The image/data work and return-history mechanism are useful foundations. The default scene, navigation language and inspector still make the user work too hard to understand what they are looking at and what a click will do.

Recent rotation and rendering regression checks establish specific technical behaviour. They do not establish that the map is understandable, that picking feels dependable, or that the experience is enjoyable. Adding more catalogue entries or larger portraits will not resolve those problems.

This is a review and implementation specification, not an implemented redesign. No application source or installed app was changed for this review.

## Confirmed design intent

The user's clarification governs the redesign: the experience must convey **galaxy-scale size and distance**, offer **beautiful renderings**, and remain **simple to explore**, with information added through optional layers. These are joint acceptance requirements. A quieter interface only succeeds if it makes the space more compelling and understandable.

- **Scale and distance are part of the experience.** Preserve adopted galaxy centres and physical size relationships; leave the space between galaxies visible. Use perspective, readable scale changes and an unhurried approach/return to connect a galaxy to its surroundings. Keep a compact live scale reference and a named orbit focus. Optional distance guides should distinguish distance from the observer, separation between galaxy centres and apparent size on screen.
- **Galaxies should be beautiful at every useful distance.** Use restrained, recognisable overview representations that gain point detail, colour structure and supported depth as the user approaches. Match the available source imagery; avoid oversized portraits, arbitrary glow or sudden changes that imply physical growth. Recognition assistance is a presentation aid, not a change to the galaxy's world size. Keep real source photographs in the information panel.
- **The default interaction is simple.** Find, approach, orbit and return through the same continuous space. Keep the primary controls few and predictable. Use light contextual feedback rather than a permanent wall of scientific text, badges or controls.
- **Information is layered on demand.** Names, distance guides, size comparisons, reference grids, morphology, groups, survey structure, measurements and provenance can be added when wanted. State active filters clearly. Essential selection/loading feedback remains visible, while detailed model limitations and evidence belong in the information/layers interface.

This clarification refines the earlier recommendations below: representation information must be easy to reach, but need not be a persistent badge on every galaxy; Explore/Structure is a possible presentation arrangement, not a requirement for separate navigation experiences. The layout concept is provisional and must be revised against this intent before implementation.

The key visual test is whether the Milky Way, Andromeda and the Magellanic Clouds communicate their relative sizes and separations in a compelling scene, then remain connected in the user's mind during approach and return. A clean toolbar alone does not satisfy this brief.

## Scope and evidence

Reviewed the running native `~/Applications/Starmaps.app` and the current integrated galaxy source. Walked through Home/neighbourhood, Places, named search, an approach to Andromeda, the photograph inspector, expanded catalogue details, closing information and Back to the previous overview. Also inspected navigation, picking, loading and control code. The running app and shared sources can differ; source findings are identified below.

Evidence notation: **Observed** means visible in the running app; **Source** means supported by code inspection; **Judgment** is a design assessment or proposal, not a measured defect rate.

Limitations: this was one expert walkthrough, not a study with representative users. VoiceOver, a small window, offline recovery, every catalogue/source combination and prolonged mouse/trackpad driving were not tested. The native automation drag/search typing sequence was inconclusive; this review does not report those interactions as proven broken. Cmd+F produced no visible search in the test. The accessibility snapshot exposed the native window controls but none of the drawn galaxy controls; VoiceOver needs a separate real test.

## Findings, in priority order

| Priority | Finding and evidence | Consequence | Required change |
| --- | --- | --- | --- |
| High | **The visual hierarchy does not explain the neighbourhood.** Observed: 40,000 catalogue samples appeared as bright star-like points behind Home and the M31 close-up. Grid lines, labels and multiple enlarged portraits competed with the target. | The galaxy view resembles a star field, while distant objects projected nearby look like neighbours. The Milky Way and Clouds lose prominence. | Make Explore quiet by default. Keep the chosen galaxy and useful nearby context prominent; fade unrelated background presentation without silently removing records from the scientific selection. Put dense structure presentation in an explicit Structure mode. |
| High | **Recognition size is too easy to confuse with physical size.** Observed: the caption permits up to ×8 image enlargement. Source: a smooth recognition boost is applied; centre coordinates remain native. | Correct centres alone do not make a crowded composition communicate true scale. Large portraits can imply close encounters or a galaxy physically overlapping another. | Distinguish compact identification glyphs from physical extents. Offer an obvious Physical sizes control, show a selected object's physical footprint, and fade recognition assistance as it becomes resolved. Never move centres to create separation. |
| High | **Rotation can expose an unclear representation.** Source: projected photo surfaces and photo-coloured light samples have different available depth constraints; many objects have unresolved internal depth. | A familiar galaxy becoming a thin streak can look like disappearance or faulty geometry, even when some pixels remain. A volumetric appearance can conversely overstate what was measured. | Persistent per-object representation badges: measured centre, source photograph, photo-coloured estimate, or supported structural model. Use honest light-volume estimates only where appropriate. Preserve an identifiable marker through edge-on views and all LOD changes. Keep the source photo available separately. |
| High | **Target identification and selection need stronger feedback.** Source: named picks use centre-radius tests, not the full displayed text bounds; canvas clicks can focus a photo, named object or nearby record. No galaxy hover-preview path was found in the integrated canvas code. | A small galaxy is hard to distinguish from its neighbours before committing to a flight. Visible label text is not a dependable target in its entirety. | Hover outlines the exact candidate and shows its name, distance and representation. Labels share the same target. If several footprints overlap, show a short object chooser. Preserve single-click approach as requested. |
| High | **Navigation has too many similar exit controls.** Observed: toolbar Back/Home, panel Back to previous view/Milky Way Home/Close information and an on-canvas Milky Way Home cue coexist. Source: closing information clears selection/detail but retains the camera focus/history. | Closing a panel, leaving a galaxy and resetting the map are insufficiently distinct. There is no obvious way to reopen information for the retained focus. | One primary Back action labelled with its destination; one Home action labelled Milky Way. Panel close only changes visibility. Add a persistent clickable orbit-focus chip and Information toggle. Keep wheel-out returning through saved views. |
| High | **Basic galaxy information is missing from the primary inspector.** Observed: the name, photograph and long credits precede basic facts. Expanding M31's Catalogue details showed “Native measurements load on demand” without an action or clear pending/error state. Source: detail requests look up the selected record in current scene items. | Users cannot reliably answer “how far away is it?” or “what kind of galaxy is it?” at the moment of inspection. Named/resolved objects may not expose details through the same path as sampled items. | Always render available basic facts from the selected identity; retain its record independently of transient scene sampling. Show explicit loading/unavailable/retry states for extra measurements. Header: common name, aliases, morphology, observer distance, physical diameter when available and provenance/estimate badge. Do not invent missing fields. |
| Medium | **Search is buried.** Observed/source: Places → Search all named galaxies → field/list, with plain name buttons and up to 60 results. | Discovery depends on knowing menu structure. There is no useful comparison of results, visible result count or explicit empty state. | Persistent search; Cmd/Ctrl+F and `/`; arrow/Return/Escape support; name/alias/catalogue-ID lookup. Rows show name, distance, type if known, and image/model availability. Distinguish not found from found without an admitted 3D distance. |
| Medium | **Motion is too abrupt and interruption is inconsistent.** Source: the integrated transition duration is fixed at 0.9 seconds. Wheel zoom returns immediately while a flight is active; a drag cancels the flight. Focus may also change orientation toward the photograph. | The approach can finish before the user understands the journey, and wheel input feels unresponsive during it. A simultaneous turn obscures direction of travel. | Use distance-aware approach/return timing and a visible motion setting. Start with a reviewable slower range around 2–4 seconds, then test it; this is a proposal, not a measured optimum. Any intentional camera input should interrupt from the current interpolated pose. Provide reduced motion. Make photograph alignment explicit, or make the orientation change legible. |
| Medium | **Context labels can become stale.** Observed: “Milky Way neighbourhood” remained at 13.9 Mpc across after manual navigation. Source: focus labels name landmarks/selections, rather than describing current camera framing. | A bookmark title reads like the current region. The user must infer the orbit pivot and scale from small bottom text. | Separate “Orbiting: Milky Way” from a live width-at-focus readout and scale landmarks. Keep a small orientation compass and Milky Way direction cue. |
| Medium | **Inspector opening/closing changes framing without explaining it.** Observed: closing the M31 panel recentered the galaxy in the expanded viewport; the reported across-view width changed from 172.6 to 226.0 kpc. | This is explainable viewport geometry, but feels like another navigation action. | Anchor the selected object during drawer animation; deliberately choose whether framing or physical pixel scale is preserved. Show consistent width-at-focus semantics. Panel visibility must not create camera-history entries. |
| Medium | **Ordinary exploration and analysis controls are mixed.** Source: Data/Display combine catalogues, original viewers, image size, internal tracers, grid, slice filters, density and diagnostics. Landmarks can change camera and presentation/filter settings together. | Users must understand implementation/source names to predict appearance. A place or scale change can also alter analytical context. | Task-level Explore/Structure presentation; a compact Layers drawer; Advanced data/provenance separately. Keep the active source/filter state visible. Disclose any preset that changes data admission; preserve user settings during ordinary zoom. |
| Medium | **Ready is too broad.** Observed/source: the bottom status says Ready for the spatial scene while photographic/background refinement can continue. | Late images look like unstable content or disappearing objects rather than a known loading phase. | Separate map readiness from selected-photo/background-image states. Keep identity and position stable; refine point → preview → detailed light model with a fade. Use explicit offline, unavailable and retry states. Do not invent totals or completion percentages. |
| Medium | **Accessibility and keyboard exploration are incomplete.** Observed: only native window controls were in the accessibility tree. Source: eframe default features are disabled and AccessKit is not explicitly enabled; integrated shortcuts found were Home and Backspace. | Search, picking and reading information may depend on sight and a pointer. | Verify semantic accessibility support in the build, keyboard traversal of results and inspector, visible focus, contrast and minimum target sizes. Offer keyboard orbit/zoom and motion controls. Test VoiceOver, rather than assuming enabling a feature completes accessibility. |
| Lower | **Labels and scientific copy compete with the scene.** Observed: MW/M31 labels overlap in the wide overview; several lines of credits span the lower canvas. | Landmark identity becomes less readable, especially during motion or on smaller screens. | Prioritise focused/hovered/bookmarked labels with collision management. Keep required attribution visible in a compact Credits control where asset terms permit, with full credit in the inspector. Use plain labels and explain Mpc/kpc on demand. |

## What should remain

- One continuous galaxy coordinate space, separate from the Gaia star view. Do not shift centres, alter distances or invent memberships to improve composition.
- Single-click smooth approach, orbit around the selected galaxy, wheel-out to the parent view, and Back restoring the saved pose. The live Back check returned to the previous 13.9 Mpc overview; exact pose restoration is also covered by existing navigation tests.
- Real source photographs beside the simulation, preserving source colour. The M31 approach and real-photo panel are a strong starting point.
- The Milky Way as Home and default orbit pivot, with access to the Sun/Gaia hierarchy remaining compatible.
- Background data/image work and bounded detail loading. Improve its visible state, not the underlying asynchronous design merely for cosmetic reasons.
- Explicit scientific limitations. The depth-slice warning and default slice-off fix should remain; this review is not reporting the previously fixed hidden slice as a current default defect.

## Proposed interaction contract

The ordinary journey should be **find → identify → approach → orbit/read → zoom out to the same view**. All presentation modes use the same positions and identities.

1. **Overview:** persistent Search; Back with destination; Milky Way Home; Explore/Structure; Layers. An “Orbiting: Milky Way” chip, width-at-focus scale and compass remain visible. Home emphasises the Milky Way/Clouds; Local Group is one clear scale step away. Distant catalogue context is restrained and explained, not disguised as foreground stars.
2. **Hover/keyboard preview:** stable highlight and small card with name, distance and available representation. No automatic flight merely from hovering. A clustered pick offers candidates.
3. **Approach:** click retains the requested automatic flight and opens information. Target name remains visible throughout. Drag, wheel or a new destination interrupts predictably without snapping. Source/model loading never restarts the flight.
4. **Inspection:** orbit stays around the named galaxy; real photo and basic facts are immediately accessible. Close only hides the drawer. An Information button reopens it. Photo alignment is separate from Home/Back. Unmeasured depth is labelled.
5. **Return:** wheel-out first reveals surrounding space, then rejoins the saved overview. A subtle “Zoom out to return to Local Group” cue explains the handoff. Back performs the same destination restoration explicitly. A user can reverse/interrupt the transition.
6. **Structure:** explicit density/slice view for larger-scale questions, with filters, coverage and coordinate limitations visible. Switching the presentation does not silently reselect sources or relocate objects. Any scientific preset that intentionally changes admission says so before/while applying it.

```mermaid
stateDiagram-v2
    Overview --> Preview: Hover or keyboard result
    Preview --> Approach: Click or Return
    Approach --> Inspection: Settle at target
    Approach --> ManualView: Camera input interrupts
    Inspection --> ManualView: Orbit, pan or zoom
    ManualView --> Return: Wheel out through parent threshold
    Inspection --> Return: Back to named parent
    Return --> Overview: Restore saved pose and settings
    Return --> ManualView: Camera input interrupts
```

[View the proposed layout](galaxy_interaction_concept.svg). This is a static wireframe with illustrative geometry, not a working app or a scientific reconstruction. It demonstrates control hierarchy, focus/return language and fact placement. The photograph area is deliberately a placeholder for the real source image.

## Implementation sequence

**Pass 1 — make the journey coherent.** Persistent search and result states; stable selection record; explicit focus/parent labels; close/reopen information independent of selection; clickable labels and hover feedback; consistent flight interruption; slower configurable motion; quiet Explore presentation. Resolve the M31 details state before adding more inspector features.

**Pass 2 — make space and representations understandable.** Physical footprint versus recognition glyphs; explicit point/photo/model states; orientation compass and alignment controls; label collision management; stable drawer framing; selected-model loading and failure feedback. Retain the real photo. Do not claim a single image provides a measured 3D reconstruction.

**Pass 3 — finish analysis and accessibility.** Restructure Layers/Advanced data, clearly disclose presets and filters, keyboard and VoiceOver support, reduced motion, narrow-window layouts and a task-based usability walkthrough. Pairwise comparison/measurement can follow; use only coordinate conventions for which the reported separation is scientifically valid.

Most of Pass 1 reuses existing identity, pose-history and asynchronous-loading infrastructure. It does not require replacing the rendering engine. Picking semantics, saved selection ownership and accessibility are functional engineering work, not just styling.

## Acceptance walkthrough before calling this finished

These are proposed tests, not tests claimed to have passed today.

| Task | Pass condition |
| --- | --- |
| First launch | Without opening Data/Display, the user can identify the Milky Way, LMC and SMC, see what is estimated, and find the Local Group step. |
| Find M31 | A visible search accepts Andromeda/M31/NGC 224, supports keyboard selection, and clearly distinguishes no result from no usable 3D position. |
| Choose in a crowded field | Hover and click refer to the same identity; the full visible label works; close overlaps have a choice UI. |
| Approach and interrupt | Target remains named; wheel/drag/new selection respond during approach and return; slow and reduced-motion choices work. |
| Orbit through a full turn | No unexplained loss of identity, sudden source swap or empty selection. A thin source projection is explained; the identification marker remains available. Repeat through detail/LOD boundaries. |
| Read a galaxy | Name, source distance, morphology/unknown state and representation are visible before catalogue diagnostics. M31 details resolve or show a useful failure/retry state. |
| Close/reopen information | Focus and selected identity remain; reopening needs no extra flight; drawer resize does not create a history entry or unexpected camera jump. |
| Return | Both Back and wheel-out return to the saved overview pose/settings, including rotation. Destination is visible. No Escape requirement. Repeat after visiting a second galaxy. |
| Preserve spatial trust | Physical-size mode matches the documented size policy; assisted glyphs cannot be mistaken for measured extents. Source/filter changes that affect placement are disclosed. |
| Slow/offline images | Point/preview identities and centres persist; map, selected image and background states are separate; missing imagery has recovery/explanation. |
| Analytical view | Slice/source state is visible and counted; changing view presentation does not silently change the scientific sample. Coverage gaps are not presented as measured empty space. |
| Accessibility/layout | Complete search → approach → facts → Back with keyboard; inspect with VoiceOver; test reduced motion, Retina scaling and a smaller window. |

Retain technical rotation/LOD/history tests as regressions, then add a short observed task session with the user. Record task completion, wrong-target clicks, unexpected camera changes and moments where the user cannot name the current focus. Do not substitute frame counts or screenshots for that evaluation.

## Source pointers

- [Controls and search](../crates/starmaps-app/src/extragalactic_galaxy_controls.rs): menu hierarchy, recognition controls, slice warning and status wording.
- [Integrated UI](../crates/starmaps-app/src/extragalactic_unified_ui.rs): inspector, lazy detail request, selection, picking, drag/wheel handling and shortcuts.
- [Navigation](../crates/starmaps-app/src/extragalactic_galaxy_navigation.rs): fixed transition duration, bookmarks, focus, parent return threshold and landmark side effects.
- [Overlay labels](../crates/starmaps-app/src/extragalactic_galaxy_overlays.rs): naming, context and label placement.
- [Build features](../crates/starmaps-app/Cargo.toml): native GUI dependency features; accessibility needs verification.
- [Earlier navigation design](galaxy_navigation_ui_review.md): several recommendations already existed. Its historical “current implementation” section is outdated and must not be used as evidence for today's runtime. This audit identifies the remaining gap between that design and the actual interaction.
- [Recent rotation evidence](../datasets/performance/galaxy-rotation/verification.json): functional rendering checks from the preceding fix, not a usability study.
