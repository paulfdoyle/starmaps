# Nearby stellar planetary systems

The illustrated **Galaxies** atlas includes the existing bounded Gaia sample's exactly linked NASA confirmed exoplanets. This is separate from the Gaia stellar renderer and the full galaxy-catalogue view. Open **Starmaps.app → Views → Galaxy atlas · detailed models**. The developer command `--catalogue galaxies --galaxies-catalogue illustrated` remains available.

Click the Sun, then a planet-hosting star. Stars with orbital-distance data initially open their **planetary system**, with the star and orbital paths at one physical scale. Click a planet's locator ring or list button for a smooth 2.5-second approach. Drag rotates around that planet. Scroll outward, or use Back, to restore the saved system camera; further outward scrolling returns through **Sun neighbourhood → Milky Way → the original galaxy overview**. **View stellar photosphere** opens the host as a sibling body view; its return restores the same system camera. Retargeting another planet preserves that system bookmark. Esc can reverse an unfinished approach.

The system starts paused at an **illustrative phase**, not today's measured sky configuration. **Play orbits · 1 day/s** advances a simulation clock using each catalogued period; eccentric motion solves Kepler's equation. Selecting a body pauses the clock, so the approach target and saved parent stay stable. Reset time restores the diagram's starting phase. Sources lacking a period remain stationary in the diagram.

## Data and limitations

`nearby-gaia.json` contains **596 planets** linked to the 23,702-source, 50 pc Gaia sample by the existing verified database's exact `NASA pscomppars.gaia_dr4_id` host links. **560 planets across 342 hosts** have an adopted semi-major axis and can be positioned. The others remain listed with orbital distance unavailable. No positional or cross-release identity matching is added. Source Gaia IDs, positions, distances and photometry remain unchanged.

