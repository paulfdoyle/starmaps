# Galaxy Home, navigation and structure slices

The integrated Galaxy view now opens around the Milky Way and both Magellanic Clouds. Its source selection starts with all galaxy datasets enabled. Original catalogue views, photographs, stellar/Gaia views, Earth sky, spacecraft and the existing illustrated collection remain available. No original catalogue or image is rewritten by this change.

**Geometry follows the evidence:** independent/calibrated stellar-distance tracers are available for the Milky Way and both Magellanic Clouds. M31 and M33 use explicitly labelled, literature-constrained 3D disc models with bounded illustrative thickness. Other photo-only objects retain unresolved depth; that does not mean the real galaxy is flat. The source photograph and an explanation stay in the inspector. See [the evidence inventory, controls and universe scale](galaxy_3d_evidence.md).


## Natural overview and scientific overlay

A normal launch starts with subdued photographic/model light and a visible reference grid. The grid is a navigation aid independent of the **Accuracy & estimates** toggle; **Display → Reference grid** controls it. The toggle adds scientific tracer colours, formal distance-error bars, evidence badges and the floating legend without replacing galaxy imagery. The Milky Way remains an illustrative structural model and a quiet caption identifies modelled structure.

Home frames 240 kpc across the focus plane. Its opening camera keeps the Galactic plane oblique while avoiding an edge-on view of both Clouds' registered photographic footprints; it does not rotate, rescale or move the galaxies themselves. Both Clouds use their verified registered source photographs and native angular footprints in the image-light renderer. A selected Cepheid population is not used as the luminous outline or overall size of either galaxy. Photo-only internal depth stays unresolved; M31/M33 retain their explicitly constrained 3D disc models. Measured stellar distances remain separate overlays. The optional **Data → Internal 3D tracers → Photo-coloured tracer samples (diagnostic)** requires the scientific overlay; it never suppresses the photograph-derived model. Source RGB and all original positions are unchanged.

The native HECATE footprints are about 9.40 kpc across for the LMC and 5.37 kpc for the SMC. These are catalogue photometric extents, not a bound on all tidal material or every stellar-distance sample. Rotating a photo plane or constrained disc can change its projected appearance; it does not change the source size. The four named Local Group image models are retained independently of the sparse point-centre sample, so catalogue thinning cannot randomly remove them.

The visible controls are **Back**, **Home**, **Places**, **Accuracy & estimates**, **Data**, and **Display**. Zoom landmarks, including the observable-universe reference, are under **Places → Zoom levels**. Source isolation and the original catalogue views remain under **Data**; planes, slices, legend, grid and error-bar settings remain under **Display**. All other application views remain in **Views**. In the natural presentation, the selected-object panel shows the source photograph with a brief explanation, and catalogue details are collapsed.

Use **Views → Galaxies · integrated map**. The map has one compact navigation row; its advanced controls are disclosed in menus. The integrated application bar keeps the Views menu rather than repeating every source as a separate button.

- **Milky Way Home** frames a 240 kpc-wide neighbourhood and resets the orbit pivot to the adopted Galactic centre. The Milky Way is a labelled illustrative structural reference, with physical adopted dimensions; the Clouds use the existing attributed, verified atlas guides. These samples are not a measured full-Galaxy star census.
- **Click** a galaxy to focus and approach it. Its source photo and source measurements appear beside the rotatable map when available. Photo inspection starts from the actual observing direction; **Match photograph orientation** returns to that angle after orbiting. Clicking the Milky Way focuses its structural guide. Clicking a counted aggregate approaches that region rather than presenting it as an individual galaxy.
- **Back** restores the previous camera, focus, dataset selection and display/depth controls. It supports nested selections and keeps at most 32 saved views. On catalogue generation changes, named history selections are remapped through their PGC identity; unresolved old row IDs cannot open another object's details.
- **Wheel zoom** widens the focused surroundings and returns to the saved parent context at an appropriate scale. Scale-landmark changes do not accidentally trigger that inspection-return behaviour. Drag orbits; Shift/right drag pans. Home and Backspace provide keyboard Home/Back when text input is not focused.
- **Places → Zoom levels** zoom landmarks move smoothly through Local Group (3 Mpc across), nearby groups (12 Mpc), local structure (80 Mpc), large scale (400 Mpc), and the admitted full catalogue extent. These are camera presets in one scene, not different databases. The top readout reports actual width across the screen at the focus plane, including viewport aspect ratio.
- **Places** contains direct galaxy destinations, a Groups & clusters submenu and PGC/alias search under Search all named galaxies. On-canvas labels identify the Milky Way, Clouds, selected/named landmarks and applicable region bookmarks; a Home direction cue remains during distant inspection.

