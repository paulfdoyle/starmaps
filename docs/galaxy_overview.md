# Nearby galaxies in the full overview

The integrated native Galaxy view again includes the enabled galaxy catalogue,
with native adopted centres and sizes. The four familiar galaxies remain
anchors, not a filter hiding the rest. No galaxy receives recognition enlargement
in the Local Group / nearby point-rendering view.

## Explore

- **Milky Way & Clouds** approaches our immediate surroundings.
- **Local Group / Andromeda** frames 2.2 Mpc across, orbiting the Milky Way.
- **Nearby galaxies** frames 12 Mpc across, retaining the physical point models,
  Galactic-aligned reference plane, and full catalogue presentation.
- Click a model or its displayed name to approach it; drag to orbit. Back and
  wheel-out restore the saved view. The labelled grid stays enabled by default
  and follows the current session's visibility choice.
- **Layers → Show the full galaxy catalogue** is on by default. Switch it off
  for the earlier isolated four-galaxy comparison.
- **Layers → Heights above / below the grid plane** and **Height distance labels**
  control the new grounding annotations. Real source photographs remain in
  Information, where available.

The local spatial query, image metadata and point rendering are bounded; this
does not draw every stored record as an individual detailed galaxy. Overview
markers are a sample at original catalogue positions. Subpixel objects remain
markers; available source-coloured models refine as they become resolvable.
Missing photographs are not replaced with invented source images or morphology.

## Nearby detail and context

The full catalogue's distant centre markers are subdued by distance from the
camera focus, with a nonzero opacity floor. This is a visual hierarchy, not a
change to source admission, counts, coordinates, distances or physical size.
Nearby galaxies within 5 Mpc of the Sun receive higher image/model priority;
selected objects always take priority, even when distant. The metadata cohort
retains its existing orbit-continuity protection and bounded cache.

The 240,000 external-light frame budget reserves only a small baseline for
background models, leaving room for up to 65,536 samples in a selected galaxy.
This avoids thousands of small background models starving the close-up. The
Milky Way retains its separate existing point model. Full-resolution photograph
requests remain bounded; small distant sources need not load before navigation
or the selected photograph can complete.

## Readable labels and gradual detail

Galaxy names, grid-axis ticks, numeric plane heights and optional distance/size
captions share one screen-space
placement pass. The selected galaxy and familiar neighbours have first priority.
Labels try alternate positions with a five-logical-pixel separation and remain
inside the canvas, clear of the scale key and named galaxy footprints. Leaders
connect displaced names to their original centres. Heights try both sides and
several points along their own stem; when no position fits, the numeric label is
omitted while the stem and Information measurement remain available. Clickable
name bounds follow the actual displayed text.

Small nearby named galaxies have an open diamond location cue when their
projected radius is below five logical pixels. This is a fixed screen annotation,
explained in the grid key, not an enlarged galaxy or its physical outline. Their
source-coloured point models retain unity size boost. Available light samples
increase continuously with projected diameter, from cheap tiny previews through
4,096 at 16 pixels, 16,384 at 48 pixels and up to 65,536 at 240 pixels. Eight
resolved-image detail requests can receive priority per frame, under the same
240,000-point total; the selected object remains first. Original RGB, world
positions, photographic registration and documented depth assumptions are kept.

## Stable label motion and selection

Labels retain their chosen placement using stable object identities, rather than
choosing a fresh side every frame. Galaxy names follow the projected centre and
changing physical footprint directly. Only a relocation around the galaxy is
smoothed, with a 160 ms response and 420 logical-pixel/second bound. This avoids
introducing camera lag or letting a zooming galaxy overtake its own label.
Height-label identities use the catalogue record and plane, so changing numeric
text does not restart placement. Grid ticks use the physical axis offset, plane and orbit context; they keep
their identity as the local orbit centre moves during a flight. A new zoom
spacing introduces new ticks with a short fade.