[PSCompPars](https://exoplanetarchive.ipac.caltech.edu/docs/pscp_about.html) is a composite catalogue: values in one row can come from different publications and can include archive calculations. The export retains per-quantity units, publication links, asymmetric errors and origin. Only finite adopted values with limit flag zero enter geometry. Zero eccentricity and zero inclination remain valid. Missing eccentricity uses a circular guide; missing inclination uses a diagram plane. Published inclinations are used, while ascending node, periastron orientation and orbital phase remain illustrative. This is a geometric Keplerian diagram, not a measured ephemeris or a joint dynamical fit.

- Orbital dimensions use `pl_orbsmax` in AU; periods use `pl_orbper` in days. Ellipse shape uses `pl_orbeccen`, and inclination uses `pl_orbincl` where supplied. Paths retain physical scale when orbiting/zooming.
- Radius uses `pl_rade` in Earth radii. There are **208 publication-sourced radii**, **360 archive-calculated radius estimates**, and **28 planets without an adopted radius** in this sample. An archive-calculated radius is explicitly labelled **estimate, not measured**. A literature value may itself be model-dependent; its original reference is retained. [Calculation provenance](https://exoplanetarchive.ipac.caltech.edu/docs/pscp_calc.html) is linked in the panel.
- Earth units use the IAU nominal equatorial radius **6,378.1 km**, and one AU is **149,597,870.7 km**. Star, planet and orbital lengths share the same Mpc coordinate system; selection rings have a minimum screen size for picking and do not inflate body geometry.
- Planets with radius data resolve into a neutral, host-lit sphere when sufficiently close. Surface, albedo, texture and apparent colour are illustrative; no continents, oceans or atmosphere are claimed. Missing radius retains an unresolved marker. Mass labelled `Msini` is shown as **minimum mass (M sin i)**, not as the true mass.
- Proxima currently lists **b** and **d** from the local confirmed table. Their semi-major axes are **0.04848 AU** and **0.02881 AU**, periods **11.18465 d** and **5.12338 d**. Their displayed radii **1.02** and **0.692 Earth radii** are archive mass–radius estimates. Inclinations are unavailable. Additional candidates are not synthesized into the system.

Both viewers use star-relative orbit geometry so AU-scale lines do not collapse into the host's float32 catalogue position. Native body centres are projected in double precision; browser body meshes use local sphere geometry with double-precision transforms before GPU projection. Star positions remain Sun-centred ICRS J2017.5 TCB; the orbital diagram's phase is independently illustrative.

## Rebuild and verification

```sh
.venv/bin/python tools/galaxy_atlas/export_gaia_names.py
cargo run --release --locked --offline -p starmaps-app --bin export-nearby-gaia
cargo build --release --locked --offline -p starmaps-app
cargo test --release --locked --offline -p starmaps-app --lib
cargo test --release --locked --offline -p starmaps-app --bin starmaps-app flight_tests
.venv/bin/python -m unittest discover -s tools/galaxy_atlas -p 'test_*.py'
.venv/bin/python tools/galaxy_atlas/verify_native.py
node tools/galaxy_atlas/verify_browser.cjs
node tools/galaxy_atlas/verify_planets_browser.cjs
```

The browser scripts use `PLAYWRIGHT_MODULE` / `ATLAS_BROWSER_EXECUTABLE` when Playwright is installed outside this project. They block external viewing requests. The existing local server is `atlas.py serve --port 8766`.

Native inspection shortcuts:

```sh
./target/release/starmaps-app --catalogue galaxies --galaxies-catalogue illustrated --inspect-id Gaia:5853498713190525696
./target/release/starmaps-app --catalogue galaxies --galaxies-catalogue illustrated --inspect-id StarSurface:5853498713190525696
./target/release/starmaps-app --catalogue galaxies --galaxies-catalogue illustrated --inspect-id 'Planet:5853498713190525696:Proxima Cen b'
```

`export_gaia_names.py` now also exports exactly linked planetary measurements. The verified source DuckDB is opened read-only; generated annotations and the bounded viewing snapshot live under `datasets/galaxy_atlas/`. Original source rows and the separate main Gaia view are not changed.

## Our Solar System, moons and spacecraft

In the nearby Gaia view, click the gold **Sun / Solar System** marker again, or **Visit our Solar System**. The Solar System stays separate from the Gaia source catalogue. All body distances and physical axes share one scale; only point locators have a minimum screen size.

- Click a planet marker/list entry for a textured physical body. Drag to orbit it. **Inner planets** fits Mercury–Mars, **Kuiper belt** fits 65 AU, and **Voyager probes** fits 250 AU without compressing distances.
- A planet's information panel lists its major moons and **View moon orbits**. Click a moon in the panel or its orbital locator to approach the moon. Published ellipsoids preserve shapes such as Phobos's elongated form. Back, Esc or outward scrolling restores the exact saved planet camera, then the saved Solar System, Sun neighbourhood, Milky Way and original galaxy overview. Reversing an unfinished approach preserves the same parents.
- Click a spacecraft marker or its name to approach its dated location. The return restores the saved Solar System camera, including a wide Voyager view. Spacecraft symbols are location markers; no physical spacecraft mesh or size is invented.
- Playback starts paused. **Play orbits** advances one day per second; a body visit pauses it. **Reset time** restores the dataset's starting epoch. Playback stops at the cached interval boundary.

### Dates, coordinates and geometry

The reference is pinned to **2026-12-26 00:00 TDB**, with cached states through **2027-01-25 00:00 TDB**. [JPL Horizons](https://ssd-api.jpl.nasa.gov/doc/horizons.html) provides geometric ICRF equatorial positions and velocities, in AU and AU/day. Planet and spacecraft states are heliocentric; moon states use their actual parent planet's centre. Cubic Hermite interpolation uses both position and velocity and never extrapolates outside the supplied interval. Planet states are sampled every six hours, moons hourly (Phobos every 15 minutes), Mars Reconnaissance Orbiter every five minutes, and Juno/Parker every 15 minutes. Other spacecraft have six-hour states. These are dated trajectory solutions, including predictions, **not live telemetry**. Earth now uses the Earth's centre, rather than the earlier Earth–Moon barycentre approximation. Orbit-line guides are approximate Keplerian/instantaneous osculating paths; interpolated body positions use the Horizons vectors.

Eight planets, five dwarf planets and 26 included moons use published mean radii and, where available, triaxial/oblate semi-axes. The Sun uses the IAU nominal 695,700 km radius. Body rotations and map registration are approximate: satellite axes use a synchronous/orbit-normal approximation, not a complete IAU libration solution. Surface albedo maps do not imply measured terrain heights; no fabricated topography is added.

Saturn has physical C, B, A and F ring bands, the Cassini Division and major gaps, aligned to Saturn's approximate pole. [NASA ring dimensions](https://nssdc.gsfc.nasa.gov/planetary/factsheet/satringfact.html) determine their radii. Rings are geometrically thin, with front/back occlusion and a planet shadow; radial brightness/opacity is illustrative. The diffuse D/E/G systems and individual ring particles are not modelled.

The main asteroid belt (2.2–3.2 AU) and Kuiper belt (30–50 AU) use 7,200 deterministic population samples in the J2000 ecliptic frame, with finite vertical depth. They are **illustrative distributions, not individually catalogued objects**, and are not solid rings. The Kuiper population shown does not include every scattered/resonant object. Region references: [NASA Dawn asteroid FAQ](https://science.nasa.gov/mission/dawn/faq/) and [NASA Kuiper belt facts](https://science.nasa.gov/solar-system/kuiper-belt/facts/).

### Images and provenance

The eight planets and the Moon use NASA-derived [Solar System Scope / INOVE maps](https://www.solarsystemscope.com/textures/), under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). They are observational composites with enhanced colour and possible filled gaps; atmospheric maps are representative, not current weather. Other moon maps come from [NASA/JPL/USGS Voyager and Viking mosaics](https://maps.jpl.nasa.gov/tmaps/), including grayscale/partially mapped regions. Titan uses a [Cassini 938 nm near-infrared mosaic](https://science.nasa.gov/photojournal/titan-global-map-june-2015/), explicitly labelled as a view beneath its haze. Its annotated border is excluded through a texture UV transform. The original source map, credit, source link and map caveats remain in each body's side panel. Cached maps are bounded to 2048 × 1024 and JPEG encoded; no generative imagery is used.

`solar-details.json` contains the source links, exact Horizons target/centre IDs, response hashes, raw-response paths, state arrays, measured dimensions, texture credits/hashes and belt/ring metadata. `solar-system.json` merges these with the original eight-planet reference. Source responses live in `solar_sources/`, texture assets in `solar_assets/`. Gaia data and the 503-galaxy export remain untouched.

Available trajectories: Voyager 1/2, New Horizons, Webb, Parker Solar Probe, Solar Orbiter, Juno, MRO, OSIRIS-APEX, and Pioneer 10/11. Pioneer paths are predictions after contact loss. Mars Odyssey is explicitly unavailable at this epoch: Horizons coverage ends on 2026-12-07, so no current position is invented. This is a bounded selection, not every spacecraft in the Solar System.

### Rebuild and verification

```sh
.venv/bin/python tools/galaxy_atlas/acquire_solar_detail.py  # reuse cached source products
.venv/bin/python tools/galaxy_atlas/acquire_solar_detail.py --refresh  # refetch the pinned interval
python3 tools/galaxy_atlas/build_solar_system.py  # offline merge/rebuild
cargo build --release --locked --offline -p starmaps-app --bin starmaps-app
cargo test --locked --offline -p starmaps-app --lib extragalactic_solar
cargo test --locked --offline -p starmaps-app --bin starmaps-app flight_tests
.venv/bin/python -m unittest discover -s tools/galaxy_atlas -p 'test_solar_detail.py'
.venv/bin/python tools/galaxy_atlas/verify_rich_solar_native.py
node tools/galaxy_atlas/verify_rich_solar_browser.cjs
```

The browser scripts use `PLAYWRIGHT_MODULE`, `ATLAS_BROWSER_EXECUTABLE` and `ATLAS_ORIGIN` for an external Playwright/browser install and local server port. They block remote viewing requests. Reports/screenshots are in `datasets/galaxy_atlas/verification/` and `native-verification/`.

Native inspection shortcuts (prefix with `--catalogue galaxies --galaxies-catalogue illustrated`):

```sh
--inspect-id SolarSystem
--inspect-id SolarBelts
--inspect-id SolarVoyagers
--inspect-id 'Planet:Sun:Saturn'
--inspect-id 'Planet:Sun:Moon/Phobos'
--inspect-id 'Planet:Sun:Craft/Voyager 1'
```

## Dwarf planets and the slower return zoom

The Solar System panel now separates the eight planets from **Pluto, Ceres, Eris, Haumea and Makemake**. Pluto includes **Charon**. All six added bodies use parent-centred, geometric JPL Horizons states at the same displayed epoch and cache window as the other bodies. Osculating orbital guides retain their own epoch rather than treating them as J2000 elements. Ceres is requested as small-body `1;`, distinct from Mercury's barycentre `1`; Charon uses target `901` relative to Pluto `999`.

Pluto's mean radius is 1,188.3 km, Charon's 606 km, Ceres's 469.7 km, Eris's 1,163 km and Makemake's 714 km. Ceres uses an oblate ellipsoid. Haumea uses the inferred 1,061 × 844 × 514 km semi-axes from [Proudfoot et al. (2026)](https://iopscience.iop.org/article/10.3847/2041-8213/aeace2), with a volume-equivalent radius calculated from those axes. Its orientation/rotation is illustrative; the shape is a published inference. Pluto and Ceres use the positive-pole directions in the [IAU cartographic report](https://aa.usno.navy.mil/downloads/reports/Archinaletal2011a.pdf), with the updated Ceres pole from the 2015 report; map longitude registration remains approximate. Quantity references and available uncertainties stay in the information panel and data.

Real maps come from New Horizons' panchromatic [Pluto mosaic](https://science.nasa.gov/photojournal/pluto-a-global-perspective/) and [Charon mosaic](https://www.jpl.nasa.gov/images/pia19866-global-map-of-plutos-moon-charon/), and the Dawn-derived texture embedded in [NASA's Ceres resource](https://science.nasa.gov/resource/ceres-3d-model/). Map gaps and varying resolution remain visible. These are albedo maps on physical ellipsoids, with approximate map registration; they do not supply terrain heights. [Eris](https://science.nasa.gov/resource/hubble-view-of-eris-and-dysnomia/), [Haumea](https://science.nasa.gov/dwarf-planets/haumea/) and [Makemake](https://science.nasa.gov/dwarf-planets/makemake/) have actual Hubble photographs in their side panels. Their surfaces remain unresolved neutral ellipsoids; those photographs are never used as fictitious surface maps.

Dwarf close-ups start on the illuminated side with an offset view, keeping the Sun out of the inspection frame. Free rotation remains available. Outward scrolling is half as sensitive as inward scrolling. All return flights, and flights that widen the view, take **4.5 seconds**; approaches take 2.5 seconds. Scrolling out of a planet close-up first stops at its full included moon system. Orbiting there does not leave the planet; a new outward scroll returns to the saved Solar System view. Saturn's eight included moons, through Iapetus, fit together. A moon returns to the saved parent view, including this wider framing. The explicit Back button continues to return directly to the saved parent. This catalogue is a selection of major moons, not every known satellite.

Reproduce the acquisition and review:

```sh
.venv/bin/python tools/galaxy_atlas/acquire_dwarf_planets.py
.venv/bin/python -m unittest discover -s tools/galaxy_atlas -p 'test_*.py'
node tools/galaxy_atlas/verify_dwarf_browser.cjs
.venv/bin/python tools/galaxy_atlas/verify_dwarf_native.py
```

The generator stores the additions in `datasets/galaxy_atlas/dwarf-planets.json`, retains raw source responses in `solar_sources/`, and merges them into `solar-system.json`. Refreshing the original Solar System generator preserves the dwarf additions. Review reports are `verification/dwarf-browser-report.json` and `native-verification/dwarf-report.json`. Native screenshot queries include `Planet:Sun:Pluto`, `Planet:Sun:Moon/Charon` and `Planet:Sun:Moons/Saturn`.

## Additional moons and clickable labels

Hyperion joins the seven previously included Saturn moons. Pluto now includes its full five-moon system: Charon, Styx, Nix, Kerberos and Hydra. The smaller satellites use exact numeric Horizons target IDs (607, 905, 902, 904 and 903), Saturn's centre (699) or Pluto's centre (999), and hourly geometric ICRF states over the same cached interval. The actual Pluto-moon positions are relative to Pluto. The four smaller moons' orbital elements, periods and guides use the Pluto–Charon barycentre (9); its dated offset relative to Pluto translates each guide into the same scene. Orbit guides remain osculating approximations rather than full integrated trajectories.

Mean radii and available errors come from [JPL satellite physical parameters](https://ssd.jpl.nasa.gov/sats/phys_par/). The triaxial ellipsoids use published approximate dimensions: Hyperion's 360.2 × 266 × 205.4 km full axes from [the Cassini-era shape table](https://www.hou.usra.edu/meetings/lpsc2014/pdf/1055.pdf), and the smaller Pluto moons' axes from [Brozović & Jacobson (2023)](https://iopscience.iop.org/article/10.3847/PSJ/acde77). The radius and ellipsoid fits are separate published estimates; they need not have identical volumes. All five are non-synchronous/tumbling bodies. They are **not** forced into the earlier synchronous satellite orientation model, and their displayed attitudes are illustrative rather than predicted tumbling solutions.

Actual Cassini/New Horizons photographs remain in the side panel, with individual credits. They are not global albedo maps and are not wrapped over unseen hemispheres. Hyperion's source view uses enhanced colour; Hydra's source photograph compares Nix on the left with Hydra on the right. Styx and Kerberos retain their limited photographic resolution.

Nameplates now have dark backgrounds, larger text, separate click targets and leader lines back to the true body centres. Labels avoid one another and the point markers, and stay inside the drawing region. Only the text moves: physical positions, sizes and orbital distances remain unchanged. Both viewers accept clicks anywhere on the visible nameplate or on the marker. Browser labels are buttons that also support keyboard focus and Enter. Returning from a moon restores the saved, rotated wider system view, with the existing slower outward flight.

Acquisition and verification:

```sh
.venv/bin/python tools/galaxy_atlas/acquire_missing_moons.py
.venv/bin/python -m unittest discover -s tools/galaxy_atlas -p 'test_*.py'
node tools/galaxy_atlas/test_body_labels.cjs
cargo test -p starmaps-app --release --bin starmaps-app extragalactic_ui
node tools/galaxy_atlas/verify_moon_labels_browser.cjs
.venv/bin/python tools/galaxy_atlas/verify_moon_labels_native.py
```

The generator stores additions in `datasets/galaxy_atlas/moon-additions.json`. The offline Solar System build merges this after the original planet and dwarf products, preserving existing body indices and preventing duplicate moons. Reports and captures use the `moon-labels` prefix under `verification/` and `native-verification/`.

### Irregular small-moon surfaces

Hyperion now uses the archived Cassini ISS triangular shape model from Thomas,
Joseph & Ansty (2018), *Saturn Small Moon Shape Models V1.0*, NASA PDS,
[doi:10.26033/ewy3-jy61](https://sbn.psi.edu/pds/resource/doi/saturnsatshape_1.0.html).
Its 14,636 vertices / 29,268 triangles retain the archive's physical kilometres;
the build applies only a rigid rotation for approximate photograph registration.
The archived model dimensions differ from the separate reference ellipsoid in
the catalogue; neither the published mean radius nor the orbit is changed.

Styx, Nix, Kerberos and Hydra use explicitly labelled **image-informed
approximations**, constrained to their existing published dimensions. Nix is
asymmetric, Hydra has a lobed outline, and Kerberos has two unequal connected
lobes. These are not downloadable New Horizons terrain products. Styx remains
coarse because its available image contains only a few resolved pixels. The
better resolved bodies receive subtle contrast-derived relief on the observed
side; that relief is an inference, not measured topography. The source studies
and the model's provenance are linked in the information panel.

Real spacecraft photographs remain unchanged in the side panel. A foreground
crop, approximate principal-axis registration, and broad illumination flattening
supply vertex colours on the observed hemisphere. The Hydra processing crop uses
only Hydra from its original two-body comparison image. Unseen surface colour
uses a low-contrast estimate from the observed colour; it does not invent a
complete global photographic map. Actual chaotic tumbling attitudes are not
predicted. Selecting one of these moons starts on its approximately registered
photo side; dragging orbits the solid mesh, and Back restores the saved parent
view, including its original rotation and zoom.

Reproduce the cached products without network access:

```sh
.venv/bin/python tools/galaxy_atlas/build_irregular_moons.py
.venv/bin/python -m unittest discover -s tools/galaxy_atlas -p 'test_*.py'
cargo test -p starmaps-app --release --lib
```

The generator writes `datasets/galaxy_atlas/solar_models/*.smesh` and
`surface-models.json`, then rebuilds `solar-system.json`. The offline Solar System
builder merges this appearance patch after the moon additions. `SURF01` contains
physical float32 vertices, normals, RGB plus photographic confidence, and indexed
triangles. Both renderers validate size/count limits and SHA-256. Confidence is
never opacity: the bodies remain solid through rotation. The native painter sorts
front-facing triangles by depth; the browser uses its depth buffer and a scale-free
normal rotation to avoid numerical overflow at kilometre sizes in Mpc coordinates.
Native and browser checks are `verify_irregular_moons_native.py` and
`verify_irregular_moons_browser.cjs`; their screenshots/reports are stored under
the dataset's `native-verification/` and `verification/` directories.

### Measured Phobos, Deimos and additional Saturn moons

The viewer now includes **35 moons**, with **16 irregular surface models**.
Phobos and Deimos use the SPC meshes published with
[Ernst et al. (2023)](https://doi.org/10.1186/s40623-023-01814-7), distributed by
the [Johns Hopkins APL Small Body Mapping Tool](https://sbmt.jhuapl.edu/shared-files/).
The bounded display products use the published 296 m Phobos and 167 m Deimos
models (24,578 vertices / 49,152 triangles each). Their body-fixed coordinates
remain in kilometres, with no rescaling, displacement or artificial craters.
The existing NASA/JPL/Viking grayscale mosaics supply full longitude/latitude
surface colours using the viewer's approximate registration convention. Separate
MRO photographs retain their original enhanced colour in the information panel;
the original mosaics also remain available there in the native viewer.

Nine additional Saturn moons use measured Cassini/PDS meshes from the same
Thomas, Joseph & Ansty (2018) archive as Hyperion: **Janus, Epimetheus, Helene,
Telesto, Calypso, Atlas, Prometheus, Pandora and Pan**. Their indices append after
the original eight Saturn moons. The archived geometries retain physical units
and their body-fixed axes. Mean radii are explicitly **derived from the closed
mesh volume**, rather than claimed as independently published measurements.
Photograph registration and unseen-side colouring are approximate. Foreground
crops select Atlas from its three-moon comparison, one Pan view from its pair,
and Prometheus without the unrelated ring stripe. Original context photographs
are unchanged in the panel. No geometric relief is invented for any of these
measured shapes.

All nine added moons have cached parent-centred JPL Horizons states for the same
2026-12-26 through 2027-01-25 TDB interval as the existing scene. Their synchronous
body frames follow the parent direction and orbit normal approximately; existing
moons retain their physical values, source imagery and ephemerides. A close-up
approach adjusts its viewing direction when necessary to clear the parent disc;
it does not move the moon, alter its scale or change the saved return view. The
browser's sibling-moon list collapses during inspection so the photograph remains
near the top of the panel.

**Daphnis is not placed in the dated scene.** Its measured shape and context image
are cached, but Horizons target 635 ends on 2018-01-17. This gap is recorded in
`irregular-moon-additions.json` and displayed in Saturn's information panel. No
position is extrapolated to the current dataset epoch. Other included moons
without an acquired, verified irregular shape retain their existing mapped
ellipsoids; a photo is never used to claim measured topography.

Acquisition and offline rebuild:

```sh
.venv/bin/python tools/galaxy_atlas/acquire_irregular_moons.py
.venv/bin/python tools/galaxy_atlas/build_measured_moons.py
.venv/bin/python tools/galaxy_atlas/build_solar_system.py
```

The first command downloads only missing cached sources unless `--refresh` is
explicit. The two surface generators preserve each other's patches. New products
are `irregular-moon-additions.json`, eleven additional `.smesh` files, their
`surface-models.json` entries, and the rebuilt `solar-system.json`. The source
records live in `irregular_moon_sources.py`. Additional checks are
`test_measured_moons.py`, `verify_measured_moons_native.py`,
`verify_measured_moons_browser.cjs`, and `verify_measured_moon_pixels.py`.
