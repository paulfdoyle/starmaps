# Galaxy scale comparison

The integrated Galaxy view now opens with the full enabled catalogue and the
Milky Way, Andromeda/M31, LMC and SMC as anchors. See the
[restored galaxy overview](galaxy_overview.md) for nearby detail and plane-height
guides. Switch **Show the full galaxy catalogue** off in Layers to isolate the
four-galaxy comparison described here.
All centres stay at their adopted catalogue coordinates; physical dimensions
are retained. The starting camera shares an oblique view of the existing Milky
Way plane and literature-constrained Andromeda disc. It changes no coordinates.

## Try it

Open `~/Applications/Starmaps.app` and choose Galaxy view if necessary.

- **Local Group / Andromeda:** 2.2 Mpc across at the focus plane. Rotate around
  the Milky Way and see the separation between the two large galaxies.
- **Milky Way & Clouds:** 240 kpc across, showing the closer companions at a
  useful scale. This is a camera approach in the same coordinate system.
- **Click a galaxy or its name:** approach its centre, refine the point model
  and open its original photograph and basic facts. Drag to orbit. The Sun is
  marked when inspecting the Milky Way.
- **Back to …**, or scroll out through the parent threshold: restore the saved
  view, including its rotation. Wheel/drag input interrupts an active flight.
- **Information** or the panel close button: show/hide information while keeping
  the selected identity and camera focus. The drawer animates instead of
  appearing in one frame.
- **Find a galaxy…**, Command/Ctrl+F or `/`: search names, supplied aliases and
  PGC numbers. Other named galaxies remain searchable; a chosen object can be
  inspected even while the comparison presentation is active.
- **Reference grid:** on by default, with signed axis offsets and an always-visible
  spacing key in pc/kpc/Mpc/Gpc plus light-years. Spacing and the focus-plane
  scale bar adjust as you zoom. The plane passes through the current orbit
  centre and remains aligned to the selected Galactic/Supergalactic frame.
- **Layers:** add names, centre-to-centre distance guides, size guides or the
  surrounding galaxy catalogue, or hide the reference grid. Grid visibility is
  a session preference: entering another galaxy, Back, Home and wheel-out keep
  your latest on/off choice rather than restoring an older bookmark's choice.
  New sessions start with the grid on. Additional source,
  scientific and structure controls remain inside this menu. Those wider views
  retain the existing guide/motion/data work.

The optional isolated comparison hides the dense catalogue presentation, not its stored
records. The Layers menu identifies this as a four-galaxy comparison rather than
claiming a complete neighbourhood census. Optional guides do not alter sources,
positions, sizes, camera pose or the scientific sample. At close zoom a displayed
physical width is measured at the focus plane; perspective makes apparent sizes
depend on depth.

## Rendering and evidence

The comparison draws photo-coloured points, with no photographic surface laid
across the galaxy in the 3D scene. Sample budgets rise with projected size up to
65,536 points per detailed external galaxy, within the 240,000 external-light
frame budget. The Milky Way uses a progressively displayed prefix of its
existing 100,000-point whole-galaxy estimate. Its Galactic orientation, adopted
30 kpc luminous diameter and Sun offset are preserved.

M31 keeps the existing literature-constrained disc orientation and illustrative
thickness. The Clouds retain their source RGB and photo-constrained light
footprint; comparison-only, deterministic line-of-sight scatter gives them
illustrative thickness. Its Gaussian widths are 0.07 (LMC) and 0.14 (SMC) of the
native model radius, truncated at 2.5 standard deviations. These are rendering
parameters, not inferred measurements, member-star positions, kinematics or a
claim to reconstruct the Clouds' true structure. Source point assets are not
modified. Actual stellar-distance tracers remain a separate optional layer.

There is no face-on external photograph of our own Milky Way. Its point model
remains explicitly illustrative; the external galaxies retain actual source
photographs in their information panels. All models are visual light estimates,
not a flux-calibrated simulation or identified star census.

Observer distances in the inspector are from the Sun. Distance-guide lines are
separations from the Milky Way centre, calculated from the adopted native
coordinates. These nearby comparisons must not be generalized into cosmological
pair-separation claims for the mixed-distance full catalogue.

## Verification

```sh
cargo test --locked --offline -p starmaps-app --bin starmaps-app -- --test-threads=2
cargo test --locked --offline -p starmaps-app --bin starmaps-app four_galaxy_comparison_offscreen -- --ignored --nocapture
```

The second command uses the actual prepared catalogue and local source images
with the production egui/Metal renderer, without opening a native window. It
captures the comparison, optional guides, M31 approach and rotation, exact
return, MW/Cloud neighbourhood, both Clouds and the Milky Way close-up.
Assertions cover retained centres, unity size boost, no scene photo surfaces,
resolved native details, original photo availability and exact parent camera
restoration. They also check default grid visibility through all ten stages and
finer spacing on approach. Unit checks cover nested Back and wheel-out after
changing the grid setting, parsec-to-gigaparsec labels, and scale-bar agreement
with the actual focus-plane camera projection at several zooms and window shapes.
It is a functional/visual regression, not a usability study.

Evidence: [verification JSON](../datasets/performance/galaxy-comparison/verification.json),
[comparison](../datasets/performance/galaxy-comparison/comparison.png),
[distance layer](../datasets/performance/galaxy-comparison/comparison-distances.png),
[Andromeda](../datasets/performance/galaxy-comparison/andromeda.png),
[nearby system](../datasets/performance/galaxy-comparison/milky-way-clouds.png).
