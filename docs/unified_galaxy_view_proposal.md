# One integrated extragalactic view

Implementation update: the catalogue map, source switches, navigation and progressive loading are now implemented. See [behaviour and verification](unified_galaxy_map.md). The design review and original audit below are retained as the basis for the change.

## Recommendation

Make the population of catalogue galaxies the main map. Keep photographs and detailed 3D light models as progressive detail on those same objects. Opening the map should not decode a photograph or prepare a point model for every downloaded observation.

Use a count-preserving spatial hierarchy for the large overview, individual catalogue centres and simple 3D shapes closer in, and the existing photo-coloured 3D models on approach. Dataset switches, named regions, nearest galaxies and the named-galaxy list should all operate in this one view and preserve the camera. Photos remain available in the inspector and gallery.

This document is a design/data review, with a completed read-only audit. It does not claim that the combined application view has already been implemented or benchmarked. No native app was launched or installed during this review.

## What is making the current view slow or misleading

The screenshot is an image/model-led overview. `extragalactic_ui::State::new` sets `photos.all_images = true` and hides catalogue-only galaxy markers. `Overview::pump_inner` queues all available observations before considering whether they occupy a useful number of pixels. The 3D path calls that pump before deciding which shapes to draw. It also prepares sky-view atlas tiles for those observations.

The earlier improvements made frame delivery smoother while this happens. They did not remove the unnecessary work: one completed cold-application-cache run still spent roughly five minutes preparing almost 20,000 observations. Time to a useful population map and time to the first requested detailed galaxy are different performance measures from orbit-frame p95.

The main overview also combines a selected 503-model collection with a photo-linked sky layer. The separate complete-catalogue viewer supports one catalogue at a time. Consequently the image/model view is not a census of all the downloaded galaxy positions, and photographic availability affects what is visible.

## Audited local data

All 50 published Arrow parts were read with numeric-column projection. Row totals and galaxy-class counts match the publication metadata. These are counts of source records, not distinct physical galaxies.

| Source | Native records | Galaxy-class records with usable native distance-map placement | Role in the combined view |
| --- | ---: | ---: | --- |
| HECATE v1.1 | 204,733 | 204,720 | Nearby positions, identifiers, native distances, sizes and morphology |
| NED-LVS 2026-12-16 | 2,134,938 | 2,102,252 | Wider local volume, object types, distance methods and flags |
| GLADE+ | 23,181,758 | 21,884,622 | Broad coverage, with especially important distance-method controls |
| SGA-2020 | 383,620 | 0 independent native radial placements | Imaging, angular geometry and linked-object detail |

The total is **25,905,049 source records**. Adding these numbers does not produce a unique galaxy count. SGA can acquire placement through the existing explicit, position-checked HECATE links; that remains a HECATE distance attached to an SGA observation, not an independent SGA radial measurement.

In GLADE's placed galaxy-class rows, 21,623,093 of 21,884,622 (98.8%) have the publisher's photometric-distance category. Photometric estimates must remain available, but a structural view should make their uncertainty visible and offer a measured/spectroscopic-distance selection. A blank or diffuse region in that selection does not establish a physical void.

The local NED snapshot also contains galaxy-labelled, redshift-derived distances extremely close to zero. One example is `DESI J157.4556-26.4392`: native distance 0.000235914 Mpc with uncertainty 0.0375507 Mpc. This is not a defensible precise nearest-galaxy placement. The nearest-1,000 view must use the chosen eligible distance solution and uncertainty policy, rather than blindly sorting every positive value. Preserve the native row and expose why a placement is held.

The script checked existing publication sizes and counted their rows; it does not replace the original publishers' byte-level/source-validation receipts.

## Is there structure?

Yes, the downloaded positions are visibly non-uniform. The figure below uses actual galaxy-class centres within native distance 100 Mpc and a supergalactic slice of ±15 Mpc. It preserves native distances and plots unsmoothed observed counts. HECATE contributes 26,305 rows to this slice, NED-LVS 33,443 and GLADE+ 36,064. The catalogues overlap and are shown separately, not summed as independent populations.

![Observed counts from the existing catalogues](../datasets/galaxy-data-review/unified-view/observed-structure.png)

