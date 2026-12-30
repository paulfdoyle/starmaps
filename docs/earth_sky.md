# Earth sky: Dublin, live time, constellations and planets

**Earth sky** now opens from an observing site on Earth's surface. The configured
default is Dublin city centre, latitude **53.3498°**, longitude **−6.2603°**, with
height 0 m. It uses today's actual time by default. The native app does not read
the Mac's location or infer a home address.

## Controls

- **Sky time → Play / Pause** starts or freezes the observing clock. Fixed dates
  start paused, with a default playback speed of **60×** (one simulated minute
  per real second). The camera stays fixed relative to the ground so the sky
  visibly rises, rotates and sets. Stars and constellation strokes move together.
- The speed menu offers **1×, 60×, 300× and 600×**, plus negative values to rewind.
  Changing speed, pausing and resuming preserve the current simulated instant.
- **−/+1 min**, **−/+1 h** and **−/+1 day** step the clock and pause playback.
  UTC entry and **Apply UTC** choose a specific date and pause. The current UTC
  and corresponding Mac local time are always displayed separately from the input.
- **Today 21:00 local** selects this evening. **Now** returns to the actual
  current instant at real-time speed. On this workstation local time uses
  Europe/Dublin, including daylight saving. The supported date range is
  1900–2100; playback stops at either boundary.
- Latitude, longitude and height can be edited. Apply observer location to
  recompute the topocentric sky.
- Drag to look; scroll changes the field of view. N/E/S/W and the altitude
  control use the local horizon. H faces south, 20° above the horizon.
- The ground hides the below-horizon sky. When looking high enough that the
  horizon is outside the field, an Earth observer badge stays at the bottom;
  the physical horizon is not artificially moved into view.

The sky is a diagram: stars remain shown during daylight for orientation. The
Sun-above-horizon indicator makes that explicit. Source star colours are not
changed to simulate daylight.

## Gaia faint-star Milky Way

The **Gaia faint-star Milky Way** checkbox adds the combined observed light of
Gaia sources fainter than G=6.5. **Sky exposure** changes its display exposure.
The original bright-star glyphs and their click targets remain above this image.
This works with the bright-star, Hipparcos and Gaia bright / nearby sources;
switching catalogue changes the selectable stars, not the underlying Gaia sky.
The background follows the same observer, time and horizon as the stars, including
tracking and time playback. It is also available in the inertial sky comparison.

The angular layer does not require parallaxes, AP-table matches, stellar
classification, or 3D positions. It is derived from the already downloaded full
main-source archive. It accumulates observed G flux, retaining the effects of
dust rather than filling dark lanes. Colour and exposure are illustrative;
daylight, Moon glare, extinction in Earth's atmosphere and light pollution are
not simulated. The angular texture has finite resolution and does not resolve
individual faint stars when zoomed deeply. Bright-star selections use different
native bands: the background's G=6.5 split is exact for Gaia G, not an exact
crossmatch to the V-selected legacy/Hipparcos lists.

Use `--no-milky-way` for the previous bright-star-only comparison, or
`--milky-way-exposure 0.65` for a reproducible exposure. The source builder,
quality accounting and diagnostic view are documented in
[Gaia light and distance diagnostics](gaia_faint_sky_and_diagnostics.md).

## Track a star or constellation

In **Earth observer → Sky tracking**, choose **Track Orion** (or the current
selected target). Centre another figure in the constellation list, or click a
star / select a named star such as Betelgeuse in the catalogue search, then use
its **Track …** button. Tracking captures that target until stopped or replaced;
merely selecting something else does not silently change the target.

The target's apparent direction is recomputed for the observing site and
simulated time every frame. This works during forward/reverse playback, paused
time, date stepping and observer changes. The view stays level with the local
horizon, allowing the constellation to rotate naturally around its fixed centre.
Zoom keeps tracking. Dragging, arrow keys, compass/altitude controls, **Face
south / H**, another centre command or **Stop tracking** release the camera.
The observer badge names the tracked target even when controls are hidden.

The geometric horizon still applies: tracking a target below it centres the
hidden direction and displays a notice in the tracking controls. Turn ground off
or choose another time to see it; tracking never moves an invisible star above
the horizon. Original catalogues and stellar colours are unchanged.

For a repeatable tracked view:

```sh
target/release/starmaps-app --view sky --sky-pattern ori --constellations ori \
  --sky-utc 2026-12-26T21:00:00Z --sky-rate 60 --sky-track
```

`--object-id Betelgeuse --sky-track` tracks the individual star instead. Use
`scripts/verify_sky_tracking.py` for fixed-time and playback GPU checks with
independent Astropy pointing references; artifacts are written beneath
`datasets/earth-sky/verification/tracking/`. Native unit tests also cover tracking
through forward/reverse time changes, manual release and below-horizon targets.

## All or selected constellations

**Sky patterns & catalogue objects → Constellation figures** offers **All 88**,
**None**, a name filter, individual checkboxes, **Centre**, and **Only**. Any
subset can be selected. Constellation names are independently optional. All 88
are selected initially; only portions above the observer's horizon and inside
the camera field are visible. A below-horizon centre request displays a notice
rather than changing the time silently.