**Data** includes All datasets, source inclusion checkboxes and Only buttons for the independent distance catalogues. Source changes retain the camera and invalidate the old detail result. Original HECATE, NED-LVS, GLADE+ and SGA dataset views can be opened directly there. SGA provides imaging/angular geometry; its standalone view retains unknown-distance objects in the sky rather than inventing radial placements. Its inclusion in the integrated map adds linked imaging to admitted distance solutions.

The checked **Use reliable nearby placements** option requires the existing independent/nearest-distance eligibility below 2 Mpc. It keeps poorly constrained near-zero radial estimates from cluttering the Home neighbourhood. It is an explicit reversible selection, does not remove original rows, and does not exclude distant photometric entries. It remains constant across zoom levels rather than silently changing source selection.

**Display** contains the Galaxies / Structure / Both display choices, object labels, colour legend, reference grid and depth controls. Individual photographic colours are unchanged. The on-screen legend identifies the catalogue-centre colours as distance method: independent blue, spectroscopic green, photometric orange, native/unknown grey and other purple. They are not redshift or intrinsic-galaxy colours. The natural overview uses population-balanced samples at native coordinates; the scientific Structure mode retains the counted-density renderer.

The reference grid can use the Galactic or Supergalactic plane through the focus. Spacing adapts through a 1–2–5 sequence and is labelled in physical units. The grid never moves galaxies onto the plane. Grid segments crossing the camera's near plane are clipped rather than disappearing as a complete line.

The normal integrated navigation has no spherical selection boundary: it clips to the rectangular viewport/frustum plus the explicitly displayed depth slab. **Depth follows zoom** gives a labelled view-plane depth appropriate to the local framing. For structure, choose a fixed thickness, offset and view/Galactic/Supergalactic plane. Local/large structure presets start with a thinner Supergalactic slice. The selection applies to galaxy centres, not interior cuts through a galaxy. Disable depth filtering to retain all depths. Original native distance coordinates are preserved; the new controls do not introduce a common cosmological/comoving reconstruction.

Performance reuses the bounded spatial worker, count-preserving hierarchy, lazy native rows and existing image/model budgets. Slab boundary counts are evaluated before aggregation and cached for a fixed slice; camera rotation of a fixed-plane slice can reuse them. The clipped-node cache is bounded at 4,096 nodes. The last scene remains interactive during refinement and is labelled when it represents a previous selection. The status layout reserves constant space so changing Ready/Refining text cannot resize the canvas and continually trigger another query.

The Home reference uses at most 16,000 existing deterministic Milky Way light samples. The actual walkthrough loaded two Cloud images at Home, one additional M31 guide on focus, and zero population/overview images. There is no bulk photo preload. Storage reconnect recovery remains in the shared photo loader.

Verification and screenshots are in `datasets/performance/galaxy-home-ui/`:

- `home.png`, `andromeda.png`, `back-home.png`, `structure-slice.png`: actual catalogue and verified guide rendering through the real egui/Metal path, with no native window opened by the test.
- `walkthrough.json`: native-coordinate scene, labels, selected dataset, image-light counts, slice and bounded loading audits at each step, plus rendering/fence timing. These measurements exclude native window presentation/vsync.
- `catalogue-preservation.json`: all 16 source masks and nearest masks preserve their reference totals; all-enabled linked entries remain 24,055,943. These entries are not a certified distinct-galaxy census.
- The 650-frame source-arrival regression verifies continued orbit/zoom and scene replacement while a new spatial generation is published.

Relevant tests:

```sh
cargo test --release --locked --offline -p starmaps-app --lib
cargo test --release --locked --offline -p starmaps-app --bin starmaps-app
cargo test --release --locked --offline -p starmaps-app --bin starmaps-app integrated_home_navigation_and_slices_offscreen -- --ignored --nocapture
cargo test --release --locked --offline -p starmaps-app --bin starmaps-app integrated_headless_orbit_zoom_and_arrival -- --ignored
```

Ordinary regression tests cover exact nested Back/Home, source isolation without moving the camera, history identity across catalogue refresh, physical width on landscape/portrait canvases, slice geometry, exact coarse boundary counts, quality selection, bounded caches and near-plane grid clipping. Temporary fixture files are created under `datasets/` and removed when their test finishes.

The conservative photographic-geometry review has separate evidence in `datasets/performance/conservative-galaxy-review/`: Home/M31/Back/structure screenshots, the real-catalogue Metal walkthrough, 108 library and 65 application regression results, and the verified signed installation. Geometry regression tests require zero inferred line-of-sight depth, preserve projected image moments and RGB, and prevent source-photo reload loops in both map and sky inspection. The native installed app was also opened on the Large Magellanic Cloud with its source photo beside the map.

