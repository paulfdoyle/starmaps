# Native Starmaps Galaxies mode

**F5 now opens the [full verified catalogue-point viewer](galaxy_catalogue_viewer.md)** with NED, complete HECATE and verified GLADE partitions, automatic refresh, native distance/sky views and quality filters. Current remains the normal startup default. Use **Detailed models · Andromeda & 502 more** or `--galaxies-catalogue illustrated` for the separate 503 photo-based collection and drill-down described below. An existing `--inspect-id` command without an explicit source retains the illustrated-mode behaviour.

For the Andromeda-style atlas, run `./target/release/starmaps-app --catalogue galaxies --galaxies-catalogue illustrated`. Catalogue-only markers start hidden there. **All downloaded galaxy photographs** opens the complete growing image browser, including observations beyond the prepared 503. It is also directly accessible with `--catalogue galaxies --galaxies-catalogue hecate --galaxies-view images`. See [real galaxy imagery](observed_galaxy_images.md). HECATE observations in 3D use bounded photo-coloured point volumes with the same illustrative-depth sampler as Andromeda. Original photographs remain in sky views and the inspector. See the [rendering review](galaxy_3d_shape_review.md).

Every verified HECATE observation is also available **directly in the atlas**, beyond the 503 prepared models. Overview thumbnails have no object-count cutoff; the original observation loads at full resolution as its projected field grows or you select it. Click the displayed image (including away from its centre) to approach, then orbit/pan/zoom and scroll out or press Escape to return to the exact saved overview. New observations are labelled **depth unknown**; unknown-distance records stay sky-only. **Fit all verified galaxy images** frames the available native-distance population. The atlas refreshes verified arrivals without moving the camera. See the [rendering and verification details](observed_galaxy_images.md).

Current point-model quality, controls, sources and rebuild steps: [image-based galaxy models](galaxy_image_models.md).

**Galaxies · F5** is the separate external-galaxy mode. **Milky Way (Gaia) · F4** retains the Gaia star renderer. Current remains the application's normal startup default. The collection now contains **503 galaxies**, including Andromeda and both Magellanic Clouds. See the [database review, source comparison and model limitations](galaxy_database_review.md).

```sh
cargo build --release --locked --offline -p starmaps-app
./target/release/starmaps-app --catalogue galaxies
./target/release/starmaps-app --catalogue galaxies --inspect-id M31
./target/release/starmaps-app --catalogue galaxies --inspect-id LMC
./target/release/starmaps-app --catalogue galaxies --galaxies-view images
```

The mode has its own **Overview**, **Sky positions** and **Photos** tabs. It reads `datasets/galaxy_atlas/galaxies.json`, exported from SQLite, and local images. No Python process or network request is required by native viewing. Gaia data, stellar filters, camera and parsec selection stay separate from the dedicated Mpc collection and camera. Escape returns from a selected model to the overview; F1–F4 select stellar destinations, F5 opens Galaxies.

## Finding nearby galaxies

- **M31**, **LMC**, **SMC** clear conflicting filters and approach the corresponding physical 3D model.
- **Local Group** limits distance to 1.5 Mpc and fits a nearby view; **All galaxies** clears filters and restores the global overview.
- Search common names, catalogue names and stored aliases. Type and **Bar** filters use source-labelled morphology. Unknown bar values stay unknown.
- Drag or use arrow keys to orbit the current centre; wheel to zoom with that centre fixed. **R / Reset model** refits the selected model; **Back to overview / Esc** restores the prior overview camera. Sky positions keeps the observer fixed and changes direction/FOV.

## Models and real observations

The overview shows the same 3D point volumes at compact sizes, increasing from 96 to 100,000 points as their projected size grows. Unresolved galaxies receive a crowdedness-aware 3–9 px visibility boost; resolved galaxies use physical D25 scale. The full overview has a 240,000-point frame budget and at most four dense cached models. There are no enlarged galaxy photographs in the 3D scene. Click a point model, whole list row or photo card to smoothly approach one isolated **100,000-point volumetric galaxy**. The 2.5 second transition eases zoom, pan, rotation and perspective; surrounding galaxies fade. Search and collapsed filters refine the list without moving the camera on each keystroke.

Points retain source-photo colours and projected structure, with catalogue-guided deprojection, continuous disc thickness and a rounded bulge. Elliptical and irregular models use corresponding volumes. The geometry stays fixed as you orbit. The default angle reveals depth; **Observed angle** shows the Earth orientation, **Reset model / R** restores the initial oblique fit, and **Back to overview / Esc** smoothly returns to the exact previous map position, zoom and rotation. Esc can reverse the approach while it is still moving. The point-size slider changes pixel size only. Physical dimensions use catalogue D25.

Original observations, alternative images, source links, full per-image terms, morphology, bar/ring class, distances, coordinates and raw fields stay in the information panel. The prominent **View 3D galaxy** button sits above the real photo. Observations also remain in Photos. Depth and unseen sides remain illustrative; a single photo cannot measure intrinsic 3D structure. These are light samples, not measured individual stars.

## Data and validation

