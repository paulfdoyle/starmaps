# Galaxy Atlas

Current point-model quality, controls, sources and rebuild steps: [image-based galaxy models](../../docs/galaxy_image_models.md).

A local browser companion for the **503-galaxy collection**, also available as the separate **Galaxies** mode in native Starmaps. It uses a SQLite database and locally cached survey images; normal viewing makes no external requests.

From the repository root:

```sh
# The prepared collection is in datasets/galaxy_atlas.
.venv/bin/python tools/galaxy_atlas/atlas.py serve --open
# Open http://127.0.0.1:8766 if the browser does not open automatically.
```

Requires Python 3.10+ and a browser with WebGL. Serving the prepared database uses only Python's standard library. The importer/verifier additionally uses Pillow and NumPy, already available in this repository's environment. A separate environment can install `tools/galaxy_atlas/requirements.txt`.

```sh
# Verify the local database, coordinate distances and every image checksum:
.venv/bin/python tools/galaxy_atlas/atlas.py verify
# Rebuild reproducibly; verified local cutouts are reused:
.venv/bin/python tools/galaxy_atlas/atlas.py build
# Upgrade all galaxy images and bake registered meshes (resumable):
.venv/bin/python tools/galaxy_atlas/atlas.py upgrade
# Use another local port if necessary:
.venv/bin/python tools/galaxy_atlas/atlas.py serve --port 8767
# Geometry, import, native-value preservation and HTTP path isolation:
.venv/bin/python -m unittest discover -s tools/galaxy_atlas -p 'test_*.py'
```

Optional UI checks are in `verify_browser.cjs` and require Playwright. With the local server running, run `node tools/galaxy_atlas/verify_browser.cjs`; set `PLAYWRIGHT_MODULE` to a nonstandard installed module path and `ATLAS_BROWSER_EXECUTABLE` if using an existing browser binary. The check saves desktop/mobile screenshots and a JSON report in `datasets/galaxy_atlas/verification/`.

The build is deliberately limited to at most 1,000 rendered galaxies (503 by default), two simultaneous image requests, a 768 MiB total data allowance and a 20 GiB free-space floor. The full source CSV is about 85 MiB; the prepared images are a much smaller subset. No background downloader is installed. Builds publish verified checkpoints every 100 objects; metadata records the requested count and whether acquisition is complete. Resuming never publishes a smaller intermediate checkpoint than the current collection. A rerun reuses exact-request blank/footprint rejection records; pass `--retry-rejected` to recheck them after a survey change. HTTP 429/503 responses pause all image requests using Retry-After (60 seconds when absent), and remain retryable. Requests start at least two seconds apart with at most two workers. A service/footprint change can change the accepted subset; `manifest.json` and the raw source hash identify each completed build.

## Explore

- **Overview:** compact volumetric point models with adaptive detail (96–100,000 points); drag to orbit the Galactic Centre, wheel to zoom around that fixed pivot; click a model or list row for a 2.5-second approach to its isolated 3D point model.
- **Sky positions:** catalogue directions seen from Earth; wheel changes the field of view.
- **Photos:** browse the real photographs and their credits; click a card to inspect its galaxy.
- **M31 / LMC / SMC** open the nearby galaxies directly. **Local Group** fits the nearby catalogue and **All galaxies** clears filters. Search filters without moving the camera.
- In a selected model, drag to rotate, wheel to zoom, **Reset model / R** to restore its oblique fit, **Observed angle** for the Earth-view orientation and **Back to overview / Esc** to smoothly restore the exact previous overview camera. Esc reverses an approach in progress. Point size affects pixels, not physical dimensions.
- The information panel retains original observations, alternatives, per-photo terms, morphology, coordinates, distance method/interval, D25 diameter and source links. **Sources & how to read this** includes database downloads.

The selected galaxy uses **100,000 photo-coloured volumetric points**, with continuous disc thickness and a rounded bulge; ellipticals and irregulars use corresponding volumes. There are no photo surfaces in the map. Source registration grids and masks guide point sampling, but their earlier mesh layers are not rendered. Depth and membership remain estimates, not measured stars or an N-body simulation.
See the [database/source review](../../docs/galaxy_database_review.md) for missing-neighbour fixes, image-source comparisons, RC3 provenance and modelling limits.