The underlying cosmic web contains clusters, filaments and voids, as described by [NASA](https://science.nasa.gov/universe/galaxies/large-scale-structures/). However, the figure alone does not establish which individual streaks or gaps are physical: selection footprints, radial errors and the reuse of common input catalogues also make patterns. The plot is a data/display diagnostic, not a reconstruction of the complete matter distribution.

The application should provide individual centres, projected count density, and a movable physical-coordinate slice. Start at a useful local-volume scale, approximately 200 Mpc, rather than fitting to the most distant uncertain row. Keep a full-range option. Use supergalactic orientation as a useful starting view, while retaining free 3D orbiting.

Native luminosity distances are not interchangeable with comoving separations. The first implementation can explicitly retain native-distance coordinates, especially for nearby exploration. A cosmological-scale mode needs a separately documented, consistent coordinate/cosmology policy, with measurement frames and distance provenance retained. It should not silently reinterpret the current distance column.

[NED-LVS documents its completeness and distance selection](https://ned.ipac.caltech.edu/NED::LVS/). [GLADE+ documents its overlapping input catalogues and distance fields](https://glade.elte.hu/). These catalogues are not independent replications of the sky.

## Options

| Approach | Benefits | Limitations | Decision |
| --- | --- | --- | --- |
| Combine compact catalogue centres and the existing GPU count renderer | Fastest first implementation; reveals source coverage and observed concentrations without images | Still needs identity links and consistent distance selection; loading every numeric row can delay the first complete view | Useful first increment |
| Add a count-preserving spatial hierarchy and load detail on approach | Fast coarse first frame; bounded drawing, picking, memory and image I/O; supports all catalogue scales in one view | Requires a versioned combined index and aggregate/leaf generation | Recommended architecture |
| Prepare detailed models or photographic shapes for the entire catalogue first | Detail is resident eventually | Long startup, wasted decoding, large memory/GPU cost; image availability biases the map | Unsuitable for the population overview |

The existing isolated GLADE GPU-density benchmark counted 21,884,622 eligible centres in 3.89ms median on this machine, compared with 291.63ms for full individual one-pixel drawing. That is a useful existing foundation, not a new end-to-end combined-view FPS measurement. See [the benchmark scope and evidence](glade_performance.md).

## One galaxy, several records and observations

Build an object index linking source-qualified records, native aliases, measurements and observations. Use explicit identifiers such as PGC and supplied cross-catalogue names, with uniqueness and coordinate-consistency checks. Read additional identifiers from the original local tables where the compact display publication omits them. Ambiguous identifiers and unresolved matches remain explicitly unresolved; angular proximity alone is not enough to merge a close pair of galaxies.

One linked galaxy contributes once to the population count, regardless of how many catalogues, images or point-model files describe it. Preserve all original measurements and classifications. Record the versioned policy choosing the plotted distance; prefer suitable redshift-independent measurements nearby and expose disagreements. Avoid treating absent quality flags as confirmation of quality.

Each source checkbox changes the evidence admitted to the same map. Disabling a source removes its observations and measurements from the active solution. Objects with another enabled identification remain. If the preferred distance changes, show that fact rather than disguising it as a new galaxy or a discovery of moving structure. An optional fixed-reference coverage comparison can distinguish coverage differences from distance-solution changes, provided the reference source remains clearly labelled.

The status should distinguish source records, linked galaxy entries, unresolved matches and sky-only entries. Dataset switches preserve the camera and show added/removed entries. For SGA, the visible effect can be imaging or angular-geometry availability rather than a new independent 3D population.

## Progressive rendering and loading

1. **Far away:** draw counted spatial cells/density and resolvable catalogue centres. Aggregates are labelled as counts, not fictitious galaxies at cell centres. Counts retain every eligible linked object; no equal-quota or uniform sample is substituted for density.
2. **Individual galaxy resolved:** draw a cheap 3D shape using available catalogue size/orientation/type. An unresolved centre does not need a JPEG. Unknown shape properties are labelled as estimates.
3. **Approaching visible galaxies:** request bounded photographic previews and their 3D light models, prioritised by projected size and proximity to the camera. Preserve the current source validation and selected-object priority slot. Cancel obsolete queued requests when the view changes.
4. **Selected close inspection:** use the detailed model, with the original photographs in the inspector. Preserve the existing detail point budget and cache limits.

Use frustum/distance tests, spatially indexed picking, and separate enter/exit thresholds so zooming does not repeatedly load and discard the same detail. The first map should perform **zero photographic decodes**. Sky/gallery texture atlases should not be required for a catalogue-wide 3D map. Opening the view should not wait for all photos or all prepared models to become ready.

Build the hierarchy from immutable catalogue generations on workers. Publish compact coarse nodes first and load spatial leaf pages on demand. Retain string-heavy names and full measurements in the existing bounded detail storage. Dataset changes invalidate affected cells/generations, while the last valid scene remains interactive. Camera-only orbiting updates uniforms, not the catalogue or photographic caches.

## Navigation in the single map

Keep the named-galaxy list and full name/native-ID search. A familiar target opens the same map at that object and then refines it; it does not require opening another catalogue mode or loading every other detailed galaxy.

Provide bookmarks for the Local Group region, the closest 1,000 eligible linked galaxies to the Milky Way, and named regions such as Virgo, Fornax, Centaurus, Norma/Great Attractor, Perseus–Pisces and Coma. These are camera/selection presets within the same scene. A region and a confirmed group-membership list are different things and must have different labels.

The audit extracted native reference galaxies already present for several regions: M31; NGC 4486/M87 for Virgo; NGC 1399 for Fornax; NGC 4696 for Centaurus; NGC 1275 for Perseus; and ESO 137-006 for a Norma-region reference. These are reference galaxies, not asserted gravitational centres or complete group memberships. The Great Attractor is a region/flow context, not one extra galaxy. A velocity-flow display requires appropriate velocity data, not arrows inferred solely from galaxy positions.

Do not use SGA image `GROUP_ID` as a physical-group membership catalogue: its [grouping is designed for overlapping imaging and mosaics](https://www.legacysurvey.org/sga/sga2020/#group-catalog).

## The objects around Andromeda

The image alone cannot identify the approximately 40 visible features. Faintness or absence of obvious spiral arms is not sufficient to classify a feature as a non-galaxy. [NASA's Andromeda satellite review](https://science.nasa.gov/missions/hubble/nasas-hubble-provides-birds-eye-view-of-andromeda-galaxys-ecosystem/) describes genuine faint dwarf companions.

The local check within 5° of M31 and native distance ≤2 Mpc found eight HECATE galaxy records and nine NED records, of which eight are galaxy-labelled and one is `IrS`, not a galaxy type. These are overlapping records, not 16 distinct galaxies. M32 and M110 are explicitly present as galaxies. This bounded check does not identify every visible item in the screenshot or every member of Andromeda's wider satellite system.

Supporting OpenNGC records distinguish NGC 0206 (`*Ass`, a stellar association) from NGC 0205/M110, NGC 0221/M32 and NGC 0224/M31 (`G`). In the unified model, genuine dwarf galaxies remain in the galaxy population; star clusters, associations and H II regions become separately typed, host-linked context where the association is established. Multiple observations remain attached to their object. Background galaxies remain background galaxies even if they project close to Andromeda. Unknown associations stay unknown.

## Implementation sequence and acceptance checks

1. Publish explicit object links, type/placement eligibility and distance-choice provenance from the existing local data. Keep original files unchanged.
2. Add the combined catalogue-centre view, source checkboxes and region/nearest/named-target navigation. Make this the normal galaxy overview.
3. Add the coarse-to-fine spatial index, bounded visible-object requests, and lazy detail on that same map. Retain the gallery and detailed inspection workflow.
4. Verify identity/count conservation, source removal including distance fallbacks, uncertainty handling, and actual-data structure slices before interpreting apparent features scientifically.

Measure time to the **first useful map**, time to the **first requested nearby detail**, native frame intervals during cold leaf/model preparation, and memory/I/O with source toggles and zoom transitions. A reasonable initial performance target is a useful warm coarse view within one second and p95 interaction below 16.7ms on this machine; these are targets until the integrated prototype is measured. Cold-storage latency must be reported separately. Tests must assert that an overview visit does not queue every downloaded image, that source masks preserve exact object counts, and that no image/model replaces an object's native identity or changes its position merely because detail increased.

The previously passing 200,000-shape and cold-photo tests remain useful regression cases. They are not a performance certification for a future 25-million-record combined map.

## Reproduce the completed read-only audit

```sh
.venv/bin/python scripts/review_unified_galaxy_map.py \
  --output datasets/galaxy-data-review/unified-view
```

Outputs: [inventory and distance-method counts](../datasets/galaxy-data-review/unified-view/inventory.json), [M31 source records](../datasets/galaxy-data-review/unified-view/m31-neighbourhood.json), [supporting object classifications](../datasets/galaxy-data-review/unified-view/m31-supporting-classifications.json), [native region reference galaxies](../datasets/galaxy-data-review/unified-view/region-reference-galaxies.json), [count arrays](../datasets/galaxy-data-review/unified-view/observed-count-slices.npz), and the observed-structure figure above. The observed read times vary substantially with filesystem cache warmth and are not application-startup measurements.
