# Galaxy navigation and UI review

Implementation update: the first navigation/grid/slice stage is now implemented. See [Galaxy Home controls and verification](galaxy_home_view.md). The design analysis below is retained as the basis for subsequent stages.

This proposal covers the Galaxy view and its transitions into galaxy inspection. It builds on the integrated spatial catalogue, the existing Milky Way reference model and the verified HECATE/SGA photo-coloured models. It is an analysis and implementation specification; it does not change application behaviour.

The recommended experience is one continuous map with recognisable scale landmarks, orbiting around a clear focus, and a dependable route home. At small scales show individual galaxy structure; at large scales show the distribution of galaxy centres through adjustable slices and counted density. Free flight is a secondary navigation option.

1. **What the current implementation explains.**

   `extragalactic_unified_ui.rs` starts around the Milky Way at scale 200 Mpc, with all four source switches enabled. The actual-data reference query contains 813,938 admitted entries within that 200 Mpc radius. The Milky Way is drawn as a labelled marker in this view, rather than the existing structured reference galaxy. This is too large a starting scale for understanding the Milky Way, the Clouds and Andromeda.

   The integrated view already has rectangular screen/frustum culling. Its additional `local_volume` filter in `extragalactic_unified.rs` admits only centres within a sphere of radius `scale` about the focus. That spherical selection can produce the circular boundary. Removing a circular viewport mask alone would not fix it.

   A point click currently selects/inspects an individual record; it does not automatically make that object the close-up camera focus. A named-object button changes target and scale immediately, while wheel zoom retains the current target. There is no integrated navigation history restoring the previous focus/view, and no persistent Milky Way Home control.

   The renderer already has useful foundations: an immutable spatial index; coalesced background queries; lazy row details; a 32 MiB decoded leaf-page cache; counted aggregates; bounded photographic detail; and selected-image priority/reconnect recovery. Those should be reused.

2. **A continuous zoom ladder with useful landmarks.**

   The following widths are initial framing proposals, measured across the viewport at the focus plane. They are not object membership boundaries or changes to coordinates. Presets should frame their named anchor objects with padding on the actual viewport aspect ratio.

   | Landmark | Starting width across the view | What should be readable |
   | --- | --- | --- |
   | Milky Way neighbourhood — Home | About 300 kpc | Structured Milky Way, LMC, SMC and admitted nearby satellites |
   | Local Group region | About 3 Mpc | Milky Way, Andromeda, M33 and available surrounding dwarfs |
   | Nearby galaxy groups | About 10–15 Mpc | Nearby groups around M81, Centaurus A and Sculptor, where supported by the catalogue |
   | Local structure | About 50–100 Mpc | Virgo/Fornax regions, concentrations and neighbouring sheets in a selectable slice |
   | Large-scale structure | About 300–600 Mpc | Larger observed distribution, using density plus a movable depth slice |
   | Full available catalogue | Fit the admitted catalogue extent | Coverage and broad distribution, with quality and coordinate convention visible |

   These are bookmarks in the same scene. Scrolling moves smoothly between them; it does not swap catalogues, rearrange galaxies or change the distance-quality selection. The active scale label follows the camera. Buttons can animate to a useful view, and should not silently reset the user's rotation during normal scrolling.

   The opening view should be a slightly inclined Milky Way view with the Clouds recognisable. Show a modest number of nearby labels rather than requiring users to identify everything by appearance. Existing illustrative whole-galaxy geometry needs an unobtrusive "structural model" label; it is not a complete measured star census. Actual stellar measurements can remain an explicitly selected layer.

3. **Focus, orbit, return and transition rules.**

   Drag orbits around the named focus. Shift/right drag pans. The wheel changes scale. The focus name stays visible even when the object becomes subpixel.

   Clicking an individual galaxy saves the current camera/target/scale, focuses its catalogue centre and animates to an inspection scale based on its angular size and adopted distance. The original photograph opens alongside its 3D model when available. Model loading refines the same scene without restarting the camera flight. With no verified model, retain a clearly labelled centre/basic shape and all native details.

   Clicking an aggregate approaches/refines that region; it must not pretend the aggregate is a single galaxy. Close pairs need an object-choice list when picking is ambiguous.

   **Back** restores the exact previous focus, rotation, scale and display selection. **Milky Way Home** always restores the home framing. An offscreen direction cue points toward the Milky Way during distant inspection.

   Zooming out of a selected close-up should widen that object's surroundings first, then smoothly rejoin its saved parent view when the framing can contain the transition. A continuous camera change is acceptable; moving galaxy centres to make the return look smoother is not. Back/Home remain explicit alternatives at all scales. Save subsequent selections as a stack, so M31 → satellite → Back → M31 → Back works predictably.

   Switching between top-level application views should preserve each view's state. In Galaxy view, catalogue names belong in Data controls, not as competing primary views or app launchers.

