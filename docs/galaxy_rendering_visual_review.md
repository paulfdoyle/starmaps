# Galaxy rendering: visual references and continuity review

## Finding

The current overview still treats a galaxy's recognisable appearance as optional detail. Increasing the number of photo-coloured points improves a settled close-up, but does not guarantee that the image persists during navigation. Fix continuity before adding another density or size adjustment.

This review inspected the current desktop renderer and official external examples. It did not change the renderer, install an app, alter catalogues, or reproduce the reported disappearance in a live recording. The mechanisms below are confirmed in code; their contribution to each observed disappearance still needs temporal instrumentation.

## Useful external examples

| Reference | Documented approach | Application to Starmaps |
| --- | --- | --- |
| [OpenSpace: Tully Galaxy Images](https://docs.openspaceproject.com/latest/content/universe/nearby-surveys/tully-galaxy-images/index.html) | Galaxy images at catalogue locations, with size and inclination where known; an optional image scale factor improves visibility over large distances. | Keep an image-bearing representation at a stable native centre. Make any visual enlargement explicit. |
| [Gaia Sky: volumetric Milky Way](https://gaiasky.space/news/2026/gaiasky_3.9.0/) | Replaces particle billboards with a ray-marched volume, separating emitted light and absorbing dust. Cropped grids and empty-space skipping reduce cost. | A continuous luminous body is a stronger long-term Milky Way representation than isolated small squares. It remains a structural model, not an external photograph or complete measurement. |
| [SpaceEngine: DSO model manual](https://spaceengine.org/manual/making-addons/creating-a-dso/) | Its historical 0.9.8.0 manual describes textured 3D sprites combined with disc textures. [Historical visual examples](https://spaceengine.org/news/blog190217/) include M31 and the Magellanic Clouds. | Use the combined appearance as a visual reference, while keeping inferred geometry separate from observations. The old manual is not evidence of its current implementation. |

OpenSpace's [normal-size example](https://docs.openspaceproject.com/latest/_images/images_virgo_cluster_normal.png) and [enlarged-image example](https://docs.openspaceproject.com/latest/_images/images_virgo_cluster_large.png) are especially relevant to the overview complaint. Its documentation explicitly notes that many displayed images are reused morphological templates, with actual object images for selected nearby galaxies. Starmaps should use its own verified object photographs and identify any illustrative substitute. OpenSpace also documents adjusted catalogue positions; that is separate from the visual technique and is not proposed here.

Gaia Sky also documents [distance fade ranges](https://docs.gaiasky.space/master/Datasets.html), a useful reference for gradual representation changes. Its [3.9.1 notes](https://gaiasky.space/news/2026/gaiasky_3.9.1/) describe lower-resolution volume buffers and fixes for asynchronous texture readiness. These are performance and asset-lifecycle references, not proof that the same implementation will meet Starmaps' budget.

## Confirmed continuity risks in the desktop code

- `extragalactic_unified_ui.rs`: the integrated view admits at most 12 image candidates, with an abrupt projected-size threshold of 3 pixels. Other eligible galaxies can revert to catalogue marks. Admission depends on the current resolved scene, not a persistent image-visible set.
- `galaxy_images_volume.rs`: only four candidates receive dense detail. Ranking is recomputed each frame. When an unselected model leaves that set, its cached point array is immediately truncated to 1,536 samples. Re-entry can require rebuilding detail. There is no overlap range or delayed demotion at this boundary.
- `extragalactic_model.rs`: detail changes abruptly at projected diameters of 14, 32, 64, 128 and 256 pixels. Counts jump from 96 through 384, 1,536, 6,144 and 24,576 to 100,000. A denser model still draws a point-based representation; it does not supply a persistent photographic surface.
- `galaxy_images_ui.rs`: its local image-cache eviction chooses the least recently used entry without an explicit protected set of currently visible galaxies. Only the selected galaxy has the guard against an older sparse result replacing a denser result. These are potential churn paths under pressure, not a confirmed explanation of every missing image.
- `extragalactic_unified_ui.rs`: `ready()` checks scene and structure workers but does not include photo/model readiness. A Ready label therefore does not prove that the visual assets have settled.
- `cache_budget.rs`: the shared global budget explicitly protects the active integrated scene and its image cache. The inspected policy does not support blaming whole-scene global eviction while that view is active.

## Recommended design and implementation order

1. **Stabilise visibility and loading.** Keep a stable set of visible image identities independent of stochastic catalogue-point sampling. Reserve a coarse representation before scheduling detail. Hold the last complete representation until a replacement is ready. Protect visible/selected assets from eviction; reject stale sparse results for all galaxies. Use different promotion and demotion thresholds and a short retention period to prevent repeated loading near a boundary.
2. **Preserve recognisable appearance.** Render a cached, filtered photo texture or image-bearing shape as the baseline, with soft edges and retained faint light. Blend toward detailed geometry over an overlapping distance range, preserving brightness rather than adding two equally bright copies. Higher particle counts can add detail, but must not be the only carrier of the outline. Cache GPU geometry and textures; camera changes should primarily update transforms.
3. **Use 3D according to evidence.** Keep the reviewed constrained disc geometry for M31/M33. Retain the Clouds' photographic light separately from measured stellar tracers; the tracer selection is not the whole galaxy. Consider a volume for the Milky Way after continuity is solved. For a photo-only object, retain the observed projection and label unconstrained depth; do not infer a long axis or manufacture generic spiral arms. Arbitrary-angle appearance cannot be uniquely recovered from one photo.

Keep native galaxy centres and distances unchanged. Retain the labelled visibility-enhancement option separately from physical size. At sufficiently large scales, distant galaxies genuinely become unresolved: transition smoothly to catalogue points rather than pretending that every object's structure can remain resolved. Preserve Home, Places, the reference grid, dataset isolation, evidence overlays, original images and every existing view.

## Acceptance evidence required before calling this fixed

- Record continuous slow and fast zooms in both directions, including repeated reversals around every detail boundary; orbit through the same range. Settled screenshots alone missed the reported problem.
- Track each visible galaxy's identity, projected extent, selected representation, draw count, load state, cache eviction and reason for any disappearance. Keep a last-complete representation during async work.
- Check Home, both Clouds, M31/M33, Local Group, a crowded field and a photo-only galaxy. Compare each available original photograph beside the model.
- Exercise cold loads, warm loads, cache pressure and source reconnection. Missing media must produce an explicit state without repeatedly blanking a previously loaded image.
- Measure native frame-time percentiles, resident memory and load latency during movement. Prior offscreen timings are not a substitute for native presentation performance.
- Verify unchanged catalogue counts, native coordinates, original files and all existing views. Distinguish measured tracers, constrained models, photo-only projections and illustrative Milky Way structure in the inspector and optional accuracy overlay.

The first delivery should demonstrate stable existing galaxies through these transitions. The second should demonstrate a recognisable photographic baseline. A volumetric Milky Way is a later rendering improvement, not a prerequisite for fixing the current popping.

## Implementation follow-up

The first two priorities above have now been implemented in the integrated Galaxy view. See [Persistent photographic light and temporal continuity](galaxy_home_view.md#persistent-photographic-light-and-temporal-continuity) for the architecture, retained scientific distinctions, cache bounds and reproducible native-motion test. The Milky Way remains the existing labelled illustrative structure; a new volumetric Milky Way is still a later project.
