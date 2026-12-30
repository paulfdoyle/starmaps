# One Starmaps application

Open **[Starmaps.app](/Users/paul/Applications/Starmaps.app)** in your user
Applications folder. A fresh, normal launch opens **Milky Way Home**, the integrated
galaxy scene with the Magellanic Clouds. It starts with subdued photographic/model light and an independent reference grid; **Accuracy & estimates** reveals the scientific overlay. Advanced options remain in menus. No command-line options are needed:

```sh
open "$HOME/Applications/Starmaps.app"
```

The Bright star catalogue remains available under **Views → 3D star map**; its
internal ID is still `legacy`. Explicit development commands retain their existing
startup behaviour, including `--mode stars`, `--view sky` and named catalogues.
Clicking the Dock icon while Starmaps is already running brings back the current
view rather than resetting an ongoing exploration.

The **Views** menu is available in every main renderer:

- **Milky Way Home · galaxies:** the integrated galaxy scene, focus/Back/Home,
  zoom landmarks, independently selectable distance tracers, photographs and structure slices.
- **Earth sky:** the Earth observer, Dublin location, all constellations,
  confirmed exoplanet layer, Solar System planets, time playback and tracking.
- **3D star map:** Bright star catalogue / Hipparcos / Gaia stars and the existing catalogue layers.
- **Milky Way · Gaia:** Gaia galaxy samples, selections, structure analysis and overlays.
- **Gaia · all-source diagnostics:** the separate best-effort hybrid image and
  native/parallax/prior comparisons over every acquired main-source record.
- **Galaxy catalogues:** the existing native NED, HECATE and GLADE controls,
  distance and sky views, quality filters and source measurements.
- **Illustrated galaxy atlas / Solar System:** illustrated galaxies and the existing
  Milky Way → Sun → star → planetary system → planet/moon/spacecraft inspection.
- **Galaxy photographs:** the complete verified downloaded-image browser.
- **Spacecraft & landers** and **Science-fiction books / universes** retain their dedicated views.
- **Mars · full rover journeys & driving sites:** embedded full routes for all
  four rovers, with separate route/local-site buttons, photographs and sky.
  Missing stereo is shown as a sharp orbital route map.
- **Mars · landing-site driving lab (50 m):** the original native suspension,
  steering and soil demo. Its toolbar also links to the full journeys.

The existing buttons, F1–F5 keys, catalogue filters, image references, inspection
controls and developer command-line options remain available. Returning between
the stellar and galaxy renderers reuses their independent state. Switching to
Earth sky from a Gaia galaxy sample returns to the bright-star catalogue, since
that galaxy sample is a 3D distance view. An explicit atlas selection returns its
renderer to the map rather than leaving it in the photo tab.

All three stellar catalogues restrict individually selectable sky stars to native apparent
magnitude ≤6.5 (V for the bright-star catalogue and Hipparcos, G for Gaia, with
labelled V supplements). **Gaia faint-star Milky Way** adds observed G>6.5 light
behind those stars, independently of their 3D distance eligibility. It is enabled
initially and has its own visibility/exposure controls. Its sky directions follow
the observer, time, camera and horizon.

**Views → Gaia · all-source diagnostics** opens a separate experimental image
viewer over every acquired main-source record. Compare native model distances,
inverse parallaxes, and two explicitly labelled parallax/prior reconstructions,
including separate supported, uncertain, fallback and stellar-probability images.
See [faint sky and distance diagnostics](gaia_faint_sky_and_diagnostics.md) for
methods, controls and reproducible verification.

## Install or update (development)

From the repository root:

```sh
python3 scripts/install_macos_app.py
```

This builds the release executable with the locked, offline Cargo dependencies,
packages it as a native Mach-O app and signs it locally, verifies the package,
then installs it at `~/Applications/Starmaps.app`. `--skip-build` installs an
already-built release; `--dry-run` prints the plan without changing anything.
After rebuilding, run this installer again to update the same icon.

The installed app uses the repository's existing catalogues, caches, images,
SQLite databases and local Earth-sky Python environment. Keep the repository and
its external data storage in place. The installer copies the executable, not the
large datasets. It does not import, migrate, replace or delete catalogue data.

The old `target/release/Starmaps.app`, `Starmaps Galaxies.app` and
`Starmaps Galaxy Atlas.app` launcher bundles are removed after the new package
passes its checks. Complete ZIP backups are kept under
`~/Library/Application Support/Starmaps/retired-launchers/`; they are not indexed
as additional app icons. Their known bundle identifiers are checked before
removal. Launch Services unregisters the old bundle paths and registers the one
installed app. An installation receipt records paths and executable checksums in
`~/Library/Application Support/Starmaps/installation.json`.

The source/build executable remains `target/release/starmaps-app` for automated
verification and development commands. It is not another Finder app launcher.
Historical Python prototypes are retained as source, without additional app icons.

## Galaxy size and approach

The opening scene now restores the **full enabled galaxy catalogue**, with the
Milky Way, Andromeda and Magellanic Clouds as anchors and nearby galaxies
prioritised for detail. It uses native galaxy sizes and
catalogue positions, with no recognition enlargement. The Milky Way is the
default orbit centre. **Milky Way & Clouds** approaches the nearby system;
**Local Group / Andromeda** restores the wider comparison framing;
**Nearby galaxies** widens to 12 Mpc. Click a galaxy
or its label to approach it, drag to orbit, and scroll out or use the named
**Back to …** button to return to the saved view.