The supplied `constellationship.fab` provides the traditional stick figures for
88 constellations; the existing Big Dipper remains an additional selectable
asterism. These are figures, not IAU boundary polygons. The published graph has
746 distinct Hipparcos anchors. The original catalogue and line file are
unchanged. Self-edges and repeated edges are normalized only in the derived data.

Overlay strokes leave space at star centres. Existing catalogue star glyphs
retain their colours and brightness. An absent anchor is supplemented using the
same native Hipparcos spectral/B−V palette as the catalogue renderer, replacing
the old uniform yellow anchor dots. Sky overlays are independent of 3D distance
acceptance; the existing reviewed/uncertain distinction still applies in 3D.

Angular edges are sampled so horizon and near-plane gaps do not join unrelated
screen fragments. Large figures can use fields up to 160°; the projection remains
perspective rather than an all-sky fisheye.

## Solar System layer

**Sun, Moon & Solar System planets** adds the Sun, Moon, Mercury, Venus, Mars,
Jupiter, Saturn, Uranus and Neptune at the selected observer/time. Earth is the
observer/ground, not another point in its own sky. Above-horizon body buttons
centre the view; below-horizon buttons explain why the body is unavailable.
Click a body marker for its current azimuth, altitude and distance. Markers have
schematic screen sizes and illustrative colours, not calibrated angular disks.

This is separate from the existing confirmed **exoplanet** host-system layer.
The old 3D Solar System inspection workflow and its simulation controls remain
available in Galaxies mode.

The offline snapshot worker uses Astropy's **builtin** ephemeris and a WGS84
EarthLocation. Body positions include the observing location and light travel
time. It uses the installed Earth-orientation tables and does not download
ephemeris kernels or IERS updates. See [Astropy's Solar System documentation](https://docs.astropy.org/en/stable/coordinates/solarsystem.html)
and [get_body](https://docs.astropy.org/en/stable/api/astropy.coordinates.get_body.html).

For native star directions, ERFA supplies the astrometric context. The Rust
renderer applies solar light deflection, observer aberration, precession/nutation
and the local horizon rotation. Earth rotation advances continuously; the worker
refreshes the context and body positions after each simulated minute, with at
most two worker requests per real second and only one in flight. Snapshot arrival
does not reset the clock. Earth rotation stays continuous between snapshots;
planet/Moon orbital and parallax changes update asynchronously on each completed
snapshot, so accelerated playback is illustrative rather than precision event
timing. A failed ephemeris refresh pauses playback and displays the error. Atmospheric
refraction and terrain are not modelled. Stellar coordinates retain their native
epochs; this change does not invent proper motions or propagate them to today,
and does not add individual stellar annual-parallax corrections. Planet/Moon
positions are topocentric. The vector formulation is adapted from ERFA,
[solar deflection](https://github.com/liberfa/erfa/blob/master/src/ldsun.c) and
[aberration](https://github.com/liberfa/erfa/blob/master/src/ab.c), with its
[licence retained locally](third_party/ERFA-LICENSE.txt).

## Build, publish and verify

```sh
.venv/bin/python scripts/build_sky_layers.py
cargo build --release -p starmaps-app --bin starmaps-app
target/release/starmaps-app --view sky --constellations all
target/release/starmaps-app --view sky --constellations ori,uma \
  --sky-pattern ori --sky-utc 2026-12-26T21:00:00

.venv/bin/python scripts/test_earth_sky.py
.venv/bin/python scripts/test_sky_layers.py
cargo test --release -p starmaps-app earth_sky --lib
cargo test --release -p starmaps-app sky_time --lib
cargo test --release -p starmaps-app --bin starmaps-app
.venv/bin/python scripts/verify_earth_sky.py
```

The fixed UTC example is a reproducible test case, not the live default.
`--sky-latitude`, `--sky-longitude`, `--sky-azimuth`, `--sky-altitude` and
`--sky-utc` support repeatable views. Add `--sky-rate 60` to start playback
at one simulated minute per real second; `--sky-rate -600` rewinds at ten minutes
per second, and `--sky-rate 0` starts paused. `--inertial-sky` retains the old catalogue
reference projection for comparison. `--no-constellation-names` is useful when
comparing star pixels without text occlusion.

The observer worker lives in `src/starmaps/earth_sky.py` and is launched by
`scripts/earth_sky_ephemeris.py`. Its small local snapshot is stored in
`datasets/earth-sky/current.json`. Failed calculations retain the last valid
frame and expose an error; explicit time/location jumps hide the old frame while
calculating the new sky; queued time/location changes replace stale requests.
The original multi-billion-row star catalogue, exoplanet input and HECATE inputs
are read-only. No large native catalogue is duplicated or newly downloaded.

Verification artifacts live in `datasets/earth-sky/verification`. They include
independent Astropy reference vectors, topocentric Moon/site checks, real GPU
day/night captures, all/none/subset selection, the horizon and planet layers, and
a comparison of actual star-core pixels with the overlay off/on. Loading figures
is a small extension of the existing display product; ephemeris work is outside
the render thread. Performance depends on active catalogue/layers and viewport.

The clock's unit tests cover pause/resume, forward/reverse speed changes, midnight
rollover, invalid dates and the date limits. Native observer tests verify that
worker responses preserve the simulated instant and failures pause playback.
`scripts/verify_sky_time.py` captures paused, forward and reverse native views,
checks star/overlay movement against the same observer at fixed times, and writes
its report under `datasets/earth-sky/verification/time/`.