The database keeps the original HECATE rows, positions and distances. `galaxy_details` adds RC3 classifications, aliases, orientation provenance and an image collection. RC3 matches require exact numeric PGC and an angular check. Both raw catalogue rows and classification flags remain available; HECATE/RC3 are not independent modern classification confirmations. Source measurements are separate from approximate visual models.

The native importer verifies count/schema/frame, export hash, original PGC/RA/Dec/distance, Cartesian positions, safe image paths, primary image hashes/dimensions and all cached observation hashes/dimensions. It loads a verified collection on a worker; checks the manifest every five seconds; retains the previous valid scene if reload fails; and preserves selection by PGC. A 1,536-point preview and selected 100,000-point volume sample verified source RGB/masks using cached image registration grids. Source JPEG, alpha mask and grid hashes are verified; the earlier grid depth/shell geometry is not rendered. Detail loads on a worker.

```sh
.venv/bin/python tools/galaxy_atlas/atlas.py verify
.venv/bin/python tools/galaxy_atlas/verify_native.py
cargo test --release --locked --offline -p starmaps-app --lib
.venv/bin/python -m unittest discover -s tools/galaxy_atlas -p 'test_*.py'
```

Native screenshots come from the real Metal/wgpu window. JSON sidecars record input hashes, Mpc camera/target, catalogue centres and model point projections. The Python verifier independently checks those projections and D25 model radii, then captures a normal Current star view. Interactive checks are recorded separately. The [browser companion](../tools/galaxy_atlas/README.md) shares the same collection and has its own UI checks.

Acquisition is explicit and bounded: two workers, requests at least two seconds apart, Retry-After cooldowns, a 768 MiB collection cap and 20 GiB free-space floor. Cached images/catalogues are reused. The sample remains selected for apparent size, brightness and image coverage, with three explicit Local Group priorities. It is not a complete galaxy census or an unbiased cosmic-web map.

Open the single **Starmaps.app** from `~/Applications`. **Views → Galaxy atlas · detailed models** opens this atlas; **Views → Galaxy catalogues** and **Views → Galaxy photographs** open the other galaxy views in the same window. The same menu returns to Earth sky, the 3D star map or the Gaia Milky Way. The former separate Galaxies / Galaxy Atlas launcher bundles have been retired. Use `python3 scripts/install_macos_app.py` after a rebuild to update the installed app; see [installation](starmaps_app.md).

Milky Way reference: the overview also renders a separate adaptive 30 kpc point disc aligned with the Galactic plane. Its bar, arms and colours are illustrative, independent of Gaia measurements. The Galactic Centre is the initial/reset orbit pivot; **Local Group** compares it with M31 and both Clouds, while **Milky Way & Clouds** opens a closer comparison. The Sun-centred catalogue and original images are preserved. See `docs/galaxy_image_models.md` for reference assumptions and sources.

Click the Milky Way point cloud to inspect its 100,000-point 3D reference. The 2.5-second approach/return preserves your overview; drag rotates around the galaxy centre, wheel zooms, and scrolling outward restores the parent view (Esc also returns). The Sun stays marked at its fixed position, with an edge indicator when outside the view. The Milky Way has a separate reference-information panel; external galaxy photographs remain available on their selections.

The gold Sun marker now opens a smooth drill-down into 23,702 verified Gaia sources within 50 pc. Scroll outward to restore the saved Milky Way view, then outward again for the same galaxy overview; Esc is optional. Overview rotation stays centred on the Galactic Centre, selected-galaxy rotation on that galaxy, and local Gaia rotation on the Sun. The separate Gaia mode/source files are preserved. Rebuild name links with `.venv/bin/python tools/galaxy_atlas/export_gaia_names.py`, then the bounded local snapshot with `cargo run --release --locked --offline -p starmaps-app --bin export-nearby-gaia`; see `docs/galaxy_image_models.md` for coordinate, source and verification details.

Click an individual Gaia point, or use **Find a Gaia star** to search its name or exact source ID. Selection smoothly approaches that star and makes it the orbit centre. The side panel shows its Gaia designation, published names where available, distance in pc/light-years, coordinates, G/BP/RP photometry, parallax and uncertainties, with linked planet names where the local database provides them. Scroll outward to return **star → Sun neighbourhood → Milky Way → the same galaxy overview**; each level restores its saved position, rotation and zoom. Each approach/return takes 2.5 seconds. Back buttons and Esc also work, including reversing an approach. Names are available for 361 of these sources through exact existing NASA Exoplanet Archive Gaia-ID links; the rest use their Gaia IDs. Distant stars remain round points. For 359 sources with a published radius, selection approaches a physically sized, emissive photosphere; 360 sources have published temperatures for approximate visible colour. Other colours smoothly interpolate Gaia BP–RP, and stars without a radius stay unresolved. Surface granulation and display glow are illustrative.

Planetary systems now use the same physical scene and smooth camera stack. Planet-hosting stars with orbital distances open a system view; click a planet locator or list entry to inspect it, and scroll out to the exact saved system, Sun, Milky Way and galaxy overview. Published values, archive-calculated radii and missing data remain distinct. See [planetary systems](planetary_systems.md) for controls, the 596-planet sample, source limitations and verification commands. Use `--galaxies-catalogue illustrated` to select this atlas explicitly.
