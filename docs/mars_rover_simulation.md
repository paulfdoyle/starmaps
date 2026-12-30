# Mars surface driving in Starmaps

Open **Views → Mars · full rover journeys & driving sites** in
[Starmaps.app](/Users/paul/Applications/Starmaps.app). The installed native app
now embeds the updated journey renderer in its own window, using a dedicated
Mars page rather than loading another galaxy scene. The native toolbar has
**Follow full rover routes**, **Local driving sites**, and **Landing-site driving
lab · 50 m**. The first includes all four rover routes, stereo stations,
photographs and sky. The second offers 36 Perseverance driving sites with
explicit transfers across source gaps. The original articulated native lab
remains separately accessible. Back returns to the existing Starmaps scene.

**Smooth zoom to a sharp route map between stereo sites** is enabled initially.
The camera starts climbing before the end of loaded stereo coverage, reveals
where the rover is on the recorded route, and descends into the next ready patch
over about five seconds. Compass bearing is retained: the map turns with the
camera instead of snapping north-up. The published cursor keeps moving at the
selected speed throughout; **Pause & look around** remains available. Use
**Follow rover** for the chase view or **Rover-eye view** for the surface view.
At fast playback speeds, short patches may pass before a full descent completes.

Orbital photographs appear only at useful pixel scales during the flight,
then a matching sharp map finishes the transition. No image pixel is enlarged
beyond one physical canvas pixel in the map. Missing ground is labelled, and
no wheel-scale detail is invented from orbital imagery. The original 50 m lab
renderer and articulated rover are reused in Perseverance stereo patches; that
quality cannot cover the full traverse without measured stereo for its gaps.
Uncheck the transition option to compare the earlier coarse view. Panoramas
and the overhead sky remain available on demand.

The native host retains separate route/site views, pausing hidden animation and
clearing driving commands. Its private Python service binds loopback only,
starts automatically, and stops when the owning app exits. A matching existing
companion can be reused; unrelated processes on port 8774 are left alone.
The integration uses Apple's WKWebView on macOS and the shared Mars sources.

Verification: `cargo test --locked --offline -p starmaps-app --bin starmaps-app
app_navigation::tests`, the existing Mars Python tests, and
`node tools/galaxy_atlas/verify_mars_app_browser.cjs`. The browser report and
screenshots are in `datasets/galaxy_atlas/verification/mars-app-*`. They check
all four moving routes, map pixel scale, suspension of a hidden view, real
stereo, local-site selection and absence of duplicate galaxy requests.

## Published rover journeys and the Mars sky

Browser entry: `http://127.0.0.1:8774/?explorer=journeys` (or `?explorer=mars`). `?explorer=mars-stereo` opens the local stereo lab directly. Start the companion with `python3 tools/galaxy_atlas/atlas.py serve --port 8774`.

### Surface journeys and actual panoramas

**Rover-eye view** follows the published route from approximately two metres above the visible terrain. Drag to look around and scroll to change the field of view. **Follow rover** is now a closer 25 m chase view. Both modes request HiRISE detail near the current rover position. **Whole route** retains the orbital overview and its gold photographic-stop markers. The sidebar can also visit a selected detail window directly.