When another label approaches, the placement pass tries to relocate before the
text touches. A clear path allows a glide; an obstructed path fades out before
relocation and fades back in, instead of sliding across other text. Animated
bounds and destinations participate in the shared collision check. Hit regions
follow the displayed, animated name. Motion requests repaint only until settled.
Setting egui's animation time to zero uses immediate, collision-free placement.
Presentation history is limited to 512 tracks, expiring after 30 seconds; it does
not change galaxy positions, source caches or saved camera history.

The selected galaxy has a warm highlighted name, matching leader and thin corner
brackets around its projected location. The brackets are selection annotations,
not physical halo boundaries. They remain visible during approach and rotation;
a screen-edge arrow points to an offscreen selection. The cue uses the saved
selected record while local metadata refine. The selected name remains visible
with ordinary names disabled. Returning to an unselected overview clears the
selection cue. The photograph and rendered light colours are unchanged.

## Heights and the reference plane

In the overview the grid is anchored at the Milky Way centre, aligned to the
selected Galactic or Supergalactic axes. Panning does not move this origin.
For a galaxy centre `p`, plane origin `o` and unit normal `n`, its signed height is
`dot(p - o, n)` and its annotation foot is `p - height * n`. Only the annotation
is projected: the galaxy remains at `p`.

Solid teal stems indicate positive heights; dashed muted amber stems indicate
negative heights. Small rings mark the feet on the plane. Numeric labels give
the perpendicular distance, not the distance from the Sun, a galaxy's diameter,
its internal thickness or an orbit. Sign follows the positive normal of the
named reference frame. The grid key explains the line convention.

For readability, stems prioritise the familiar anchors and nearby named galaxies
or loaded models in the local volume (following view width, capped at 12 Mpc),
with at most 32 visible, spaced annotations and ten numeric
labels. Very small crowded objects retain their galaxy markers. Select any
placed galaxy for its height in Information, including those without a visible
stem. Guide labels can be switched off independently of guide lines. Both choices
remain in effect through Back, like grid visibility.

During a close-up the grid is local to the orbit centre, explicitly labelled as
local. Overview height stems are hidden while approaching or inspecting; the
information panel still reports the selected galaxy's height relative to the
stable Milky Way-centred plane. Returning restores the overview reference.
This avoids treating a plane through the selected galaxy as evidence that its
height relative to the Milky Way is zero.

Heights inherit the native catalogue positions and distance uncertainties. They
are geometric annotations, not measured galaxy shapes, group membership, true
motions or cosmological separation estimates. Existing source/quality controls
and coordinate-convention limitations remain in Advanced data.

## Verification

```sh
cargo test --locked --offline -p starmaps-app --bin starmaps-app -- --test-threads=2
cargo test --locked --offline -p starmaps-app --bin starmaps-app nearby_catalogue_overview_offscreen -- --ignored --nocapture
# Faster repeat of the temporal portion after the complete catalogue review:
cargo test --locked --offline -p starmaps-app --bin starmaps-app galaxy_label_motion_offscreen -- --ignored --nocapture
```

The production egui/Metal walkthrough uses actual local catalogue/image data,
without opening a native window. It covers fourteen scenes: overview, guides,
Andromeda/Cloud approaches and rotations, exact return, the nearby-galaxy view,
M33 inspection, return and another overview angle. It checks native size boosts,
unchanged centres, persistent grid, perpendicular feet on the reference plane,
nearby guide priority, protected selected point detail, and pairwise non-overlap
of every displayed galaxy name, axis tick and numeric height across the journey.
A further 144 production frames exercise overview rotation, approach, selected
rotation with ordinary names disabled and exact return. These check selection
continuity, every-frame label collisions and bounded relative relocation.

Evidence is written to `datasets/performance/galaxy-overview/`, including
`verification.json`, `comparison.png`, `nearby-galaxies.png` and `triangulum.png`.
Temporal evidence is in `label-motion-verification.json`,
`selection-approach.png` and `selection-names-off.png`.
Unit regressions additionally check signed plane projection, stable reference
origin, pc/Mpc nearby prioritisation, selected-detail budget headroom, continuous
point refinement and crowded annotation layouts at 640×480, 1280×800 and
1600×1000 logical pixels.