Natural-overview verification is in `datasets/performance/natural-home/`. `home.png` and `home-scientific.png` use the same physical camera and canvas with the diagnostic overlay off/on; the walkthrough checks identical framing and catalogue totals. Natural Cloud light positions are independently matched against the source-distance publication, and source files/images remain unchanged. The normal no-argument startup and all Views-menu destinations remain available.


## Zoomed-out overview and Places

**Places** now groups four direct galaxy destinations (the Large and Small Magellanic Clouds, Andromeda/M31 and Triangulum/M33), Milky Way Home, groups/clusters, physical zoom levels and catalogue search. A galaxy destination is disabled when the enabled sources have no adopted distance; its hover text explains how to restore a distance source. Source-qualified catalogue positions drive galaxy focus. Region bookmarks reuse the existing documented navigation centres, not inferred cluster membership. Back preserves the camera and settings before a trip.

The natural overview no longer spends its point budget on the first octants and replaces the remainder by single cell-centre dots. That older mixture exposed artificial loading-cell boundaries as blocks. It now allocates at most 40,000 representatives over the entire admitted visible-leaf population, separately by distance method. Every representative is an actual source record at its unchanged coordinate. Integral weights sum to the exact admitted total per method; they describe a sampled population, not additional objects placed at the same coordinate. At close range, when fewer than 40,000 entries qualify, every admitted record is available. The status shows when a sampled overview is in use.

The sampling is deterministic for a fixed query. Bounded worker-side caches retain up to eight representatives per leaf and method (48 MiB payload cap, with separately bounded map entries) alongside the existing 32 MiB page cache. Original catalogues, prepared immutable generations and source images are unchanged. The last scene stays interactive during refinement. A first wide query may read many leaves; warm queries reuse the compact samples. The scientific counted-density mode and original dataset views remain available.

This change removes artificial differences in detail between loading cells. Actual survey footprints, masks, slice edges, missing observations, redshift-distance uncertainty and population selection remain visible. In particular, radial streaks and apparent voids are not automatically verified physical structures. We do not smooth over gaps or invent galaxies to hide them. The wide-view caption explicitly identifies native catalogue distances and incomplete coverage.

Verification: `datasets/performance/galaxy-places/` contains full-catalogue sampling benchmarks, native-coordinate/count-weight regression results, and a twelve-stage real-catalogue Metal walkthrough including 400 Mpc, Coma and full-catalogue natural overviews. Timing includes offscreen GPU rendering/fences, not native presentation/vsync. To reproduce the read-only sampling benchmark:

```sh
cargo test --release --locked --offline -p starmaps-app --lib full_catalogue_overview_sampling_benchmark -- --ignored --nocapture
```


## Restored visual invariants

`datasets/performance/galaxy-restoration/` records the correction to the over-simplified natural view. The walkthrough now requires both photographic Cloud models to be drawn at Home, their native radius ordering to be retained, and the reference grid to remain enabled with the scientific overlay off and on. It also checks original-photo inspection, Andromeda inferred depth after orbit, identical toggle framing, navigation and broad-scale sampling. Counts/navigation-only tests did not catch the earlier presentation regression; the visual-model requirements are explicit now.


## Web-style readable galaxy light

The web implementation was inspected at `http://127.0.0.1:8774/`, including Milky Way & Clouds and the LMC drill-down. Its useful visual choices are dense photo-coloured light, small point footprints and promotion of the largest visible models. The integrated native renderer now uses that detail policy: up to four dense image models, up to 100,000 samples in a selected/promoted model, high-resolution verified source RGB/masks for prepared atlas detail, and a 140,000-image-point frame cap. The separate Milky Way illustration uses the existing 100,000-point source with the same adaptive 96/384/1,536/6,144/24,576/100,000 ladder. Combined model light stays at or below 240,000 samples, alongside the bounded catalogue-centre layer. Small 0.8px light samples replace the oversized overview splats. Dense work and high-resolution reads stay on existing image workers; the existing 256 MiB image-cache bound remains enforced.

**Display → Keep galaxy images recognisable** starts enabled. As the map widens beyond Home, a common screen-space light-model multiplier grows continuously from ×1 to at most ×16. It enlarges the Milky Way and galaxy image light around each unchanged native centre. The map explicitly displays **Galaxy images ×N · centres and distances unchanged**, even if the Milky Way itself is off-screen. The grid and width readout still measure the true coordinate map; enlarged light outlines do not represent physical extents. Disable this option to compare true physical sizes. Focusing any individual galaxy also returns image scale to ×1 automatically, while retaining dense detail and the original source-photo sidebar. Back restores the saved display preference.

