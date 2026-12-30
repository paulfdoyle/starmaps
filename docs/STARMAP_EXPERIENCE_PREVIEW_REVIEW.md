# StarMap — Four native UI previews for review

**Date:** 2026-12-29.  
**Status:** Static design-review renders, using native Rust egui + wgpu/Metal. The proposed controls and workflows are not installed or integrated into the production UI.  
**Plan:** [Visual exploration, learning and scientific depth](STARMAP_EXPERIENCE_DELIVERY_PLAN.md).

These are rendered client areas, without operating-system window decorations.
No native window was created and the installed Starmaps app was not launched,
controlled, replaced or installed. The review harness is compiled only in tests.
It uses the existing 3D galaxy renderers and locally held observations/data;
there is no HTML frontend or generated replacement astronomy artwork.

## 1. Home — start with the place, not the controls

![Home — native UI review](../datasets/ui-previews/galaxy-experience-2026-12-29/01-home.png)

The Milky Way and Clouds lead the scene. Home, Find, Places and Layers are the
available action groups; Back is inactive at the starting view. The focus and
view width remain visible, with one suggested destination: Local Group.

The Milky Way is the existing illustrative structural volume, not an external
photograph or a complete measured star census. The Clouds use existing
photo-coloured 3D light models. Their catalogue centres and relative sizes are
preserved. The camera-only Home framing is 190 kpc across the focus plane.
Labels are limited to the three objects and do not cross.

**Review focus:** whether this gives the galaxies enough prominence, whether
the sense of space is convincing, and whether the route to a wider view is clear.
Distance lines, grids, region bubbles, scientific tables and an open Guide
are absent from the default scene.

## 2. Andromeda — explain a little, then offer depth

![Andromeda close-up — native UI review](../datasets/ui-previews/galaxy-experience-2026-12-29/02-andromeda.png)

One contextual Information drawer offers a short description, three basic facts,
the actual source-photo preview, optional learning and Data/sources. The drawer
does not begin with identifiers, processing notes or a measurement table. The
back destination is Local Group; closing Information is a separate action.

The left scene is the existing photo-coloured point-light 3D estimate, rotated
slightly from the photographic direction. The right image is the attributed
source-preview asset, preserving its RGB; it is not the orbitable galaxy. The
distance, morphology and disc size come from the existing prepared M31 record.
Disc size describes that record's visible-light extent, not the full halo.

**Review focus:** whether the amount of explanation is right, whether the photo
and 3D scene have clear roles, and whether the larger scene stays dominant.
The learning link represents the short optional discovery in E3, not an already
implemented lesson runtime.

## 3. Great Attractor — show the pattern

![Great Attractor — native UI review](../datasets/ui-previews/galaxy-experience-2026-12-29/03-great-attractor.png)

The wide scene uses readable bright markers, a short description and an optional
learning entry. Dataset names and measurement controls stay out of this view.
The selected region's extent is stated; apparent gaps receive one concise
coverage explanation rather than a permanent scientific overlay.

This is the union of the existing HECATE/NED-LVS/GLADE+ controlled-comparison
snapshot: **4,198 linked entries in a 32 Mpc-radius region**. The map uses the
previously prepared shared position for established matches. It is not a new
common-cosmology solution, completeness-corrected density map or certified
distinct-galaxy census. Conservative matching may leave duplicates. No
connecting filaments or group memberships have been invented.

The radius is approximately 104 million light-years; the full viewport spans
approximately 523 million light-years at the focus plane. Region selection and
camera width are different quantities. Markers indicate locations, not the
physical extent of these distant galaxies.

**Review focus:** whether the concentrations are easy to see and the amount of
context feels helpful. A production Places action must disclose any deliberate
population cut and preserve the user's explicit data settings.

## 4. Optional Data — keep the map, reveal the evidence

![Optional Data — native UI review](../datasets/ui-previews/galaxy-experience-2026-12-29/04-data.png)

Opening Layers → Data reveals one drawer. Catalogue switches stay visible in
this task, followed by one clear comparison action. Deeper measurement/source
content remains collapsed. Each source count is its own region membership;
their sum is not the combined linked-entry count.

The Great Attractor camera, viewport, projection, scale, shared marker colour
and brightness transfer are identical to the preceding preview. The drawer
overlays the right side without reframing the map. All **806,180 checked pixels**
in the unobscured map area match exactly. The comparison action shown is a
proposal, not a finished production native blink workflow.

SGA contributes linked observations/shape detail, not an independent radial
distance catalogue. The three switches here therefore describe the three
distance-catalogue contributions. Image/SGA visibility and approach loading
remain presentation layers; an image should not be counted as another galaxy.

**Review focus:** whether this feels like a manageable optional next step, whether
the switch/count wording is clear, and whether advanced evidence is easy to
reach without crowding the default scene.

## Proposed walkthrough

1. Home → orbit → Explore Local Group.
2. Select Andromeda → approach → read the short card → close/reopen Information.
3. Back to Local Group → Places → Great Attractor.
4. Open Data → review the three contributions → compare coverage.
5. Close Data → continue in the same scene → Home.

Places will retain named galaxies/regions and the closest-1,000 option. Its
menu is closed in these four previews. There is no new compulsory mode chooser
or separate research application. These PNGs do not implement or prove that
walkthrough; it is the next native interaction slice after design review.

## Reproduce and inspect

From the repository root, with the existing catalogue cache and comparison
artifacts available locally:

```sh
cargo test --locked --offline -p starmaps-app --bin starmaps-app \
  native_experience_review_previews -- --ignored --nocapture
```

- [Review-only Rust renderer](../crates/starmaps-app/src/extragalactic_experience_previews.rs).
- [Render inputs, model checks and pixel-parity receipt](../datasets/ui-previews/galaxy-experience-2026-12-29/verification.json).
- [Existing shared-distance comparison provenance](../datasets/performance/unified-galaxies/region-previews/great-attractor-common-distance-input.json).

The ignored offscreen render check passed on Apple M5 Pro/Metal. It verifies
fixed Great Attractor map geometry/pixels, unchanged matched positions, loaded
nearby detail and zero flat photographic surfaces in the 3D scenes. It is not
a new orbit/zoom performance benchmark or native presentation/accessibility
certification. Static review size is 1600×1000 pixels; small-window, large-text,
keyboard and screen-reader interaction checks remain implementation gates.

The output directory contains generated previews and a verification receipt.
Canonical catalogues, image publications and the installed application are not
rewritten by this harness. Existing asset/cache readers can reuse or populate
their normal derived caches. Further implementation follows the experience
plan after review; no production UI changes are included here.
