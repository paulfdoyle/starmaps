# Photo-coloured volumetric galaxy models

Galaxies mode uses compact overview point models and an isolated 100,000-point volumetric model for each of the 503 retained HECATE galaxies. Clicking a point model, list row or photo card opens the model. Drag/arrows rotate the native view; drag rotates the browser view. Wheel zooms, **Reset model / R** refits the initial oblique view, **Observed angle** shows the north-up Earth orientation, and **Back to overview / Esc** restores the previous map. Original observations and alternatives remain in the information panel. Gaia stays separate.

New HECATE and SGA observations outside this prepared collection now preserve their registered photographic footprint and viewing angle, with a small bounded estimated line-of-sight thickness and 24,576-point selected detail; see the [3D shape review](galaxy_3d_shape_review.md). Their photographs remain in sky views and the inspector.

## Images

`atlas.py upgrade` attempts larger, original **1024 × 1024** survey JPEGs for all 500 non-priority galaxies. The original 512px observations are retained. The three Local Group priorities retain their reviewed full ESO/ESA-Hubble images.

- [Legacy DR10 grz](https://www.legacysurvey.org/dr10/description/) explicitly uses g/r/z rather than the default four-band colour mapping. Its northern imaging is the documented DR9 coverage. A larger server rendition offers more display samples; it is not a new observing campaign or a guarantee of sharper seeing.
- [CDS HiPS2FITS DSS2 colour](https://alasky.cds.unistra.fr/hips-image-services/hips2fits) supplies a photographic alternative when strong chromatic patches or missing coverage prevent a useful Legacy rendition. An automatic D25-ellipse colour score selects the initial source; footprint, blank and severe colour checks can try the other survey. This is display QA, not expert vetting of every object. A failed upgrade retains the earlier observation and is reported as retained, not upgraded. The diffuse IC 1613 and NGC 2403 frames have recorded visual reviews of an automatic grey-fill false positive; each bounded exception applies only to its exact SHA-256 JPEG in `reviewed_image_qa.json`, without weakening general footprint checks.
- Five reviewed, unannotated [ESA/Hubble](https://esahubble.org/) screen renditions are available for **M51**, **NGC 1300**, **M81**, **M101** and **Sombrero**. Four are preferred model textures. M101 remains an inspector-only alternative: its publisher pointing/FOV predicts the nucleus at UV (0.757, 0.240), inconsistent with the visible nucleus near the centre. Its model retains the registered survey image until independent astrometric registration is available. Their wider survey observations remain selectable. These are finite bright-disc fields, not complete halo surveys; M101 combines Hubble and ground-based imaging. The registry records full credit, bands, pointing, field, orientation and coverage from each publisher page.

A final visual gallery review also preferred DSS2 for M33, NGC 253, NGC 300 and NGC 2403, whose Legacy renditions showed strong colour/coadd artefacts. These per-PGC choices are recorded in `reviewed_survey_preferences.json`.

Publisher records: [M51 heic0506a](https://esahubble.org/images/heic0506a/), [NGC 1300 opo0501a](https://esahubble.org/images/opo0501a/), [M81 heic0710a](https://esahubble.org/images/heic0710a/), [M101 heic0602a](https://esahubble.org/images/heic0602a/), [Sombrero heic2506a](https://esahubble.org/images/heic2506a/). Only small screen JPEGs are downloaded, never the enormous full mosaics.

Every observation has a source URL, original JPEG hash, dimensions, retrieval time, band/coverage, full credit, source policy and individual terms. Previous and new originals remain unchanged. The primary 512px gallery rendition preserves aspect ratio, adding padding when necessary.

## Rights and acknowledgements

Legacy image credit is **Legacy Surveys / D. Lang (Perimeter Institute)**, under its [CC BY 4.0 policy](https://www.legacysurvey.org/acknowledgment/). The ESO and ESA/Hubble renditions retain their publisher-specific full CC BY 4.0 credit lines.

CDS DSS2 credit is **Digitized Sky Survey - STScI/NASA, Colored & Healpixed by CDS**. Its [DSS terms](https://archive.stsci.edu/dss/faq.html) permit research, teaching and non-profit software use with acknowledgment; commercial reuse requires licensing. DSS2 images are **not** given a blanket CC BY licence. Both viewers show the selected observation's terms, and each derived model carries the terms of its source image.

## From a photograph to a 3D model

`image_models.py` builds a registered grid using the cutout's TAN pointing and field, or approximate TAN registration from publisher metadata. A press-image registration is not calibrated FITS astrometry. Catalogue centres, distances and measurements are unchanged.

The RGB comes from the source JPEG. A separate greyscale alpha mask removes estimated sky, softly limits the D25 footprint, fades image edges and conservatively suppresses compact peaks away from the core. It does not identify all foreground stars or assign companions to galaxy membership. This mask changes only the model display; original observations remain available.

The active renderer samples **100,000 small coloured points** for the selected galaxy. Sampling probability follows masked source light; RGB comes directly from the selected model-reference JPEG, without a synthetic galaxy palette. The original observation dropdown is independent: changing the panel photo does not silently change the model geometry.

HECATE PA and inclination guide approximate disc deprojection. Runtime inclination is capped at 80° to bound edge-on amplification. A thin disc with continuous Gaussian thickness (0.026–0.038 of D25 radius) and a 12% thicker component (0.085 radius) surrounds a rounded central bulge. Bulge scale follows morphology; ellipticals use a spheroid and irregulars use a clumpy volume. Depth samples are continuous, with bounded three-sigma tails. A soft outer D25 taper limits distant contaminants. Foreground-star rejection remains imperfect; image structure does not prove galaxy membership.

**No astronomical photographs or emissive shells are rendered as scene surfaces.** The overview uses adaptive point clouds; the separate sky-position view uses compact catalogue markers. Selecting a point model, marker, list row, quick link or photo card opens one isolated point cloud, initially fitted at an oblique angle. Drag rotates the camera around fixed geometry, wheel zooms, **Reset model / R** restores that initial angle, **Observed angle** shows the north-up Earth orientation, and **Back to overview / Esc** restores the previous overview camera. Search filters the list without flying the camera on each keystroke. A point-size control changes pixel size, not physical galaxy dimensions. Photos stay in the information panel and Photos tab.

Source-registration assets in `models/` consist of a lossless alpha PNG, preview/detail gzip-compressed `.gmesh` grids and provenance JSON. These cached grids were originally generated for an earlier mesh renderer. The point sampler uses only their registered image-plane coordinates and mask; it discards their old line-of-sight depth/thickness and does not render their triangles or layers. The `GMSH2` binary has a bounded header and signed-16-bit base position/thickness values. Loaders check safe paths, dimensions, hashes, decompressed size and bounds, and require the source JPEG to be an attributed observation of the same galaxy. No new asset download is needed for the point renderer. A 1,536-point source preview is prepared for each galaxy. Nearby overview models and selected detail load on workers; at most four dense overview clouds and one selected cloud are retained.

Both viewers sort selected points by camera depth and use orthographic close-up projection. Catalogue centres and D25 dimensions remain unchanged. Near side, intrinsic thickness, unseen surfaces and companion depths are estimated, not measured. The points are light samples, not identified individual stars; this is a static visualization, not an N-body or radiative-transfer simulation. Added depth means the point-cloud projection is an approximation to the photograph, not a pixel-exact reconstruction.

## Smooth camera navigation

Clicking an overview model, list row or photo card starts a **2.5 second** eased approach. Zoom changes logarithmically, orientation follows a shortest-path quaternion rotation, and the framing keeps the chosen galaxy in view while it moves towards the centre. Perspective blends continuously into the orthographic inspection projection. Nearby models fade away while the selected point cloud gains detail.

**Back to overview**, the **Overview** tab and **Esc** animate from the current inspection pose to the exact saved overview target, zoom and rotation. The bookmark survives inspection orbit/zoom and switching between galaxies. Esc during an approach reverses from the currently displayed pose; a different galaxy retargets from that pose. Canvas orbit/zoom pauses during the short flight. Explicit Photos, Sky positions, All galaxies or Local Group navigation cancels motion cleanly. Reset model and Observed angle also ease to their poses.

Native captures wait until camera motion and detail loading settle. Their JSON sidecars include camera traces, perspective blend and transition state. Browser checks sample intermediate frames on both legs, rotate the inspection camera before returning, reverse an interrupted approach and retarget to another galaxy. The camera math has independent endpoint, orthonormality, half-turn, projection and state-level return tests.

## Milky Way reference and default orbit centre

The overview includes a separate **100,000-point Milky Way reference**, with the same adaptive point-count thresholds as the external galaxies and a share of the existing 240,000-point frame budget. Its physical radius is fixed at **0.015 Mpc (15 kpc)**, with **no model-size visibility boost**. A small gold locator identifies the Galactic Centre when the whole disc is unresolved; the reticle shrinks when the point cloud resolves. The Sun gets its own marker when the disc spans more than 35 pixels. This illustrative reference is not added as a fabricated HECATE row: the catalogue still has 503 observed external galaxies and 1,014 original observations.

The initial overview, **All galaxies / reset**, **Local Group**, and **Milky Way & Clouds** use the **Galactic Centre as their orbit target**. Local Group includes Andromeda and both Clouds; Milky Way & Clouds gives a closer common-scale view of our galaxy and its satellites. Wheel zoom preserves this pivot and galaxy-mode panning is disabled; returning from external-galaxy inspection restores the exact preceding target, orientation and zoom. All source coordinates remain Sun-centred equatorial J2000/Mpc. Neither the catalogue nor Gaia positions are translated.

Adopted reference parameters:

| Property | Adopted value / provenance |
|---|---|
| Bright stellar disc diameter | 30 kpc, rounded from the approximately 100,000-light-year disc described in [ESA’s guide](https://www.esa.int/articles/about-us/directorates/science/gaia/guide-to-our-galaxy). A reference stellar disc size, not a sharp measured edge or stellar/dark halo boundary; external catalogue sizes use D25 and therefore do not define exactly the same boundary. |
| Centre | Existing shared Galactic reference: 8.2 kpc along Galactic longitude/latitude (0°, 0°). A rounded value consistent with [GRAVITY’s 8.178 kpc measurement](https://arxiv.org/abs/1904.05721); the small solar height and centre/plane offsets are neglected at this scale. |
| Disc orientation | Shared fixed ICRS↔Galactic rotation from `starmaps-core`; the disc lies in the Galactic XY plane, normal along Galactic north. Geometry never rotates to face the camera. |
| Bar orientation | 27° to the Sun–centre line, near end at positive Galactic longitude, informed by [MPE’s stellar structure review](https://www.mpe.mpg.de/6327456/StellarStructure). |
| Illustrative light distribution | Exponential radial scale 2.6 kpc; Gaussian thin/thick disc widths 0.15/0.645 kpc; rounded bulge and elongated bar with finite depth. These are rendering assumptions, not a fit to Gaia or a dynamical simulation. |
| Arms and colours | Schematic four-arm enhancement (13° pitch) over a smooth disc; warm bulge/bar, neutral disc and some blue arm light. No whole-galaxy external photograph exists from our position; these colours and arm phases are estimates, unlike the photo-sampled external models. |

A dashed link joins the Galactic Centre to the selected external galaxy. The persistent card now shows **selected galaxy → Galactic Centre** direction in the current camera axes and the corresponding Cartesian separation, rather than relabelling the catalogue’s Sun-based distance as a centre distance. The right information panel retains its original **distance from Earth** and real observed photographs. The direction card remains during the 2.5-second approach/return and inspection. The separate Milky Way (Gaia) mode continues to show measured stellar data.

## Adaptive overview detail

The overview uses the same fixed-orientation point volumes, with detail chosen by projected D25 diameter. Very small galaxies receive a visibility boost to 3–9 logical pixels across, reduced in crowded regions using nearest-neighbour spacing. Once D25 is resolved, its physical size takes over; the boost never changes catalogue centres or stored dimensions. Original photographs remain in the information panel and Photos.

| Projected model diameter | Requested points |
|---|---:|
| Under 14 px | 96 |
| 14–32 px | 384 |
| 32–64 px | 1,536 |
| 64–128 px | 6,144 |
| 128–256 px | 24,576 |
| 256 px and above | 100,000 |

A frame has a **240,000-point overview budget**. Larger screen footprints receive upgrades first, while all visible models keep a small baseline. A bounded worker/cache holds at most **four** dense overview models; the preview remains visible during refinement. Model prefixes are deterministic within each source resolution. Points are depth-sorted within the displayed prefix, so changing detail does not select just the farthest surface points.

Wheel zoom preserves the orbit pivot: the Galactic Centre in the overview, the selected galaxy centre during inspection, and the Sun in the nearby Gaia view. Drag rotates fixed world geometry around that pivot. Panning is disabled to keep rotation centred consistently. Click a model or list row to open the isolated 100,000-point inspection view. **Back to overview / Esc** restores the exact previous overview target, zoom and rotation. **All galaxies** resets the full overview; **Local Group** fits the nearby catalogue.

## Rebuild and verification

```sh
.venv/bin/python -m pip install -r tools/galaxy_atlas/requirements.txt
# Explicit, resumable acquisition, reviewed images, model generation and publication:
.venv/bin/python tools/galaxy_atlas/atlas.py upgrade
# Local-only publication from completed acquisition caches:
.venv/bin/python tools/galaxy_atlas/upgrade_atlas.py publish
.venv/bin/python tools/galaxy_atlas/atlas.py verify
.venv/bin/python -m unittest discover -s tools/galaxy_atlas -p 'test_*.py'
cargo test --release --locked --offline -p starmaps-app --lib
.venv/bin/python tools/galaxy_atlas/verify_native.py
# With the local companion server running and Playwright installed:
node tools/galaxy_atlas/verify_browser.cjs
```

A base `atlas.py build` rebuilds the selected base catalogue; follow it with `atlas.py upgrade` to reapply larger cached images and image-based models. `atlas.py enrich` preserves existing upgraded images, model metadata and alternatives. Acquisition uses at most two workers per job, requests start at least two seconds apart, and survey Retry-After cooldowns are respected. Storage is bounded to **768 MiB** with a **20 GiB** free-space floor; no persistent download service is installed.

`image-quality-progress.json` records every attempt and retained original; `quality-upgrade.json` and the manifest report the final counts and preferred sources. `verification.json` checks the database, export, original images and model assets. Source-asset unit checks independently recover observed UV from the cached registration grids. Runtime tests separately check deterministic source colours, 100,000 samples and continuous nonzero disc/bulge depth; they do not claim pixel-exact 3D reconstruction. Native GPU captures independently check catalogue/model projection and physical D25 radii; browser checks cover actual camera orbit/zoom, click focus, return/reset, source switching, filtering and offline requests. `quality-preservation.json` records comparison with the pre-upgrade catalogue and original images.

## Current viewer evidence

The active point renderer is checked in `datasets/galaxy_atlas/volumetric-review.json`: 46 Rust library tests, two native navigation-state tests, 24 Python data tests, eight native galaxy GPU captures plus a Current-star regression, and browser interaction checks across all 503 records. Native point/centre projections are independently recomputed; continuous volume tests are separate from source-grid registration tests. Direct native interaction also checked rotation to edge-on, reset, observed angle, search, whole-row selection and Escape return.

![Adaptive native point-model overview](../datasets/galaxy_atlas/native-verification/galaxies.png)

![Photo-coloured M51 point model with the real photo in the information panel](../datasets/galaxy_atlas/native-verification/review-m51.png)

Adaptive overview evidence is in `datasets/galaxy_atlas/overview-lod-review.json`. A browser wheel/orbit/click/return sequence increases M31 from 384 to 100,000 points while retaining its pointer position and verifies exact return to the zoomed/rotated overview. Native interaction separately checked the same zoom/refinement, click and return flow. Before the Milky Way reference was added, the full overview’s 503 external models drew 48,288 points; original observations and Gaia inputs remain unchanged.

![Zoomed overview model before entering isolated inspection](../datasets/galaxy_atlas/verification/overview-zoom.png)

Smooth-flight evidence is recorded in `datasets/galaxy_atlas/flight-navigation-review.json`, with native GPU camera traces for M31/LMC/SMC/M51/NGC1300, sampled browser approach/return frames, interrupted-flight reversal and retargeting checks. The browser has no viewing-time external requests. Direct native interaction also checked approaching M31, rotating the model and returning to the original full overview with Esc.

Slower-flight and home-reference checks are recorded in `datasets/galaxy_atlas/milky-way-context-review.json`. Browser approach/return timings exceed 2.4 seconds, the locator remains visible during both legs and inspection, and its direction changes with orbit. Native and browser M31 direction vectors independently agree to floating-point tolerance. Direct native checks include the gold origin marker, Local Group link to M31, slower approach and return, and persistent close-up reference.

Milky Way point-reference evidence is recorded in `datasets/galaxy_atlas/milky-way-model-review.json`: 51 library checks, 3 native navigation checks, 8 native GPU scenarios with independent projections, and 18 browser checks. Browser captures show the Clouds alongside the physical-size disc and refinement from 24,576 to 100,000 points. Direct native checks cover centre-pivot rotation, Local Group with Andromeda, LMC approach and exact return to the Milky Way/Clouds overview.

### Inspecting the Milky Way

Click the Milky Way point cloud or its central locator to take the same **2.5-second smooth approach** as the external galaxies. The whole 100,000-point volume is available immediately, with point detail increasing during flight. Drag/arrows orbit the Galactic Centre, wheel zooms, and **Reset model / R** refits the initial oblique view. The Sun/Solar System marker remains at its fixed Sun-centred coordinate `[0,0,0]`, drawn above the points, and becomes an edge indicator when outside the view. Its world position does not change as you orbit. There is no “Observed angle” action for this illustrative whole-Galaxy reference.

**Back to overview / Esc** takes a 2.5-second return to the exact saved target, zoom and orientation, including zoomed or rotated overviews. Esc during the approach reverses to the same bookmark. The Milky Way has its own reference-information panel, rather than inheriting the last selected external galaxy’s photographs or distance. External galaxy selections still show their original observations. Native smoke verification can open this target with `--inspect-id MilkyWay`.

Inspection evidence: `datasets/galaxy_atlas/milky-way-inspection-review.json` records 51 library checks, 4 native navigation checks, 9 native GPU scenarios (including independent Sun/model projection), and 19 browser checks including actual Milky Way click/orbit/zoom, persistent off-screen Sun, exact return and interrupted-approach reversal. The existing external galaxy flow and stellar-input preservation checks pass.

## Sun → nearby Gaia → Milky Way → overview

Click the gold **Sun marker** in the Milky Way model to smoothly approach **23,702 actual Gaia sources within 50 pc**. The transition fades the illustrative whole-Galaxy reference and reveals the fixed catalogue positions; it does not turn model particles into measured stars. The Sun becomes the local orbit centre. The scene uses the existing verified nearby-core data and parallax policy, ICRS axes and static J2017.5 TCB positions, with no epoch propagation. BP–RP supplies approximate display colours. This quality-selected subset is not a complete census, and it does not alter the separate Gaia mode, its acquisition, or its source catalogue.

Scroll **out** beyond 1.6 times the fitted span to start the same 2.5-second parent return. From nearby Gaia this restores the exact preceding Milky Way camera/zoom; scrolling out again restores the original galaxy overview. From an external galaxy, outward scrolling returns to its saved overview too. Back buttons and Esc remain available, including reversing an unfinished approach. Overview wheel zoom keeps the Galactic Centre fixed instead of drifting the orbit pivot towards the pointer. Inspection orbits stay on the selected galaxy; local Gaia orbits stay on the Sun. If the Sun is entered directly from the overview, a fitted Milky Way parent is saved between it and that exact overview.

The local snapshot is generated without downloads or source mutations:

```sh
.venv/bin/python tools/galaxy_atlas/export_gaia_names.py
cargo run --release --locked --offline -p starmaps-app --bin export-nearby-gaia
```

`datasets/galaxy_atlas/nearby-gaia.json` preserves source IDs as strings, positions in pc, distances, G magnitudes, display colours and the verified source provenance. The adjacent manifest records its SHA-256 and source-cache hash. Both viewers verify the snapshot hash, bounds and membership; rendering converts pc to Mpc without changing stellar positions. Native smoke verification opens it with `--inspect-id Sun`. Nested navigation/state and independent Gaia-point projection checks are included in the existing verification commands. Evidence is recorded in `datasets/galaxy_atlas/sun-gaia-navigation-review.json`.

## Individual Gaia star inspection

Click an actual Gaia point to approach it, or use the separate **Find a Gaia star** list to search names and exact source IDs. Hover labels identify the nearest point within 8 screen pixels. Selecting or retargeting a star keeps the original Sun-neighbourhood bookmark. The 2.5-second approach centres rotation on the source's unchanged ICRS position. When a published radius exists, both viewers fit a close-up at 3.2 times that physical radius. Otherwise native inspection fits a 0.8 pc view radius and the browser a 0.9 pc half-span, retaining an unresolved point. Missing radii and temperatures are never inferred from colour.

The side panel provides the full Gaia source ID, published host/catalogue names when available, pc/light-year distance, RA/Dec, G/BP/RP magnitudes, corrected parallax and its formal error, formal distance sigma and the source review allowance. Missing properties stay unavailable. Planet names appear only from explicit links in the existing verified local database. Static epoch J2017.5 TCB and distance-policy provenance remain visible.

Names come from the verified read-only `data/processed/star-database/catalogues.duckdb`: only `archive_host_identifiers.catalogue_id='gaia-dr4'` with evidence `NASA pscomppars.gaia_dr4_id`, joined by exact planet name to `planet_measurements`. There is no positional or cross-release identity assumption. `nearby-gaia-names.json` records those links and the database descriptor hash; the bounded snapshot embeds names for 361 of its 23,702 sources. Others retain their exact Gaia designation. IDs stay decimal strings to preserve all 64 bits. Proxima Cen is source `5853498713190525696`, at 1.301939 pc in this source policy.

Outward scrolling beyond 1.6 times the fitted span returns **star → Sun neighbourhood → Milky Way → original galaxy overview**. Each flight restores the exact saved position, zoom and orientation; retargeting a second star does not replace the Sun bookmark. Back buttons, Esc and the gold Sun indicator also return from a star to the Sun. An unfinished star approach can reverse smoothly. Rendering retains the same real Gaia point positions throughout. Native smoke verification accepts `--inspect-id Gaia:5853498713190525696`.

## Stellar appearance and physical close-up scale

The same bounded sample now contains **359 published radii** and **360 effective temperatures**. The exporter reads `st_rad`, `st_teff`, their asymmetric errors, reference links and published spectral types from the verified local NASA Exoplanet Archive PSCompPars table, through the same explicit Gaia host-ID associations. Only finite positive values with limit flag zero are usable. Distinct published candidates are selected deterministically by smallest complete fractional uncertainty, then reference/value/planet identity; values are never averaged. Ambiguous multiple-host identities receive no radius or temperature. Missing values stay missing. See [NASA column definitions](https://exoplanetarchive.ipac.caltech.edu/docs/API_TD_columns.html).

Physical geometry uses **695,700 km per nominal solar radius**, converted to Mpc ([IAU 2015 Resolution B3](https://www.iau.org/static/resolutions/IAU2015_English.pdf)). Camera fitting changes with the radius; there is no inflated stellar radius in the scene. The panel retains the numerical radius, errors, temperature, spectral type and original publication links. The browser uses a close, source-centred camera and a unit-sphere mesh scaled by this radius, avoiding loss of precision from putting a tiny star in a float32 point buffer. Native drawing projects an analytic spherical photosphere in double precision. Source positions remain unchanged.

For stars with a valid published temperature, colour integrates a Planck spectrum from 380–780 nm in 5 nm steps, using the [Wyman–Sloan–Shirley CIE 1931 fits](https://www.jcgt.org/published/0002/02/01/), then linear sRGB conversion, exposure normalization and sRGB encoding. This is a visible blackbody approximation, not an observed colour photograph or an atmosphere model. Without temperature, a continuous Gaia BP–RP display ramp replaces the former seven colour bins; it does not create an effective temperature or spectral class. Without colour data, the point is neutral. G magnitude remains information and does not set physical radius; display exposure/point visibility is not calibrated photometry.

Selected stars transition from point to sphere as their physical projected radius grows from **1.5 to 4 pixels**, with a smooth fade. The emissive surface has limb darkening (`I(µ)/I(1)=0.4+0.6µ`), subtle fixed three-dimensional granulation and a faint display bloom. These texture, limb and glow choices are illustrative, with no invented measured sunspots, flares, stellar rotation period or spin axis. Surface texture stays attached while orbiting; there is no day/night terminator. Unmeasured radii retain only a round stellar point. Only one selected photosphere is rendered, keeping the 23,702-source overview inexpensive.

Proxima Cen currently uses the exact linked published estimates **0.141 ± 0.021 R☉** and **2,900 ± 100 K**, reference Suárez Mascareño et al. 2025, and approximate sRGB `[255,182,103]`. The smooth return stack remains star → Sun → Milky Way → the original galaxy overview. Geometry, not point size, carries the published radius.

Generation still uses `export_gaia_names.py` (now also exporting attributed physical parameters), followed by `export-nearby-gaia`. Focused native captures include a cool measured star, a hotter measured star and a source without radius. Browser tests check physical radii, actual point-to-photosphere transitions, unknown-radius behaviour and all parent returns. Source database, Gaia cache and original galaxy collection remain unchanged by generation.

Planetary systems now use the same physical scene and smooth camera stack. Planet-hosting stars with orbital distances open a system view; click a planet locator or list entry to inspect it, and scroll out to the exact saved system, Sun, Milky Way and galaxy overview. Published values, archive-calculated radii and missing data remain distinct. See [planetary systems](planetary_systems.md) for controls, the 596-planet sample, source limitations and verification commands. Use `--galaxies-catalogue illustrated` to select this atlas explicitly.