## Files and later integration

All generated files live in `datasets/galaxy_atlas/`:

| File | Purpose |
|---|---|
| `galaxies.sqlite3` | Authoritative sample database; `galaxies`, `images`, `metadata`, `galaxy_details`, and `render_galaxies` view |
| `galaxies.csv`, `galaxies.json` | Portable export, including physical coordinates and local image references |
| `manifest.json` | Selection, source hash, rejected candidates, coordinate contract and image-use policy |
| `images/pgc-N.jpg` | Original Legacy cutout or recorded square display crop of the reviewed outreach photo |
| `images/observation-ID.jpg` | Unchanged original ESO/ESA-Hubble publisher rendition |
| `images/pgc-N.json` | Request URL, field of view, retrieval time, hash, attribution and automatic checks |
| `raw/HECATE_v1.1.csv` | Pinned, unchanged source catalogue |
| `verification.json` | Local database/image verification result |
| `verification/` | Browser verification evidence and screenshots |

The SQLite `render_galaxies` view plus PGC-linked `galaxy_details` are the integration boundary. Coordinates use **Mpc**, not the star viewer's parsecs. `x_mpc` points to RA 0h/Dec 0°, `y_mpc` to RA 6h/Dec 0°, and `z_mpc` to the north celestial pole. The renderer applies only a right-handed display rotation `(x,z,-y)` to put north upward. Input coordinates are HECATE J2000, approximated as ICRS at this scale. Distances are native HECATE estimates; no missing distance is invented, and no new Hubble-law distance is calculated. `physical_diameter_kpc` is a labelled small-redshift Euclidean estimate from D and D25.

Use the stable integer PGC identity for joining, with explicit provenance for any future crossmatch. Keep galaxy distances, image rights, uncertainties and selection separate from Gaia star records. The native Starmaps Galaxies mode now loads this portable export, verifies it and its images, and renders it with its own Mpc camera. It never inserts galaxies into the star catalogue or changes Gaia acquisition. See [native Galaxies mode](../../docs/galaxies_mode.md).

See [source research and scientific limits](../../docs/extragalactic_atlas.md).

## Credits

