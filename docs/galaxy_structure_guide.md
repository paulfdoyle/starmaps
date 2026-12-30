# Galaxy structure guide

**Guide** in the integrated Galaxy toolbar opens a draggable, collapsible, translucent explanation window. It starts enabled. Close the window or switch Guide off for an unobstructed view. **Follow view** selects a lesson using physical width, focus identity and named region; selecting a lesson manually pins it. **Region bubbles** independently controls translucent sphere surfaces, including when the Guide window is closed. Neither switch changes source selection, catalogue positions, galaxy colours, physical widths or image evidence.

Lessons cover the Milky Way neighbourhood, individual galaxy representations, Local Group, groups/clusters, supercluster environments, peculiar flows/attractors, cosmic web and observable-universe reference. The panel includes direct navigation to Local Group, Virgo, the existing Norma/Great Attractor bookmark and cosmic-web scale. These reuse the existing navigation and Back history.

The width is explicitly the width **at the focus plane**. With depth filtering disabled, the panel explains that more distant galaxies can project behind a local region. With a slice enabled, it shows the selected thickness. Reading this map explains catalogue dots versus model light, survey gaps, distance uncertainty and the existing depth control. A parsec is about 3.26 light-years; 1 Mpc is about 3.26 million light-years.

## Scientific basis and limits

- [NASA's large-scale structure overview](https://science.nasa.gov/universe/galaxies/large-scale-structures/) supplies background for the progression from galaxies to larger environments.
- [NASA's redshift explanation](https://science.nasa.gov/mission/webb/science-overview/science-explainers/spectroscopy-101-beyond-temperature-and-composition/) is linked from the motion lesson. The panel distinguishes expansion, peculiar radial motion and unavailable transverse motion. Its low-redshift equation explicitly requires a consistent reference frame and an independent distance for estimating peculiar motion.
- [The 2014 Laniakea paper](https://www.nature.com/articles/nature13674) is identified as the historical reconstructed-flow definition. Its boundaries are not drawn as if loaded from a reconstruction.
- [The 2026 Great Attractor reassessment](https://arxiv.org/abs/2601.08524) is additional reading: flow patterns and inferred convergence depend on modelling and scale. The overlay claims neither a single dominant sink nor a future common destination.
- [NASA's updated Andromeda discussion](https://science.nasa.gov/missions/hubble/apocalypse-when-hubble-casts-doubt-on-certainty-of-galactic-collision/) informs the Local Group example; the guide distinguishes line-of-sight approach from certainty of merger.

The panel’s small motion diagram remains a conceptual illustration. A separate [scientific velocity overlay](galaxy_velocity_overlay.md) now adds sourced HECATE radial measurements and CF4gp reconstructed flows, with reference frames and uncertainties. No accelerations, binding classifications or future orbits are generated. Attraction and recession are treated as different concepts, not mutually exclusive labels. Source images retain their RGB.

Transparent bubbles are **illustrative orientation guides**, not physical group edges, membership selections, virial radii, dark-matter maps or reconstructed flow basins. Their centres reuse the existing region bookmarks. Guide radii are explicitly display scopes. No galaxy is assigned to a group because it lies inside an outline. No empty survey patch is certified as a void, and no mesh or filament is manufactured between catalogue points.

The sourced motion layer is described in [Galaxy velocities and transparent regions](galaxy_velocity_overlay.md). A peculiar-velocity inference must not use a distance derived from the same redshift. Scientific group boundaries would require a sourced membership/halo catalogue, while a flow-basin layer needs its published reconstruction and conventions. Membership and flow-basin boundaries remain future data layers, not assumed properties of these bubbles.

## Verification

`datasets/performance/structure-guide/` contains the production egui/Metal eighteen-stage walkthrough, including Home, Local Group, Coma, universe reference, model/photo comparison, Great Attractor guide and the identical camera with the guide disabled. The last comparison requires identical target, camera matrix, source mask, scale, canvas and scene audit. Unit checks cover context selection, manual topic choice, no camera/filter mutation and zero asserted velocity arrows/membership boundaries. Source counts and original data inventories are checked separately in `verification.json`.

```sh
cargo test --release --locked --offline -p starmaps-app --bin starmaps-app
STARMAPS_GALAXY_HOME_EVIDENCE="$PWD/datasets/performance/structure-guide" cargo test --release --locked --offline -p starmaps-app --bin starmaps-app integrated_home_navigation_and_slices_offscreen -- --ignored --nocapture
```

The overlay uses a handful of static lessons and at most eight translucent region meshes. The separate scientific velocity cache loads on demand off-thread, with no flow solver or raw-catalogue scan on a render frame. The existing camera/data worker and all previous views remain intact.