4. **Grounding, scale and screen boundaries.**

   Use a faint rectangular reference grid passing through the focus, with adaptive 1–2–5 spacing and labelled axes. It is a coordinate reference, not a physical sheet of matter. At Home use the Galactic plane; offer Supergalactic plane for larger-scale structure and an Off option. Changing a plane must not flatten points onto it. Do not silently rotate the camera or change coordinate frames while the user is orbiting.

   Use short drop lines only for selected/hovered objects to convey height above the reference plane. Fade minor grid lines with distance so they do not obscure galaxies. Provide face-on, edge-on and reset-orientation controls plus a small orientation compass.

   Put the distance/scale readout at the top: for example, "Width at focus: 300 kpc" and "Grid: 50 kpc". In perspective, specify the focus plane because foreground and background have different apparent scales. A map/orthographic option gives a uniform screen scale for planar comparisons. A two-object measurement tool reports 3D separation in the adopted coordinate system, independent of screen projection.

   Clip rendering to the rectangular viewport/frustum. Remove the implicit spherical selection from the normal navigation experience. Keep depth selection explicit: a visible depth slab/box with adjustable thickness and position. Thus the user controls foreground/background clutter without a hidden circle or sphere. Frustum culling remains a performance operation, separate from the scientific selection.

5. **How to make large-scale structure readable.**

   Three display choices should work on the same positions: **Galaxies**, **Structure**, and **Both**. Galaxies shows resolved shapes and small centre markers. Structure shows counted density in an explicit slice, with optional selected landmarks. Both combines those with restrained contrast.

   At wide scales recommend Structure and make Slice prominent. A useful starting local-structure slice might be 10–30 Mpc thick, then adjustable relative to the map scale and distance uncertainty. Label the actual thickness and allow sliding it through the volume. A 2D reference-plane projection and the oblique 3D slice should share the same selection.

   Count every admitted linked entry in its spatial cell. Use a log/asinh display response to avoid saturated cluster cores; disclose the transfer and hold the brightness range fixed while panning/orbiting. Provide an explicit auto-range/reset action. Aggregate rendering is a display-resolution change, not random subsampling. Do not convert counts into physical number density without a consistent coordinate metric and a known cell/slab volume.

   Preserve original photo colours in individual galaxy inspection. Use a quiet single-colour density display by default, with distance-quality colours available separately. Limit labels by projected spacing, retaining selected and bookmarked objects.

   Offer a clearly labelled structural-quality selection based on admitted independent/spectroscopic distance solutions. Photometric-distance entries remain available through an explicit inclusion control; do not silently add/remove them as zoom changes. The earlier local audit found a photometric-distance category for 98.8% of the placed galaxy-class GLADE+ rows. More rows can increase radial smearing rather than reveal finer structure. Spectroscopic redshifts also contain peculiar-velocity distortions, especially in clusters: do not automatically reshape those into supposed true filaments.

   Survey masks, Milky Way obscuration and varying completeness must be distinguishable from measured empty space. A gap is not automatically a void. Do not invent connecting filaments, dark matter, gas, streams or physical group membership from an attractive arrangement of points. SGA image group IDs describe overlapping imaging, not confirmed gravitational groups.

6. **Position and distance accuracy are an explicit acceptance requirement.**

   An independent recalculation from the existing 503-model export reproduced the stored Cartesian positions for LMC, SMC and M31 using their RA/Dec and native observer distances, with zero difference at the stored floating-point precision. Those distances are 0.0499, 0.0615 and 0.7722 Mpc respectively. This verifies that conversion for three anchors; it does not validate every catalogue entry or make the measurements exact.

   Catalogue observer coordinates are Sun-centred, while the Home orbit pivot is the Galactic centre. Retain the adopted Sun–Galactic-centre offset. A displayed source distance and a measured separation from the Milky Way centre must be labelled separately.

   The combined map explicitly preserves native catalogue radial distances. Its manifest states "not comoving separations". At cosmological scale, a map combining native luminosity-distance radii is not yet a rigorously consistent spatial map. Keep that existing native view available, and implement a separately versioned common cosmological coordinate solution before presenting wide-map pair separations as physical spatial distances. Preserve redshift frame, distance method, cosmology, errors and original columns. Galaxy physical sizes also need the appropriate angular-diameter distance, rather than treating luminosity distance as interchangeable with size distance.

   Prefer reviewed independent-distance measurements nearby under a documented policy, retain alternatives, and expose disagreements. Dataset toggles must explain when the adopted position changes. Positions must never be rescaled to make clusters look cleaner or galaxies easier to see. Any enlarged visibility glyph needs to be distinguishable from a physically scaled galaxy.

   The compact spatial leaves currently store Float32 positions. Keep them for distant overview if within a documented screen-error budget; on close inspection use native Float64 centres and offsets relative to the camera/focus before GPU conversion. Compact cache precision must not limit detailed placement, picking or reported separation.

   A photo constrains observed sky footprint, colours and projected position angle. Its unseen depth/inclination is not uniquely measured by that photo. Keep estimated-depth labels and distinguish a source-based structural model from photo-constrained light samples, especially when inspecting a galaxy from a new viewing direction.

   The map's approximately 24.06 million linked entries are not a certified distinct-galaxy census; unresolved cross-catalogue overlap remains. Preserve source/identity provenance and show record/link counts with accurate names.