Catalogue: HECATE v1.1, [Kovlakas et al. (2021)](https://arxiv.org/abs/2106.12101), incorporating HyperLEDA and NED-D measurements. Full field definitions: [HECATE](https://hecate.ia.forth.gr/catalog.php).

Images: **Legacy Surveys / D. Lang (Perimeter Institute)** — [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), under the [Legacy Surveys image-use policy](https://www.legacysurvey.org/acknowledgment/). The scene's radial edge fade is a display alteration; original JPEGs are retained. The complete scientific-publication acknowledgment is linked from the policy page and should accompany a paper using these data.

Viewer: Three.js **0.170.0**, MIT licence, vendored locally with its licence and provenance so the viewer runs offline. No telemetry, remote fonts or CDN dependencies are used at runtime.

Morphology enrichment uses [RC3 via HEASARC](https://heasarc.gsfc.nasa.gov/W3Browse/all/rc3.html), with 501 PGC/position matches. Original [ESO](https://www.eso.org/public/copyright/) and [ESA/Hubble](https://esahubble.org/copyright/) images retain their individual CC BY 4.0 credit lines, band and coverage notes. Run `atlas.py enrich` to re-export details without rebuilding the base collection.

DSS2 images supplied by CDS retain **Digitized Sky Survey - STScI/NASA, Colored & Healpixed by CDS** attribution and [DSS research/teaching/non-profit terms](https://archive.stsci.edu/dss/faq.html), not CC BY. See the linked model guide for source selection, reviewed Hubble fields, masking, registration, limitations and generated assets.

The overview now includes an adaptive point-based Milky Way reference: a 30 kpc stellar disc in the Galactic plane, centred 8.2 kpc from the Sun. Initial/reset and Local Group views orbit the Galactic Centre. **Milky Way & Clouds** opens a closer comparison; the Sun is marked separately when resolved. The bar, arms, thickness and colours are illustrative. The gold locator/card now refers to the Galactic Centre, with its Cartesian separation from the selected galaxy. See the [model assumptions and sources](../../docs/galaxy_image_models.md#milky-way-reference-and-default-orbit-centre).

Click the Milky Way point cloud to inspect its 100,000-point 3D reference. The 2.5-second approach/return preserves your overview; drag rotates around the galaxy centre, wheel zooms, and scrolling outward restores the parent view (Esc also returns). The Sun stays marked at its fixed position, with an edge indicator when outside the view. The Milky Way has a separate reference-information panel; external galaxy photographs remain available on their selections.

The gold Sun marker now opens a smooth drill-down into 23,702 verified Gaia sources within 50 pc. Scroll outward to restore the saved Milky Way view, then outward again for the same galaxy overview; Esc is optional. Overview rotation stays centred on the Galactic Centre, selected-galaxy rotation on that galaxy, and local Gaia rotation on the Sun. The separate Gaia mode/source files are preserved. Rebuild name links with `.venv/bin/python tools/galaxy_atlas/export_gaia_names.py`, then the bounded local snapshot with `cargo run --release --locked --offline -p starmaps-app --bin export-nearby-gaia`; see `docs/galaxy_image_models.md` for coordinate, source and verification details.

Click an individual Gaia point, or use **Find a Gaia star** to search its name or exact source ID. Selection smoothly approaches that star and makes it the orbit centre. The side panel shows its Gaia designation, published names where available, distance in pc/light-years, coordinates, G/BP/RP photometry, parallax and uncertainties, with linked planet names where the local database provides them. Scroll outward to return **star → Sun neighbourhood → Milky Way → the same galaxy overview**; each level restores its saved position, rotation and zoom. Each approach/return takes 2.5 seconds. Back buttons and Esc also work, including reversing an approach. Names are available for 361 of these sources through exact existing NASA Exoplanet Archive Gaia-ID links; the rest use their Gaia IDs. Distant stars remain round points. For 359 sources with a published radius, selection approaches a physically sized, emissive photosphere; 360 sources have published temperatures for approximate visible colour. Other colours smoothly interpolate Gaia BP–RP, and stars without a radius stay unresolved. Surface granulation and display glow are illustrative.

Planetary systems now use the same physical scene and smooth camera stack. Planet-hosting stars with orbital distances open a system view; click a planet locator or list entry to inspect it, and scroll out to the exact saved system, Sun, Milky Way and galaxy overview. Published values, archive-calculated radii and missing data remain distinct. See `docs/planetary_systems.md` for controls, the 596-planet sample, source limitations and verification commands. Use `--galaxies-catalogue illustrated` to select this atlas explicitly.

The Sun neighbourhood also contains our eight-planet Solar System. Click the Sun again or **Visit our Solar System**, then a planet marker/list entry. **Inner planets** fits Mercury through Mars at unchanged physical scale. Planet, system, Sun-neighbourhood, Milky-Way and overview cameras return smoothly to their saved poses. `build_solar_system.py` generates the shared JPL reference; see [Solar System data and controls](../../docs/planetary_systems.md#our-solar-system). Run `node tools/galaxy_atlas/verify_solar_browser.cjs` for the focused UI check.

The Solar System also includes 20 textured physical moon models, Saturn's main rings, 11 dated spacecraft trajectories (including both Voyagers) and schematic asteroid/Kuiper belt populations. Choose **View moon orbits**, then click a moon; return through the exact saved planet and Solar System cameras. **Kuiper belt** and **Voyager probes** fit wider physical scales. See [sources, dates, map credits and limitations](../../docs/planetary_systems.md#our-solar-system-moons-and-spacecraft). Refresh the pinned source interval with `acquire_solar_detail.py --refresh`; `verify_rich_solar_native.py` and `verify_rich_solar_browser.cjs` exercise the added rendering/navigation.