This changes visual sampling and display size, not the catalogue positions, distances, source RGB, classification or depth evidence. Measured tracers remain at true native positions. The prepared source images and original web implementation are untouched. Photo-only depth remains unresolved, and the M31/M33 constrained-disc models retain their existing labelled assumptions.

`datasets/performance/web-render-parity/` records the Home, Local Group with readable images, the same Local Group camera at physical size, the selected M31 source-photo comparison, rotation and the remaining navigation walkthrough. Tests require a dense rendered M31 at Local Group scale and identical camera, coordinate target and admitted population when switching physical/readable size.

## Persistent photographic light and temporal continuity

The integrated Galaxy view now keeps a verified photographic surface independently of the fine light-sample budget. Its registered TAN pixels, source RGB and existing background mask remain the basis of the appearance. M31/M33 use the same reviewed, bounded mean-depth profiles as the existing constrained light models; other photographs acquire no new inferred depth. A 16×16 surface grid preserves perspective while clipping individual near-plane-crossing triangles instead of dropping an entire image. Original photographs remain beside selected objects in the inspector.

Image eligibility no longer has the twelve-object quota. Named placements and a bounded cache of previously resolved native placements remain independent of the sparse catalogue-centre sample. Source masks, native centres, counts and structure slices are retained. The worker and canvas retain partly visible images even when their centres move off screen. Fine geometry is no longer immediately destroyed when it loses one of the four detail-loading slots. Visible images have a short retention period and cannot be evicted to admit another image; an admission that cannot fit is deferred. Stale sparse completions cannot downgrade a denser image, including an unselected one. The resident image-byte budget remains 256 MiB; the entry ceiling is now 192, allowing more small photographic representations within that same byte budget.

The photographic baseline fades smoothly between 1 and 5 projected pixels. Initial publication fades in over 0.3 seconds; upgrades keep the existing baseline and arrival state. The fine overlay varies continuously with projected size and is capped at 8,192 displayed samples per image in the integrated view, backed by up to 24,576 cached samples for constrained structure. Image surfaces carry the outline, avoiding the previous need for 100,000 visible points per galaxy. The Milky Way remains an explicitly illustrative model, using a fixed 32,768 existing samples with overlapping soft light kernels and a smooth unresolved fade. It is not presented as an external photograph or complete measurement.

Readable-image enlargement follows camera width continuously, including focus flights. Selection itself no longer instantly removes the multiplier. It normally reaches ×1 during a close inspection; any remaining enlargement stays labelled. Display → Keep galaxy images recognisable can still be disabled for physical-size presentation. Catalogue coordinates and separations are unchanged.

Verification evidence is under `datasets/performance/galaxy-continuity/`. `native-continuity.json` records per-frame image identity, photographic surface presence, opacity, native centres, source-image hashes, memory estimates and native start-to-start frame intervals through repeated Home/Local Group zoom reversals and a full M31 orbit. The diagnostic window closes itself without changing source catalogues or saved views. Reproduce with:

```sh
cargo test --release --locked --offline -p starmaps-app --lib
cargo test --release --locked --offline -p starmaps-app --bin starmaps-app
STARMAPS_GALAXY_HOME_EVIDENCE="$PWD/datasets/performance/galaxy-continuity" cargo test --release --locked --offline -p starmaps-app --bin starmaps-app integrated_home_navigation_and_slices_offscreen -- --ignored --nocapture
cargo build --release --locked --offline -p starmaps-app --bin starmaps-app
./target/release/starmaps-app --galaxy-continuity-review "$PWD/datasets/performance/galaxy-continuity"
```

The native timing includes preceding drawing/presentation and event-loop scheduling. The separate thirteen-stage offscreen walkthrough includes rendering/fences but excludes native presentation. The first native attempt caught a genuine whole-surface near-plane dropout; its report is retained as `native-continuity-initial-failed.json.gz`. Use the final report for the corrected run. Regression tests cover near-plane clipping, unchanged image identity through zoom reversals, late unselected completions, visible-cache pressure and selection-size continuity. Catalogue acquisition indexes and prepared-guide inventories are compared before/after in `data-preservation.json`; original photos are validated by the existing receipt and source-hash readers.

## Current continuous Milky Way and portrait presentation

The Milky Way point-glyph and earlier recognition-size policies described in the historical checks above have been superseded. The current Home scene uses a cached, continuous emissive Milky Way volume explicitly labelled **Estimated 3D structure**, plus a stronger, explicitly labelled readable-image mode for other galaxies. Original catalogue centres, distances and the 503-object collection are retained. See [the current rendering and verification notes](continuous_galaxy_light.md) for the controls, bounds and sixteen-stage/1,800-frame verification.