7. **Efficient loading fits this navigation.**

   Load only the compact spatial overview needed for the current frustum and explicit depth selection. Reuse the current query worker and bounded page cache. Keep world coordinates stable while queries refine in the background. Load full strings and measurements only for selection/search results.

   Home may warm the three explicitly visible Milky Way/LMC/SMC guides, using compact cached detail first. That should not trigger decoding all downloaded galaxy photos. Approaching a resolved galaxy requests its preview; selection has highest priority for the verified original and detailed light model. Prefetch only the next likely zoom level or selected destination, with cancellation and enter/exit hysteresis. Keep bounded memory/disk budgets and automatic drive reconnection handling.

   The existing actual-data offscreen test measured 4.71 ms median and 7.23 ms p95 on Apple M5 Pro, excluding native window presentation/vsync. This supports reuse of the spatial renderer; it is not a measured native-app frame-rate guarantee. Measure time to useful Home view, click-to-first-detail, actual native orbit/zoom latency, peak memory and visible scene stability after the UI changes.

8. **Free flight is useful as a later option.**

   Keep Orbit as the default. Free flight adds camera translation and look direction, with speed scaled to current map scale, a visible speed readout, stop/pause, focus lock, saved bookmarks, and Back/Home always available. Provide both keyboard and visible controls. In flight, wheel speed and orbit zoom must not be ambiguous.

   Free flight helps inspect a cluster or travel along an observed concentration, but does not solve overlapping projected galaxies or uncertain radial distances. It should use the same slice, loading and coordinate rules. Establish Home, history, scale and focus cues before adding it.

9. **Proposed screen layout and implementation order.**

   The top bar contains the existing top-level view selector, Back, Milky Way Home, focus name, the physical scale readout, and search. A compact scale-landmark row offers Home → Local Group → Nearby groups → Local structure → Large-scale structure → Full catalogue. The canvas takes most of the window. An optional small tool strip controls reference plane, orientation and display/slice. The right inspector appears on selection with the photo, model description and measurement provenance. Catalogue switches, cache statistics and advanced quality settings belong in a collapsible Data panel.

   First implement the Home scene and unified camera/history transitions, with scale presets and top scale readout. Second remove the implicit sphere from normal navigation and add the grounding grid plus explicit depth slice and Structure display. Third complete the precision/distance-policy checks and transparent quality controls, then profile/cap prefetch and native frame delivery. Add Free flight after that foundation is usable. Coordinate correctness remains a gate for each stage, not a late cosmetic change.

   Acceptance walkthrough: launch into Milky Way and Clouds; orbit; zoom to M31/Local Group; click M31 into photo/model inspection; rotate and return exactly; zoom into a wider named structure; reveal it with a clearly labelled slice; reach the admitted full catalogue without a circular viewport crop; return Home in one action. Verify no galaxy centre changes during model LOD/loading, independent numeric projection/separation checks, stable on-screen scale after resize, explicit unknown-distance handling, source-preserving quality controls, and recovery after storage reconnection.

Evidence and references: [current integrated map](unified_galaxy_map.md), [earlier data audit](unified_galaxy_view_proposal.md), [actual query report](../datasets/performance/unified-galaxies/actual-query-report.json), [actual offscreen report](../datasets/performance/unified-galaxies/actual-offscreen-report.json), [observed catalogue slices](../datasets/galaxy-data-review/unified-view/observed-structure.png). External documentation: [NED-LVS distance selection and completeness](https://ned.ipac.caltech.edu/NED::LVS/), [GLADE+ distance definitions](https://glade.elte.hu/), [SGA projected imaging and group definitions](https://www.legacysurvey.org/sga/sga2020/), [cosmological distance definitions](https://www.astro.ucla.edu/~wright/cosmo_02.htm), and [redshift-space distortions](https://ned.ipac.caltech.edu/level5/March12/Coil/Coil4.html).