The **reference grid starts on**, with labelled coordinate offsets, a persistent
physical-spacing/light-year key and a scale bar at the focus plane. Labels and
spacing refine as you zoom. Visibility is a session preference: entering a
galaxy and returning by Back or wheel-out keeps your current on/off choice,
including when an older bookmark was made with a different choice.
**Layers** contains optional names, distances from the Milky Way centre, size
guides and surrounding catalogue, plus a toggle to hide the grid. Search is directly available through
**Find a galaxy…**, Command/Ctrl+F or `/`. **Information** toggles the photograph
and facts panel without clearing the selected galaxy. Approach/return takes
roughly 2.8–4 seconds and deliberate wheel/drag input interrupts it.

The comparison uses progressively refined point light models, including up to
65,536 photo-coloured samples per detailed external galaxy and the existing
100,000-point estimated Milky Way. Real source photographs remain in the side
panel. The Clouds' added thickness is an explicitly illustrative rendering
assumption; it is not measured member-star depth. The Andromeda disc retains
the existing literature-constrained orientation and modelled thickness.
See [comparison scene and verification](galaxy_comparison.md).
The [restored catalogue overview](galaxy_overview.md) adds signed height stems
to the Milky Way-centred plane. These annotations never flatten galaxy positions;
close-up information reports the height while the inspection grid remains local.

The following full-catalogue behaviour remains available under Layers:

The integrated galaxy overview uses catalogue physical radii and distances,
with an optional bounded recognition allowance for smaller photographic
portraits. Selection alone never enlarges a galaxy. Source photographs stay in
the information panel. Switch **Keep galaxy images recognisable** off under
**Layers → View & scientific options** for exact physical image sizes outside
the comparison, which always uses native sizes.

Normal Home, Local Group, Nearby Groups and individual-galaxy approaches now
leave **Depth / structure slice** off. Previously an automatic, camera-aligned
slab hid galaxies as the view rotated. Deliberate structure slices remain
available in Layers and at structure-scale landmarks, with a visible status
warning when they filter the scene. Back preserves the saved parent settings.

Image metadata is retained independently of the 40,000-point population sample,
up to the existing 2,048-record cache bound. Already visible image records are
protected from replacement; new admissions evict records outside the current
admitted image set first.
Zooming, panning or choosing another focus starts a fresh image cohort and
prioritises named galaxies in the new neighbourhood. Orbiting preserves its
visible cohort. This prevents distant Home records occupying the nearby-image
slots after a zoom-out. The old 192-record camera-depth ranking could make portraits disappear or turn
back into dots during an orbit. Image texture limits remain bounded; detailed
photo-point models now allow 65,536 samples within a 240,000-point frame budget.
Full photograph reads normally start
when an object resolves a 12-pixel footprint or is selected; smaller unprepared
objects retain catalogue markers. Previously cached images remain available.
The three external comparison anchors are prepared even when small, so the
first comparison need not wait for a close approach to load their photographs.
Navigation readiness waits for its selected object, while distant photographs
continue streaming independently. Strict all-image readiness remains available
for image-cache verification.

For source photographs with unknown depth, an exactly edge-on surface can
cover no raster pixels. A continuous blend restores the existing sampled light
as the photo becomes thinner than a pixel. These samples get a minimum visible
screen kernel at edge-on angles; no world-space depth, radius or colour is
invented. The small GPU footprint renderer uses the same sampling principle
and receives its recognition-scale constants from the CPU policy.

Verification: `cargo test --locked --offline -p starmaps-app --lib recognition_is_bounded`
and the offscreen actual-catalogue `integrated_home_navigation_and_slices_offscreen`
walkthrough. Its Local Group and Andromeda captures are in
`datasets/performance/galaxy-home-ui/`.

Rotation regressions (all read-only against catalogue/image sources):

```sh
cargo test --locked --offline -p starmaps-app --bin starmaps-app normal_galaxy_navigation_never_slices
cargo test --locked --offline -p starmaps-app --bin starmaps-app edge_on_photos_crossfade
cargo test --release --locked --offline -p starmaps-app --lib natural_image_records_stay_visible_through_a_full_orbit -- --ignored --nocapture
cargo test --release --locked --offline -p starmaps-app --lib zooming_from_home_reprioritizes_nearby_named_galaxy_images -- --ignored --nocapture
cargo test --locked --offline -p starmaps-app --bin starmaps-app real_portrait_survives_edge_on_rotation_and_zoom_offscreen -- --ignored --nocapture
cargo test --locked --offline -p starmaps-app --bin starmaps-app gpu_lod_geometry_visibility_and_200000_instances -- --ignored --nocapture
```

`datasets/performance/galaxy-rotation/catalogue-orbit.json` records 73 camera
orientations and the retained-image checks. `m81-render-orbit.json` records
actual GPU pixel readbacks through a full turn with zoom changes; the adjacent
M81 captures include exactly 90° and 270°. The readback excludes captions and
credits, so a draw-call count cannot disguise a vanished galaxy.