`build_mars_surface_index.py` indexes **174 candidate 1,024 m windows** along the imported routes: 34 Perseverance, 59 Curiosity, 11 Spirit and 70 Opportunity. The [USGS HiRISE stereo DTM and co-registered orthoimage collection](https://stac.astrogeology.usgs.gov/docs/data/mars/hirise_dtms/) supplies approximately 1–2 m source elevation posts and, where available, quarter-metre red-band imagery. The browser samples heights at 2 m and monochrome imagery at 0.5 m; it reports the actual source pixel spacing as well. Finer output sampling does not create new measured detail. The source rasters' scale, offset, Mars CRS and bounded native read window are recorded in each generated manifest.

Only the selected nearby window is acquired, using bounded COG range reads. The localhost endpoint accepts a registered window ID, with no arbitrary remote URL input. One acquisition runs at a time; the browser retains the newest requested location without queuing a full mission download. The derived terrain cache is capped at 512 MB. Successful windows are cached with SHA-256 checks, source asset URLs and a processing version. Overview and photographic viewing do not initiate terrain downloads.

Coverage is tested against actual raster nodata, not just the catalogue footprint. Missing height or image samples remain masked. Fine terrain cells render only when all four corner samples have coverage; coarse MOLA remains visible in other cells. A matching coverage mask clips the coarse renderer underneath valid fine terrain. The outer 96 m rendering margin joins the measured HiRISE surface to the existing measured MOLA context, so a detail crop does not float above the map or leave a cliff at its rectangular border. The same displayed triangles supply rover and camera heights. The margin is a display interpolation, not a terrain-accuracy claim. A candidate window can still fail its coverage check; the interface then labels the coarse fallback. Source stereo edits and map-registration uncertainty remain possible. Orbital DTMs still do not resolve wheel-scale boulders or undercuts; the local stereo driving lab remains available separately.

**Real panoramas** opens the closest imported photographic stop. Gold markers in the overview open them directly. The current bounded set contains **56 mosaics**: 48 natural-colour Perseverance panoramas from the [Mastcam-Z team's public collection](https://mastcamz.asu.edu/mastcam-zs-360-panorama-collection/), six Curiosity panoramas, Spirit's McMurdo view and Opportunity's Greeley Haven view. Perseverance mosaics credit NASA/JPL-Caltech/ASU/MSSS; the collection requests acknowledgement of [Bell et al., LPSC 2025, abstract 1719](https://www.hou.usra.edu/meetings/lpsc2025/pdf/1719.pdf). Curiosity includes the published Navcam mosaics and [Glen Torridon colour panorama](https://science.nasa.gov/photojournal/curiositys-18-billion-pixel-panorama/). Spirit uses the [approximate true-colour McMurdo release](https://science.nasa.gov/photojournal/spirit-mars-rover-in-mcmurdo-panorama/); Opportunity's [Greeley Haven mosaic](https://science.nasa.gov/photojournal/greeley-panorama-from-opportunitys-fifth-martian-winter-false-color/) is explicitly labelled enhanced/false colour.

The photographic view fills the viewport with a pannable, zoomable crop of the actual mosaic. It wraps horizontally only for releases identified as 360° panoramas, and does not infer a vertical angular calibration from a web image. Previous/next controls visit discrete observation stops. **Tour photo stops** advances after ten seconds at each loaded photograph. Two decoded images are retained at most; JPEG derivatives are capped at 8192 × 4096 pixels and retain a source URL, original/output dimensions and hashes. Source pages with original downloads remain linked in the information panel. Some source releases are smaller than the display cap; zooming cannot reveal detail absent from those releases.

**Pause at panorama stops** is an optional, initially unchecked setting for recorded-route playback. On reaching the next photo station, the player clamps to that exact source line and offset, pauses travel and loads the photograph while keeping the route view visible. It then fades into the actual image over 1.6 seconds. A prominent **Continue journey →** button stays in the viewport while the user looks around; there is no timed departure. Continue fades back for 1.6 seconds and resumes travel only after the return completes. Camera mode, orbit/look angle, zoom and field of view are retained, and automatic stops do not alter the selected playback speed. Reduced-motion preferences skip the fades while retaining the explicit stop/continue interaction. The separate **Tour photo stops** remains a timed slideshow and does not start automatically at a route arrival.

Photo ordering uses the source segment and offset, rather than driven distance alone: opposite sides of a source gap can have the same cumulative distance. A large playback frame cannot skip an intervening photo, and photo stops do not bypass an earlier source gap. Gap pauses are optional; otherwise a labelled jump advances to the next published position. Photos within one metre of both route distance and position in the same continuous source section share an automatic stop; the remaining photographs remain available through the photo selector. This gives 45 automatic stations for the current 48 Perseverance photos, six for Curiosity, and one each for Spirit and Opportunity. An acknowledged station does not reopen immediately after Continue. Scrubbing or explicitly revisiting earlier route positions makes subsequent stations eligible again. Manually viewing a photograph acknowledges its station before resuming the route.

Changing camera mode, scrubbing, choosing a different photo, switching mission or leaving the explorer cancels a pending automatic transition and leaves travel paused. Late image loads cannot restore the old stop. An unavailable or corrupt photograph leaves the route visible and offers Continue, rather than trapping the journey or silently departing. Unchecking **Pause at panorama stops** retains uninterrupted route playback; an already-open stop still waits for Continue.

Each photograph preserves its capture sol or range and its route association method. An available NASA site/drive or waypoint match anchors the stop to that source position. Other stops use the nearest supplied sol and are labelled approximate; they are not claimed to have independently surveyed camera positions. Scrubbing the route leaves the photographic view instead of showing an old photograph at a new position. No synthetic image interpolation, hidden scenery or translational parallax is invented between stations. Recorded photograph lighting is retained; **Sky & time** returns to the calculated scene and hides the photograph, so a simulated Earth or night sky is never superimposed on an unrelated historical panorama.

Build and verify from the repository root:

```sh
.venv/bin/python tools/galaxy_atlas/build_mars_surface_index.py
.venv/bin/python tools/galaxy_atlas/atlas.py serve --port 8774
.venv/bin/python -m unittest tools.galaxy_atlas.test_mars_surface
# With the server and Playwright available:
node tools/galaxy_atlas/verify_mars_surface_browser.cjs
node tools/galaxy_atlas/verify_mars_photo_stops.mjs
node tools/galaxy_atlas/verify_mars_photo_stops_browser.cjs
```

`datasets/mars_demo/journeys/surface/index.json` records photo and terrain-source provenance. Browser verification covers real-photo pan/zoom, stop changes and the photo tour, route scrub exit, rover-eye camera clearance, nearby detail loading, all four missions, photographic-to-sky transitions, request bounds and return to Starmaps. Reports/screenshots are in `datasets/galaxy_atlas/verification/mars-surface-browser-report.json` and adjacent `mars-surface-*.png` files. These shared journey features now also run in the embedded native Mars view.

Automatic-stop verification additionally covers intermediate fade opacity, an indefinite stationary pause, retained route-camera settings, successive arrivals, cancellation during a return, disabled photo pauses, explicit rewind, failed-image recovery and reduced motion. `mars-photo-stops-browser-report.json` and `mars-photo-stop-*.png` retain the browser results. Pure route tests traverse every imported photo station and source gap, including synthetic equal-distance gap endpoints and large playback steps.

The route explorer retains the published longitude/latitude polylines, with consecutive duplicate coordinates under 5 mm omitted. It offers whole-route and following cameras, map-route picking, playback, a distance scrubber, previous/next sol stops and four illustrative playback speeds. It follows the imported route rather than requiring keyboard steering. These are localization reconstructions, not exact continuous wheel telemetry or reconstructed drive speeds. Imported lengths sum the published line parts, excluding gaps, and can differ from mission odometers:

| Rover | Imported line length | Parts | Labels and sequence |
| --- | ---: | ---: | --- |
| Perseverance | 46.084 km | 557 | NASA M20 sol 14–2072, ordered by published spacecraft clock |
| Curiosity | 38.554 km | 1,331 | NASA MSL original line order; sols attached only to waypoint matches within 2 m |
| Spirit | 7.086 km | 7,561 | PDS corrected/interpolated site/drive track; retained moving parts span sol 6–2165 |
| Opportunity | 45.090 km | 19,540 | PDS corrected/interpolated site/drive track; release through sol 5130 |

NASA [M20](https://mars.nasa.gov/mmgis-maps/M20/Layers/json/M20_traverse.json) and [MSL](https://mars.nasa.gov/mmgis-maps/MSL/Layers/json/MSL_traverse.json) MMGIS files supply the modern traverses, with their corresponding waypoint files. The [PDS MER traverse archive](https://an.rsl.wustl.edu/mera/AN/pages/mer/mer_traverse.htm) supplies geographic shapefiles and matching CSV records for Spirit and Opportunity. Every imported segment records its source feature/part index, original coordinates and available sol/site/drive/clock fields. Curiosity source lines do not supply per-line clocks or sols: source order is retained without claiming independently verified chronology. Unmatched parts explicitly say their sol is not supplied. Spirit and Opportunity use the historic map registration of that release.

Each source part is drawn separately. At a gap over 5 m (eight each in the imported M20 and MSL routes), playback advances to the next published position and displays an eight-second **ROUTE DATA GAP** notice with the missing distance. No recorded line or connecting road is invented. **Pause at missing route segments** is an optional, initially unchecked setting; when enabled, it retains the explicit **Skip unrecorded gap** action. Smaller endpoint offsets snap between recorded parts; they are also not added to driven line distance. Sojourner and Zhurong have **landing-site sky only** entries because a sufficiently documented machine-readable route has not been imported. They have no fabricated tracks or terrain coverage.

Full-route context uses bounded [USGS MOLA relief](https://astrogeology.usgs.gov/search/map/mars_mgs_mola_dem_463m) windows and the **CTX_beta01_uncontrolled_5m_Caltech** mosaic through [NASA Mars Trek](https://trek.nasa.gov/tiles/apidoc/trekAPI.html?body=mars). The CTX source imagery is monochrome. The served WMTS level 11 is roughly 10 m/pixel before bounded image resizing, and each cropped image is capped at 2048 pixels per side. Heights use 129² floating-point samples interpolated from native approximately 463 m MOLA pixels, at 1× vertical scale. The half-cell read expansion registers sample centres with rendered grid vertices. This is coarse orbital context, not wheel-scale relief. The uncontrolled CTX mosaic and corrected rover tracks can retain registration offsets. No high-resolution terrain is extrapolated from the local stereo site across an entire route. The default journey view uses the sharp orbital map between rover stereo patches, avoiding magnification of this coarse context. Official NASA visualization meshes mark the rover, with illustrative scale and attitude; Spirit shares the MER model.

**Sky & time** looks upward from the selected rover position. Drag the sky to look around; **Return to terrain** restores the route view. **Find Earth**, **Next Earthrise** and **Find Sun** point the camera at the calculated direction; Earth is marked only above the geometric horizon. The marker is an annotation even in daylight, not a naked-eye visibility prediction. **Sunrise**, **Sunset**, **Day** and **Night** select the next geometric upper-limb solar crossing or altitude extremum. A selectable UTC clock and 60×, 600× or 3600× playback animate the sky. The UTC clock is independent of route playback and is not claimed to be the original exposure or drive time. The same optional controls are available in the local stereo lab; enabling them hides its fixed daylight photographic horizon. Uncheck **Calculated sky and lighting** to restore the original daylight photograph.

The offline sky covers UTC 1997–2030. `build_mars_sky.py` retains the pinned [NAIF DE440s, pck00011 and naif0012 kernels](https://naif.jpl.nasa.gov/pub/naif/generic_kernels/) and emits a 3-hour J2000→IAU_MARS quaternion table plus light-time/stellar-aberration-corrected Sun/Earth vectors. Runtime uses quaternion slerp, a spherical 3396.19 km topocentric observer and local east/north/up coordinates. The Mars system barycentre approximates Mars centre. Direct topocentric SPICE comparisons at five off-grid sites/times bound the tested error below 0.18 arcseconds; this is a tested sample bound, not a guarantee across every time. The bright-star sky uses 8,404 BSC stars to V=6.5 from the existing local HEASARC source, transformed FK5 J2000→ICRS. Directions stay at the catalogue epoch; no proper motion, extinction or unmeasured faint stars are invented. B−V supplies approximate stellar colours.

Sky colour, dust scattering, night exposure and ground illumination are illustrative. Ground photographs retain their original baked illumination. The geometric reference horizon omits local mountains, refraction and atmospheric visibility; future leap seconds are not predicted by the pinned kernel. The local stereo model is still bounded, with no synthetic distant driveable ground.

Mouse driving in the local lab now uses persistent **Drive/Reverse**, **Left/Straight/Right**, and **Stop** commands, so a mouse can drive and steer together. Keyboard commands override mouse latches. Reset, exit, entering sky view and window focus loss clear the latches. The browser uses fixed 20 ms contact/soil updates with bounded accumulation and at most 8 mm wheel travel per substep, so rendering frame variation no longer changes the rut history. The native landing-site lab retains the corresponding mouse controls.

Data and verification from the repository root:

```sh
.venv/bin/pip install -r tools/galaxy_atlas/requirements-mars.txt
.venv/bin/python tools/galaxy_atlas/build_mars_journeys.py
.venv/bin/python tools/galaxy_atlas/build_mars_sky.py
.venv/bin/python -m unittest tools.galaxy_atlas.test_mars_journeys
node tools/galaxy_atlas/verify_mars_journeys.mjs
# With the companion server running and Playwright installed:
node tools/galaxy_atlas/verify_mars_journeys_browser.cjs
```

`datasets/mars_demo/journeys/journeys.json` and `sky.json` retain source URLs, SHA-256 hashes, coverage and limitations. Runtime serves only the whitelisted derived assets; the original kernels, route sources and cached orbital tiles are not exposed through `/mars-demo/`. Browser verification checks all four routes, gap pause/skip, sol navigation, sky presets, UTC playback, Earth pointing, landing-only entries, local-lab access, combined mouse driving/steering/stop, local night/sunrise and return to Starmaps. Reports/screenshots are in `datasets/galaxy_atlas/verification/mars-journeys-browser-report.json` and adjacent `mars-sky-*.png` files.

## Local stereo site

### Curiosity, Spirit and Opportunity: original Navcam stereo

The browser journey explorer now uses genuine, mission-specific PDS Navcam
XYZ products for **Curiosity, Spirit and Opportunity**, as well as the existing
Perseverance reconstructions. Select a mission, **Follow rover** or **Rover-eye
view**, and **Follow recorded route**. **Use stereo terrain along the route**
starts checked. Travel keeps advancing through stereo patches and labelled
orbital gaps; only explicit pause controls, enabled optional stops, or the end
of the recorded route stop it. Cyan diamonds and the **Rover stereo sites**
selector locate the patches on each mission's full route. **Go to stereo site
on route** selects the recorded station in the same journey view.

The expanded catalogue contains **129 stations**, up from 19. These are source
registrations, not 129 already downloaded or complete terrain maps:

| Rover | Previous stations | Expanded stations | Nearby additions |
| --- | ---: | ---: | --- |
| Perseverance | 10 | 36 | Sols 116 and 180 bridge early gaps; additional stations extend along the traverse |
| Curiosity | 2 | 33 | Sols 329–345 include successive drives, plus later stations across the route |
| Spirit | 3 | 32 | Multiple site/drive stations on sols 37–61, plus later traverse stations |
| Opportunity | 4 | 28 | Sols 26–70 add early stations, plus later traverse stations |

Navcam inputs have a 24 m maximum radius; useful measured ground can cover only
part of that envelope. Perseverance research meshes retain their own 20 m
radius. **There is still no continuous stereo coverage of any full route.**
Some registered inputs can fail acquisition or provide too little valid ground
to build a patch; for example, Opportunity sol 26 is rejected for insufficient
measured area. Playback keeps moving over labelled orbital terrain in those
cases. Unknown ground is never promoted to measured stereo coverage.

`datasets/galaxy_atlas/verification/mars-expanded-coverage.json` separates
potential station envelopes from tested support on actual prepared triangles.
The report records a bounded cache snapshot, not the eventual coverage of all
catalogue entries. Prepared patches are evictable, so its counts and measured
centreline support change during exploration. Around Curiosity's 1.01–1.24 km
cluster, continuous browser playback encounters several successive patches;
unsupported stretches and the original rover's blind footprint remain visible.

The source is NASA/JPL-Caltech's original [MSL Navcam archive](https://pds-imaging.jpl.nasa.gov/w10n/msl/MSLNAV_1XXX/)
and the [Spirit](https://pds-imaging.jpl.nasa.gov/w10n/mer/spirit/mer2no_0xxx/)
and [Opportunity](https://pds-imaging.jpl.nasa.gov/w10n/mer/opportunity/mer1no_0xxx/)
Navcam archives. NASA's public Webification endpoint supplies the original
PDS3 files where legacy `/data/` links return HTTP 403. Each XYZ map supplies
metric SITE_FRAME north/east/down coordinates at the corresponding linearized
camera pixels. Labelled rover translation is removed, axes are converted to
east/north/up, and a constant -3 m vertical origin shift keeps compatibility
with the existing collider bounds. Scene placement uses a separate constant
vertical match to orbital ground at the station. Local relief is not scaled.
Site/drive associations are exact catalogue matches; orbital/stereo map
registration and absolute heights remain approximate.

Only adjacent valid measured pixels form source triangles. Sky, invalid
coordinates, the rover footprint, long edges and near-vertical faces are
rejected. The new converter samples every second source pixel and fuses up to
24 matching frames into one upper surface, removing overlapping camera wedges.
An observed raster at 2.44 cm and mesh at 4.88 cm are resampling choices, not
claims of centimetre source resolution. Every collider cell requires all nine
observed sub-samples. Larger gaps remain open.

A separate display mesh can reconstruct locally bracketed gaps no farther than
12 cm from observations, with less than 20 cm local relief. Original measured
heights and the measured collider stay unchanged. **Surface reconstruction →
Show measured samples only** disables this display repair. Matching 2048-pixel
orthophotos retain the original monochrome appearance: eight-bit images keep
their existing display curve, while higher-bit inputs share a display stretch.
Overlap exposure gains are recorded. No orange tint or invented colour is
applied to the older missions.

**Recorded distant scenery** adds the actual capture-site photographic context
using the source CAHV camera model and labelled rover quaternion. A reprojection
check on a Curiosity source gave 0.113 pixel median error. This fixed photograph
has no translational parallax and is never collision geometry. Missing photo
directions stay transparent; the nearest foreground is clipped to hide the original rover, photographic
sky is masked, and the layer hides at night or in overhead sky mode. Masking and
photographic seams can remain visible; the separate panorama viewer retains
real photographic stops for inspection. Photographic context can show through
geometry gaps; the badge identifies the photo background, and switching it off
reveals only the measured/reconstructed mesh over orbital context.
Curiosity sol 1100's original NASA product IDs were located using the
[published observation list](https://raw.githubusercontent.com/sohaib1083/gale-marswalk-planner/main/app/stops/sol1100/scene.json);
none of that project's filled or predicted geometry is used.

Each mission keeps its own visualization rover (Spirit shares the MER model
with Opportunity). The older missions use an approximate six-point footprint
and terrain attitude, rather than Perseverance's articulated engineering rig.
**Pause & look around** and camera dragging work throughout. Local free driving
with articulated suspension/soil remains available for Perseverance; it is not
presented as a validated Curiosity/MER vehicle simulation.

**Real panoramas** remains available on demand. Manual photographic viewing
now remembers the journey cursor, view, camera and play state. **Return to
recorded journey** / **Return & continue journey** restores them, even when the
photograph was taken much farther along the route. Panorama stops remain opt-in.

The catalogue is `datasets/mars_demo/stereo_corridor/archive-index.json`.
Registered products acquire through the same single-job, 512 MB derived cache
as Perseverance. Derived meshes are gzip-compressed and checksum-checked before
and after decompression. Redundant reproducible source GLBs/photos are removed
after their hashes and provenance are retained. The Navcam renderer keeps at
most two neighbouring patches decoded, drawing each surface pixel once and
allowing the previous patch to show through the next patch's holes. Overlapping
observations can receive a bounded median vertical display alignment; no route
coordinates are moved to force stereo support. Loading is bounded to two client
requests and one backend reconstruction at a time; a slow or unavailable
nearest capture does not block a ready overlapping patch. Resident pairs are
selected before loading, avoiding repeated decoding/eviction when several
captures overlap. The shared cache also retains the most recently used ready
patch per mission, so exploring one rover does not clear all examples of another.
Source IDs, URLs,
RMCs, byte sizes and SHA-256 hashes are retained. For catalogue-only entries,
the first measurement is pinned during registration; remaining hashes are
recorded during acquisition and subsequent rebuilds verify them from cached
provenance. Derived browser assets are always checksum-checked. No full-mission
download or native app installation is needed. In a narrow app-browser pane,
the full-width surface stays above an independently scrolling control panel.

```sh
.venv/bin/python -m tools.galaxy_atlas.build_mars_archive_stereo curiosity 22
.venv/bin/python -m tools.galaxy_atlas.build_mars_archive_stereo spirit 16
.venv/bin/python -m tools.galaxy_atlas.build_mars_archive_stereo opportunity 24
# Add an exact-RMC catalogue station and prepare it when approached:
.venv/bin/python -m tools.galaxy_atlas.build_mars_archive_stereo spirit 50 --index-only
# Resurvey additional source-matched stations, preferring nearby drive gaps:
.venv/bin/python -m tools.galaxy_atlas.expand_mars_stereo_catalogue
.venv/bin/python -m unittest tools.galaxy_atlas.test_mars_fusion tools.galaxy_atlas.test_mars_pds_stereo tools.galaxy_atlas.test_mars_stereo_corridor tools.galaxy_atlas.test_mars_stereo tools.galaxy_atlas.test_mars_journeys tools.galaxy_atlas.test_mars_surface
# With the browser companion running and Playwright installed:
node tools/galaxy_atlas/verify_mars_archive_browser.cjs
node tools/galaxy_atlas/verify_mars_expanded_browser.cjs
node tools/galaxy_atlas/verify_mars_coverage.mjs
```

### Route-linked stereo driving sites

The full route shows **cyan diamond stereo markers**, alongside gold panorama
markers. **Use stereo terrain along the route** is enabled by default. In
**Follow rover** or **Rover-eye view**, playback keeps advancing the same recorded
mission cursor through each patch. There is no automatic inspection dialog,
countdown, station clamp or twelve-second stop. Follow defaults to 10 m/s;
rover-eye defaults to 1 m/s. Faster user-selected speeds remain available.

Only supported, retained stereo triangles are rendered as rover terrain. The
recorded route's east/north displacement from the exact NASA station waypoint
is translated into the reconstruction's original ENU frame, without searching
for an offset that would force the path onto usable ground. The badge explicitly
says **approximate route alignment**: these independent research reconstructions
are not jointly registered mission engineering terrain. The renderer checks all
six tyres against the actual upper stereo triangles at the current prescribed
route position. Unknown support or a suspension-limit failure uses the main
route rover while nearby measured terrain remains visible and playback
continues. The outer 3 m display rim fades into the orbital view. Neither
operation moves source geometry.

The full textured rover, rocker-bogie pose, wheel roll and matching global camera
bearing/elevation/FOV are used on supported ground. This is prescribed route
playback, not a reconstruction of actual wheel steering, slip or soil history.
Soil deformation, dust and tracks are disabled during prescribed playback.
The embedded stereo renderer has a transparent background: orbital terrain and
the calculated Mars sky remain visible beyond the measured patch. Calculated
lighting follows the journey's sky clock. Perseverance keeps one detailed patch
decoded; Navcam missions retain two neighbours. Nearby successors prepare in
the bounded cache. The route camera uses registered stereo heights where
available and damps heading changes, keeping its global direction and field of
view through handovers. Loading, failed assets,
small unsupported holes and intervals between patches leave orbital playback
moving rather than holding the journey. The initial full-route overview starts
no stereo mesh downloads.

**Pause & look around** freezes the recorded cursor only when requested. Dragging
the route view can also change the camera while playback continues. **Drive
here** is enabled when the current rendered location has verified stereo support.
It pauses the recorded journey and reparents the same loaded renderer into the
local driving controls; it does not allocate another terrain/model set. Local
free driving has working contact, suspension and illustrative soil effects.
**Return to recorded route** or Escape leaves the mission cursor unchanged and
paused. Follow recorded route resumes from that cursor, with local simulated
soil cleared from the prescribed view. Manual diamond/selector inspections
remain available, with the matched-camera approach/return and no timed departure.

The **ROVER STEREO TERRAIN** badge identifies the source sol and approximate
placement. **ORBITAL TERRAIN** identifies HiRISE (approximately 1–2 m source
heights) or coarse MOLA relief (463 m source pixels), including stereo support
gaps and unavailable assets. Both panorama pauses and missing-route pauses are
now opt-in. By default, a missing recorded line produces a labelled jump to the
next source position; the missing path is not synthesized. The complete imported
46.08 km Perseverance journey can therefore play without scheduled pauses.
`?explorer=journeys&stereo-visits=0` starts with stereo rendering disabled while
retaining manual site inspections and markers.

In **Mars rover journeys**, choose **Stereo driving sites**, or open
[`?explorer=mars-stereo-route`](http://127.0.0.1:8774/?explorer=mars-stereo-route).
The expanded catalogue has **36 distinct Perseverance stations**, preserving
all ten original selections and adding source-matched generic `SolNNNN`
folders that the earlier survey skipped. It spans early drives and later
traverse locations. This is a set of separate local reconstructions, not
continuous wheel-scale terrain: individual selected footprints retain a 20 m
radius, with source holes, occlusions and upstream texture repairs.

`build_mars_stereo_corridor.py` matches station site/drive identifiers to exact
NASA waypoint RMCs, rather than substituting a nearby sol. It prefers Mastcam-Z
when more than one reconstruction exists at the same station. Unmatched RMCs
are omitted. The pinned source revision, individual mesh/panorama sizes and
SHA-256 hashes, route cursor, frame count and credit are retained in
`datasets/mars_demo/stereo_corridor/index.json`. Geographic association is
contextual: the independently fitted ENU patches have **not** been jointly
registered to each other or the orbital DTM. Even overlapping nominal footprints
do not establish a safe continuous handover.

Only the selected patch is decoded and displayed. Once it is ready, the optional
**Prepare the next stereo site as I explore** requests one successor in the
background. The local service runs one acquisition/build at a time and uses a
512 MB disk cache, including downloaded GLBs and panorama sources. Sources are
restricted to registered, revision-pinned assets; downloads have exact size and
SHA-256 checks. Cache hits verify the derived hashes. An unavailable source is
shown as a gap with retry and alternate-site navigation. Site changes clear
drive commands and the local simulated soil; soil does not carry across unrelated
coordinate frames. Old terrain geometry, textures and colliders are released.

The same cleaned stereo triangles, textured NASA rover, six-wheel contact,
rocker-bogie suspension, shadows and illustrative soil effects are used at each
site. Orange lines mark sampled coverage boundaries and the minimap leaves
unknown ground dark. Actual wheel support remains triangle-based, rather than
using those illustrative boundary lines. Local free driving stops at unsupported ground or
a suspension limit; recorded playback instead continues on orbital terrain. **Transfer to next site** crosses a clearly labelled missing
interval explicitly; it is not an animated drive over fabricated terrain. The
sidebar lists all indexed sites and their intervening station distances. The
mission route explorer and original 50 m lab remain separately accessible.

```sh
.venv/bin/python tools/galaxy_atlas/build_mars_stereo_corridor.py
.venv/bin/python -m unittest tools.galaxy_atlas.test_mars_stereo_corridor
# With the browser companion running and Playwright installed:
node tools/galaxy_atlas/verify_mars_stereo_corridor_browser.cjs
node tools/galaxy_atlas/verify_mars_journey_stops.mjs
node tools/galaxy_atlas/verify_mars_continuous_browser.cjs
node tools/galaxy_atlas/verify_mars_stereo_path.mjs
node tools/galaxy_atlas/verify_mars_view_handoff.mjs
node tools/galaxy_atlas/verify_mars_handoff_browser.cjs
```

The **50 × 50 metre site envelope** contains an approximately **40 metre diameter** detailed stereo reconstruction of the Octavia E. Butler landing site. It uses **108 real Mastcam-Z frames from Perseverance sol 11**, not an enlarged orbital texture. The available source mesh has radius 20 m; a complete 50 m square of detailed stereo data is **not** claimed. The coverage map and wheel-contact boundary exclude unknown ground.

The dataset is Christian Tate’s [RPP/RPV public reconstruction](https://huggingface.co/datasets/ctate7163/rpp-rpv), pinned to revision `011cedb11e876d5f9019da0b55637f32727eee16`, station `Sol0011_S003D0000_Z34`. Images: **NASA/JPL-Caltech/ASU/MSSS**. Reconstruction: **Christian Tate / RPP, CC BY 4.0**. Its station record lists every camera frame, fitted pivot, orientation and calibration/display provenance. This is an independently processed research reconstruction, not a certified mission terrain product.

- The pinned original GLB preserves all **500,000 source terrain triangles**. The driveable mesh now retains **441,789 upper-ground faces**, removing **58,211** downward closures, long/vertical curtains and elevated reconstruction debris. Rendering uses **758,088 triangles** after conforming edge subdivision to at most 12 cm per edge, preserving each retained source triangle plane, winding and interpolated UVs. No gaps are filled. Collision uses the cleaned coarse triangles plus the same soil-offset field as rendering. The original source rover component is excluded.
- The **8192² RGB surface mosaic** retains the reconstruction’s camera registration, white balance, tone and exposure. It has approximate natural appearance, without false-colour/DCS or local enhancement. Upstream reconstruction texture fills and some occlusion artefacts remain; sampling/texture dimensions are not accuracy claims.
- The side panel retains the Mastcam-Z team’s [official natural-colour vertical photograph, sols 3 & 11](https://mastcamz.asu.edu/mastcam-zs-360-panorama-collection/), with source and credit. This reference projection is not a measured height map.
- Wheel contact now intersects the **exact visible upper-facing stereo triangles**, using a spatial index. Downward closure faces are excluded: the earlier grid could select the underside roughly 20 cm below the visible ground. The retained 10 cm raster is a coverage/minimap asset rather than the runtime collider. Each tilted tyre samples its full width and circular lower envelope; a majority of its footprint must have measured coverage. Tyres can bridge small gaps while every selected support remains on an actual triangle; no ground is invented.
- Coordinates are **local east/north/up metres relative to the fitted Mastcam-Z pivot**, not aeroid heights. The geographic landing coordinates are context only. This mesh is not falsely registered onto the separate orbital DTM.
- The distant photographic horizon is a direction-locked panorama from the capture station, not additional driveable 3D terrain. It provides visual context, with imperfect parallax away from that station.

The full NASA rover retains **199,309 triangles**, source materials/UVs and its 4096² texture atlas. A separate rig assigns the geometry to **11 rigid groups**: body, six wheels, two rockers and two bogies. Wheel centres and articulation pivots are estimated from the visualization asset. The solver maintains circular tyre support on the sampled terrain, solves the two side linkages, averages rocker pitch through the differential and rolls the chassis between sides. Corner steering uses Ackermann angles; middle wheels remain unsteered, and all six wheels rotate at their respective travel rates. Missing support or a suspension-limit failure stops the vehicle, including its heading and wheel rotation. Driving carries the previous contact solution forward through the axle/tilt iterations; the same cached pose drives both the visible mesh and shadow pass. Contacts are solved again when motion or simulated soil settlement changes the supporting surface.

The local site adds **illustrative soil traction, wheel tracks and a little settling dust**. Choose **Firm ground**, **Mixed regolith** (default), or **Loose sand**. These are uniform, user-selected soil assumptions, not a measured soil-strength map or classifications inferred from photograph colours. The same measured geometry supplies slopes and wheel support. A shear/normal-force limit, rolling resistance and direction-dependent uphill demand reduce ground progress while wheel rotation continues at the commanded rate. Above the holding limit, driving also drifts downhill; reversing reduces uphill demand. Releasing the controls or pausing applies the visualization’s parking brake. Time acceleration scales travel, without changing the traction/slip curve. Recorded regional route playback remains prescribed and has no inferred wheel-slip history.

This simplified response is motivated by [NASA’s description of sand, slopes, wheel slip and veering during Curiosity’s 23° climb](https://www.nasa.gov/missions/mars-science-laboratory/curiosity-rover/nasas-curiosity-rover-faces-its-toughest-climb-yet-on-mars/) and the [MSL engineering terrain guide](https://marsoweb.nas.nasa.gov/landingsites/msl/memoranda/MSL_Eng_User_Guide_v4.5.1.pdf). The chosen coefficients are illustrative, not calibrated for Perseverance or this site.

Ruts are now **actual geometric changes**, stored as a separate signed height-offset field on a 5 cm grid over the 50 m site. Both GPU terrain vertices and CPU wheel-contact queries use identical bilinear sampling of that field. The wheel-width floor compresses, shallow raised banks form beside it, and the same suspension solver lowers the rover onto the changed surface. In the flat-sand test the chassis settles about 1.4 cm at rest and driving leaves approximately 4 cm deep grooves. Sand has an illustrative 7 cm maximum depression; mixed regolith compresses less; firm ground creates no new deformation. Local curvature/roughness of the immutable source mesh reduces yielding on resolved rocks, without claiming a measured material classification. Unknown ground receives no deformation. Motion and spin increase compaction; existing deeper ruts remain. If the changed surface cannot support a valid six-wheel pose, the soil edit is rolled back.

This is a simple compaction and displaced-bank model, not a granular material or calibrated pressure-sinkage solver. The source GLB, heights and photographs remain unchanged. The fixed-size deformation field retains ruts for the current site session; **Reset drive & soil** restores the base surface. **Ruts view** looks down over the trail so the geometry is visible. The **Tread detail** toggle hides only the 30 cm wide grouser-mark overlays; geometric ruts and wheel contact remain active. Tread detail retains at most 8,192 strips with 48-grouser wheel spacing. At most 192 dust puffs spawn from supported tyres according to disturbed wheel travel and slip. Puffs grow slightly, drift close to the surface and fade in 1.2–2 seconds of display time; paused/stationary wheels emit nothing. Dust is an artistic near-surface approximation, without measured wind or a Martian atmosphere/particle solver. Separate **Tread detail** and **Dust** toggles hide their cosmetic overlays.

This remains **quasi-static kinematic contact with an approximate traction model**, not a validated dynamic simulation. It does not provide calibrated soil pressure/sinkage, granular flow, dynamic rollover, instrument safety or autonomous mission navigation. Small source geometry and sampling artefacts remain possible. The native renderer uses a 2048² directional depth shadow map and comparison filtering for the actual articulated rover silhouette and self-shadowing. The photographic terrain does not cast another shadow pass, avoiding doubled baked-in rock shadows. Small contact occlusion is added at the measured supports. The Sun direction is illustrative, not an ephemeris for the capture time.

Controls:

- **W/S** or **Up/Down:** drive/reverse. **A/D** or **Left/Right:** corner steering. Native mouse buttons also support driving.
- **Time ×:** 1–40×, default 10×. Base wheel speed is 4.2 cm/s; default exploration speed is 0.42 m/s. This acceleration is explicit rather than presented as normal rover motion.
- **Chase**, **Mast view**, **Overview**; drag to orbit and scroll chase distance. **Reset drive & soil** restores the base surface and measured start, east 8 m/north 5 m. **Ruts view** provides a higher view along the trail.
- **Drive over a measured rock** starts a slow side-view crossing of a real relief feature in the source mesh. **Pause/Resume** or **Space** pauses; WASD takes control. The route is hypothetical, not a recorded mission traverse, and the relief is not exaggerated. The course is stored in the site manifest.
- **Soil preset** changes the assumed traction. Telemetry shows slip, slope, wheel speed and ground speed. **Tread detail** and **Dust** toggle the cosmetic effects; **Reset drive & soil** clears ruts and their visual history.
- **Sun shadows** toggles the geometric shadow pass for comparison. **Wheel contacts** in native Starmaps displays the six contact locations. Telemetry reports the linkage angles and numerical contact residual (not terrain accuracy).

Build local assets from the repository root (requires the existing NASA rover bake):

```sh
.venv/bin/python tools/galaxy_atlas/build_mars_rover.py
.venv/bin/python tools/galaxy_atlas/rig_mars_rover.py
.venv/bin/python tools/galaxy_atlas/build_mars_stereo_site.py
.venv/bin/python -m unittest tools/galaxy_atlas/test_mars_stereo.py
cargo test -p starmaps-app --lib mars_
cargo run -p starmaps-app --release -- --mars-demo
node tools/galaxy_atlas/verify_mars_stereo_browser.cjs
node tools/galaxy_atlas/verify_mars_rock_course.cjs
node tools/galaxy_atlas/verify_mars_soil.cjs
node tools/galaxy_atlas/verify_mars_regolith.cjs
# Deterministic wheel/rock renders:
cargo run -p starmaps-app --release -- --mars-rock-position 4.7 --smoke-screenshot datasets/galaxy_atlas/native-verification/mars-rock-rear.png
node tools/galaxy_atlas/verify_mars_wheel_contact.cjs datasets/galaxy_atlas/native-verification/mars-rock-rear.json
```

Source and output hashes are recorded in `datasets/mars_demo/stereo/manifest.json` and `rover-rig.json`. Native/browser contact implementations use the same metre geometry. Tests cover six tyre supports on flat/sloping ground, a real measured rock approach, missing support, steering geometry and reverse wheel travel. Browser GPU verification exercises driving, steering, reverse, all cameras, reset and exact parent restoration; native captures audit mesh counts, source hashes and contact coordinates.

## Regional orbital mode

The retained regional orbital mode covers a **768 × 768 metre patch** centred at 77.45088573° E, 18.44462715° N, around Perseverance’s early drives. [USGS STAC product DTEEC_045994_1985_046060_1985_U01](https://stac.astrogeology.usgs.gov/api/collections/mro_hirise_socet_dtms/items/DTEEC_045994_1985_046060_1985_U01) supplies the stereo DTM, co-registered red-band orthophoto and figure-of-merit flags. Range reads acquire bounded Cloud Optimized GeoTIFF windows. Only the regional crops are retained, without downloading entire multi-gigabyte raster collections.

The source DTM’s nominal projected spacing is 1.0166 m. The enhanced demo keeps **769 × 769 measured height samples** at **0.9987 m local spacing**, and a **3072 × 3072 texture** at **25 cm/pixel**. East/north coordinates account for the Mars sphere and local longitude convergence; heights are metres relative to the **Mars aeroid**. Texture UVs and height sampling retain the half-cell registration. Vertical exaggeration remains **1×**. No image-derived displacement, noise terrain or invented rocks are added. Grid spacing is not an accuracy claim; source stereo interpolation, edits and artifacts remain possible. The published FOM visualization remains available as RGB for review, without decoding its colours as numeric quality flags.

The colour comes from the calibrated [HiRISE ESP_068426_1985 observation](https://www.uahirise.org/ESP_068426_1985), with complete colour coverage of this patch. The default is an **approximate visible-colour display**, using the measured red and blue-green bands. Blue is inferred using [HiRISE’s published display recipe](https://www.uahirise.org/pdf/color-products.pdf): 2 × blue-green − 0.3 × red. This is labelled **not calibrated true colour**. A common display exposure preserves relative colour variations; no universal orange tint is painted onto the map. All three original calibrated IR/red/blue-green source bands remain in the cached crop. The colour is registered against the controlled red orthophoto using a coarse shift followed by an affine fit from local features: 30 accepted tie points, about 0.71 m inlier RMS residual and 0.574 full-image high-pass correlation. The matrix, tie points and residuals are recorded in the manifest; fine luminance is supplied by the sharper ortho. Residual non-translational registration errors remain possible because the colour image is not itself a stereo-controlled ortho. Three tiny nodata image samples are filled from their nearest valid image samples, with the original missing-sample mask retained; no missing terrain heights are filled.

The clipped route contains **293 published positions over 845.8 m**, with original sol labels (14–126). It is sorted by mission clock, thinned at 1 m and stops at the crop boundary or a source gap exceeding 50 m. The rover now uses the [official NASA/JPL-Caltech full model](https://science.nasa.gov/resource/mars-perseverance-rover-3d-model/): **199,309 triangles**, source vertex normals, scene transforms, UV coordinates, and **15 texture images** packed into a 4096² atlas. Camera lenses, wheel treads, cables, panels and labels retain their source geometry/texture detail. Source artist scale is retained. The mobility rig is estimated from this visualization geometry, rather than calibrated engineering CAD.

- **Recorded route:** Follow/Pause or Space; scrub route position with the slider.
- **Free drive:** W/S or ↑/↓ to move; A/D or ←/→ to steer while moving. Motion stops at the measured patch boundary.
- **Camera:** drag to orbit, scroll to change chase distance; use Chase view or Terrain overview.
- **Speed:** 0.04–8 m/s demonstration speed, default 2 m/s; this accelerates exploration and does not reconstruct mission timing.
- **Reset drive:** return to the first recorded position. The minimap shows the same orthophoto, recorded route and current position/heading.

Native and browser terrain now use all **1,179,648 grid triangles** in a GPU scene with a shared depth buffer for terrain and rover. Perspective-correct UV interpolation, texture mipmaps and anisotropic filtering replace the native affine screen-triangle renderer. Rover materials have directional lighting, and the native ground has a restrained contact shadow. These lighting effects and the sky are illustrative. The underlying photo already contains orbital illumination, so its shading is mostly preserved. The initial camera is closer and angled to reveal the rover’s body, wheels and mast; orbit and overview controls are unchanged.

The terrain therefore retains the available metre-scale relief and 25 cm image detail close to the vehicle. It does not claim to resolve centimetre-scale surface shape. An alternative measured-detail source is the [PDS Navcam terrain-mesh archive](https://pds.nasa.gov/ds-view/pds/viewBundle.jsp?identifier=urn%3Anasa%3Apds%3Amars2020_navcam_ops_mesh): local stereo meshes would need frame/pose registration and gap handling before use as driveable patches. The local mode instead uses the publicly released Mastcam-Z RPP stereo reconstruction described above.

The regional orbital terrain does not resolve wheel-scale rocks. Loose soil, traction and sinkage require additional data or explicitly labelled approximations. Orbital imagery does not measure hidden rock surfaces. The demo adds no synthetic terrain or rocks. Colour provenance, registration limits and illustrative lighting are stated in the information panel. This is a feasibility demonstration, not a validated rover mobility simulator.

Acquisition and verification from the repository root:

```sh
.venv/bin/pip install -r tools/galaxy_atlas/requirements-mars.txt
.venv/bin/python tools/galaxy_atlas/acquire_mars_demo.py
.venv/bin/python tools/galaxy_atlas/upgrade_mars_terrain.py
.venv/bin/python tools/galaxy_atlas/build_mars_rover.py
.venv/bin/python -m unittest discover -s tools/galaxy_atlas -p 'test_fiction_mars.py'
cargo test -p starmaps-app --release --lib mars_drive
cargo run -p starmaps-app --release -- --mars-demo
# Initial route position for reproducible captures:
cargo run -p starmaps-app --release -- --mars-distance 100
python3 tools/galaxy_atlas/atlas.py serve --port 8773
# Open http://127.0.0.1:8773/?explorer=mars
node tools/galaxy_atlas/verify_fiction_mars_browser.cjs
node tools/galaxy_atlas/verify_mars_stereo_browser.cjs
.venv/bin/python tools/galaxy_atlas/verify_fiction_mars_native.py
```

Acquisition requires the cached NASA M20 traverse from `acquire_spacecraft.py`. `datasets/mars_demo/manifest.json` records product IDs, source URLs, CRS/bounds, scaling, sample-centre conventions, height/texture/source hashes, FOM visualization metadata and limitations. Tests compare stored heights to the scaled crop and every displayed route point to the original NASA coordinates. Browser verification checks actual route motion, elevation changes, free driving, camera controls, model/terrain loading and exact parent restoration.

Acquisition uses bounded COG windows for the DTM, red orthophoto and calibrated colour bands. The original NASA rover GLB is 11.7 MB; the full-detail runtime mesh is 12.6 MB, plus its 8.4 MB texture atlas. Product IDs, crop hashes, source band scales/offsets and colour registration remain in the manifest.
