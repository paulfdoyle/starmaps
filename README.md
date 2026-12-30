# Starmaps / BCO1

Starmaps is one native macOS application with Earth sky, a 3D star map, the
Milky Way, galaxy catalogues, a detailed galaxy atlas and verified photographs.
Bright star catalogue, Hipparcos and Gaia remain switchable stellar sources. Historical
Python/Pygame experiments remain in the repository.

## Open Starmaps

On the recovery Mac, mount STARMAP and run `./scripts/run_starmap.sh` from the
repository root. See [external storage and recovery](docs/STARMAP_RECOVERY.md)
for the current layout. Older Samsung T5 references describe the previous Mac.

A fresh normal launch opens **Milky Way Home**, with the
Magellanic Clouds in the integrated galaxy scene. Use **Views** for the other views:

| View | Features |
| --- | --- |
| Milky Way Home · galaxies | Integrated galaxies, focus/Back/Home, zoom landmarks, 3D evidence layers and structure slices |
| Earth sky | Observed Gaia faint-star Milky Way, selectable bright stars, Dublin observer, time playback, tracking, constellations and planets |
| 3D star map | Bright star catalogue, Hipparcos and Gaia stars; exoplanets and constellation figures |
| Milky Way · Gaia | Existing Gaia galaxy sample, selections, overlays and analysis |
| Gaia · all-source diagnostics | Every acquired main-source record; hybrid distance reconstruction and native/parallax/prior comparisons |
| Galaxy catalogues | NED, HECATE, Siena Galaxy Atlas and verified GLADE data, distance maps and sky positions |
| Illustrated galaxy atlas / Solar System | Illustrated galaxies, Milky Way/Sun/star/planet/moon inspection |
| Galaxy photographs | All verified downloaded galaxy observations |

**Starmaps is the only installed launcher.** The former Galaxies and Galaxy
Atlas icons have been retired. No separate app or Terminal command is needed to
switch views. Milky Way Home is the default for a fresh normal launch; the Bright
star catalogue remains available under Views → 3D star map. Explicit developer
launch commands keep their existing view selection.

The [Gaia light and distance diagnostics](docs/gaia_faint_sky_and_diagnostics.md)
use the existing 2,000,033,276-row main-source acquisition. Earth sky integrates
observed faint-star flux independently of 3D distance eligibility. The separate
diagnostic image view compares all-source distance assumptions and explicitly
identifies prior-only contributions; it does not replace the scientific catalogue.

For developers, rebuild and update that same app with
`python3 scripts/install_macos_app.py`. See [installation and view navigation](docs/starmaps_app.md).

In the Rust Current, Hipparcos and Gaia external views, **one zoom control changes the visible distance range**. Scroll over the map or adjust **Visible radius pc**; the guide sphere keeps its screen size while the stars within that distance scale with the view. Zoom out to include farther stars. Left-drag orbits; right/middle/Shift-drag pans; **Centre on Sun** resets the pan. Sun sky keeps its fixed-observer field-of-view zoom.

The Sun-sky geometry is tested against an independent projection calculation. The display is still a stylized star chart: colors, glow sizes and brightness are not calibrated to human vision. The current merged catalog is **not yet verified to contain every naked-eye star**. See [review findings and next steps](docs/code_review.md).

## Development commands and catalogue tools

The [Siena Galaxy Atlas and JPL small-body importers](docs/sga_and_sbdb.md) preserve
native measurements, uncertainties, units and source metadata on the external
disk. SGA's complete 383,620-entry catalogue and verified observed images are
available under **Galaxies → Siena Galaxy Atlas 2020 → Images**. New verified
images refresh automatically. JPL's complete **1,608,248-entry** asteroid/comet
database has passed its final identity census and is searchable in the Solar
System inspector under **JPL small-body database**. Milky Way Home is the normal startup view; the bright-star catalogue remains available from Views.

```sh
./target/release/starmaps-app --catalogue galaxies --galaxies-catalogue sga --galaxies-view images
```

The [progressive real galaxy image layer](docs/observed_galaxy_images.md) now adds verified survey observations to the full HECATE layer and **Galaxies → HECATE**. It reuses 489 original observations already held and downloads the remaining eligible entries through an unattended, resumable queue on the external disk. Visible models/images replace their exact PGC dots. Native positions, distances and uncertainties remain unchanged. Photo-coloured 3D models label their estimated depth and unseen structure as illustrative; original observations remain available. Milky Way Home is the normal startup view; the bright-star catalogue remains available from Views.

To open the Andromeda-style atlas, run `cargo run --release --locked --offline -p starmaps-app --bin starmaps-app -- --catalogue galaxies --galaxies-catalogue illustrated` from the repository root. **All verified HECATE images now appear directly in this atlas**, progressively loaded into thumbnail texture pages without the former 96-image display cutoff. Click an image to smoothly approach its native catalogue centre, orbit/pan/zoom, then scroll out or press Escape to return to the saved atlas view. Full-resolution observations load on approach. Existing prepared models keep their own detail; exact-PGC duplicates are suppressed. New observations with known catalogue distances can use clearly labelled illustrative point volumes; positions, native distances and uncertainties stay unchanged, and unknown-distance records stay sky-only. Sky views and the image browser retain the actual registered photographs. **Fit all verified galaxy images** fits the available distance population. Catalogue-only markers start hidden. **All downloaded galaxy photographs** still opens the paged browser, also available with `./target/release/starmaps-app --catalogue galaxies --galaxies-catalogue hecate --galaxies-view images`. Missing imagery is never replaced with an invented galaxy shape.

The [Full-catalogue maps extra view](docs/catalogue_maps.md) displays **all 975,641,818 eligible Gaia model positions** as verified face-on/edge-on integer count images, independent of the live star draw budget and GC-radius selection. Use the top **Full-catalogue maps** button or `./target/release/starmaps-app --catalogue-maps`. Images support pan/zoom, exact pixel counts and labelled full/cropped extents, with no smoothing or invented stars. The full **3,424-entry published Cepheid distance catalogue** is also downloaded and indexed separately for spiral-tracer review; its measurements are preserved and do not silently enter the Gaia-only scene. Milky Way Home is the normal startup view; the bright-star catalogue remains available from Views.

The [unattended Galactic acquisition queue](datasets/galactic-acquisition/README.md) expands the scientific database on the **Samsung T5**. The initial StarHorse and Bailer-Jones plans, RMS follow-up, all **8,729,562** published red-clump rows and **239,044** PS1 RR-Lyrae candidate entries are complete. A **75.84-GB native XP parameter/covariance plan** is now running. Its two publications contain overlapping Gaia DR3-based measurements, not separate populations of additional physical stars. The ordinary continuous supervisor advances reviewed jobs immediately, independently of hourly chat monitoring, resuming transfers and indexing only verified products. Live 20-GiB writer reserves protect at least 10 GiB physical free on each disk. Existing Gaia products are complete for their selected column projection and are not downloaded again. New catalogues remain separate queryable candidates; the Galaxy view stays Gaia-only and Milky Way Home is the normal startup view.

Separate [galaxy and Messier acquisition](datasets/extragalactic-acquisition/README.md) indexes the full **204,733-row HECATE** catalogue, native **OpenNGC NGC/IC/addendum** data, both source-specific **Messier** conventions and all **2,134,938 native NED-LVS measurement rows**. M1–M110 are accounted for, with M102 retained as an explicit source alias/duplicate. The [23,181,758-entry GLADE+ CDS plan](datasets/glade-plus/README.md) continues on the external disk under an independent resumable supervisor. Native classifications, distance methods, uncertainties, units and source precision remain intact. Check local status/manifest files for current verified counts.

**Galaxies / F5** now opens the [full verified catalogue-point viewer](docs/galaxy_catalogue_viewer.md), with NED, complete HECATE and the growing verified GLADE data as separate selectable sources. The verified snapshot has **2,102,252 NED galaxy distance centres**, **204,720 HECATE distance centres**, and **796,706 GLADE distance centres from its first million rows**. Sky retains supplied directions when distances are unknown. All eligible records reach the GPU without spatial thinning or a 503-object cap, and new verified partitions refresh automatically. Search, native measurement inspection and explicit distance-quality filters are included. The illustrated 503-galaxy/photo/drill-down collection remains a separate button. Overlapping catalogue counts are not added as unique galaxies; native luminosity-distance coordinates are explicitly labelled and are not claimed to be comoving separations. **Milky Way Home is the normal startup view; the bright-star catalogue remains available from Views.**

```bash
./.venv/bin/python scripts/run_catalogue_acquisition.py status
```

The [scientific catalogue database](docs/star_database.md) stores one identity per **catalogue release + source ID**, with separate view memberships, native measurement products, distance methods, published spectral types and exact NASA exoplanet-host links. The original Gaia TAP route was rebenchmarked on identical records/fields and was slower than bulk, which remains the selected transport. The two full-row projection queues have now completed **2,000,033,276 source rows** and **999,939,280 AP rows** of their selected native columns, using a **360 GiB archive allocation** and live **20 GiB writer reserves**. Their verified products remain available to database indexing and rendering; further catalogue acquisition uses the separate external-disk queue above.

The [native Rust rendering importer](docs/gaia_render_importer.md) feeds **Gaia · galaxy / F4** from this growing verified archive. It preserves native model-distance medians and percentiles, uncertainties, colours and source IDs, with no other catalogue or nearby-core overlay mixed in. The galaxy selector now offers **GC-centred spatial sample** (Galaxy-mode default) and **Observed Gaia counts**. Both apply an explicit GC-centred selection radius (30 kpc initially), with optional height and distance-quality cuts before the draw limit. No height cut starts enabled; zoom changes only the camera. See [GC selection and why Sun bias remains](docs/gaia_gc_selection.md). Individual stars remain visible and the camera orbits the Galactic-centre guide. New verified generations refresh automatically every five seconds. Downloaded rows, valid model-position parent rows, retained sample points and on-screen glyphs have separate counters. **Milky Way Home is the normal startup view; the bright-star catalogue remains available from Views.** See [population sampling, quality controls and verification](docs/gaia_population_preview.md).

The native interface includes **Scientific subsets** (published type/confirmed planet hosts), **Full canvas** / Tab, F11 fullscreen, common external drag-orbit/right-or-Shift-drag-pan/wheel-dolly controls, and an unsmoothed **Structure analysis** four-panel diagnostic. Sun sky keeps its fixed-position head-look projection. Milky Way Home is the normal startup view; the bright-star catalogue remains available from Views. See [interface details](docs/viewer_ui.md) for limitations and scientific provenance.

The [first standalone Rust/wgpu viewer](docs/rust_viewer.md) now runs both projections and all three catalogues, with Current as the default:

```bash
cargo run --release --locked -p starmaps-app
# Orion with restored native Hipparcos colours:
cargo run --release --locked -p starmaps-app -- --catalogue hipparcos-1997 --view sky
# Gaia sky with very-bright astrometry and labelled Hipparcos V fallback:
cargo run --release --locked -p starmaps-app -- --catalogue gaia-dr4 --view sky
```

Rust loading, culling, projection and UI use no Python runtime; drawing is batched through wgpu/Metal. The Python/Pygame viewer below remains the reference application. This is the first Rust viewer milestone, with [documented remaining feature work](docs/rust_viewer.md#remaining-work).

The [native viewer interface](docs/viewer_ui.md) shares catalogue and projection tabs across all modes, with a resizable sidebar containing only the relevant controls. The footer separates selected records from on-screen stars. Downloaded records, verified loaded stars and cell/range coverage targets are labelled separately. **Downloads & coverage** opens the full progress grid; clicking a star opens its measurement inspector. Milky Way Home is the normal startup view; the bright-star catalogue remains available from Views.

Rust's Gaia Sun sky now includes the [verified very-bright-star supplement](docs/gaia_vbs.md): **38 additions**, including Betelgeuse, Rigel, Bellatrix, Alnilam and Alnitak. All 49 native rows and 62 fields are preserved; ten existing main-source matches and one documented alias avoid duplicate rendering. Added stars use explicitly labelled **Hipparcos Johnson V fallback**, retain Gaia sky positions and stay out of External view. The Rust sky count is **11,886**; disable its VBS checkbox or pass `--no-vbs` for the original **11,848** main-source records. Current remains the default. [Native rendering](assets/images/generated/gaia-vbs/gaia-vbs-sky.png).

The [Gaia coverage audit](docs/gaia_galaxy.md) identifies **2,193,111 already acquired distant pre-screened candidates** held outside the nearby 3D review. The [Galaxy-structure acquisition](docs/gaia_structure.md) samples **192 sky cells × nine distance ranges**, first **256 stars per pair**, then **1,024 and 4,096** after coverage is complete (up to **7,077,888 records**), retaining native model-distance intervals and sampling weights. Its cap is calculated from available space by the saved acquisition allocation, with **at least 10 GiB kept free** and extra allowance for concurrent writers. The coverage queue prioritises missing sky cells/distance bands and **unvisited pairs before enrichment**, recovering partial work within each tier. Adaptive rank bounds reduce search overhead while retaining count-proven first-k completeness, serial requests and service backoff. Confirmed execution-limit failures in exact-ID measurement/AP requests split into smaller resumable batches, retaining the failed-job evidence and all completeness checks. `scripts/review_gaia_coverage_priority.py` reports the latest verified joint coverage and next priorities without querying Gaia.

The [Gaia bulk Parquet downloader](docs/gaia_bulk.md) provides the faster acquisition route after its bounded 12-cell benchmark passes. It verifies official file checksums and VOParquet units/metadata, joins native distance intervals, and publishes the same format for the Rust viewer. It runs unattended without AI calls, resumes partial files, prioritises missing pairs and enforces the existing disk floor. Ongoing acquisition has no cumulative network-transfer cap; its temporary raw cache is 8 GiB and at least 10 GiB of disk space remains protected. The app shows bytes received, recent speed, remaining-transfer and current-cell ETAs, and disk free space. Check progress directly with `./.venv/bin/python scripts/download_gaia_bulk.py status`.

The bulk queue now re-ranks after each verified cell: unseen sky cells and missing cell/range pairs precede coverage and detail upgrades. It uses remaining source/AP transfer bytes, including partial files and local spools, with extra priority for weaker distance-range and sky-face coverage. `bulk-v1/priority.json` records the choices. Scientific selection, uncertainties, weights, verification and the preview's automatic refresh stay unchanged.

The [original Rust Galaxy sample](docs/galaxy_preview.md) remains available under **Advanced sampling diagnostics**, or with `--galaxy-data sample`. Its saved acquisition profile displays up to **256 drawable stars per verified sky-cell/distance pair** (fallback eight without a profile). Its 6.8-million-record sample, native weights and intervals remain intact. **Downloads & coverage** shows that original 192-cell × nine-distance-range grid separately from the new full-row archive's 1,788 adaptive regions.

The [sampling review](docs/galaxy_sampling_review.md) explains why the earlier two detailed patches came from acquisition order, how a complete weighted sample can recover coarse catalogue structure, and why model-distance uncertainties still limit physical interpretation.

Drag to orbit the **Galactic-centre reference at 8.2 kpc**; wheel zoom moves the camera continuously from a 100,000 pc view scale down to 0.01 pc. Zoom does not filter stars by Sun distance. Small fields can be empty in a spatially thinned preview. The named Gaia view retains its **190,782-source reviewed nearby core**. The optional `--include-nearby-core` flag is limited to the original sample; the archive preview stays Gaia-only without that overlay. Saved preview caches retain the **2 GiB** cumulative cap. [Downloader](docs/gaia_structure.md) and disk policies remain active.

```bash
cargo run --release --locked -p starmaps-app -- --catalogue galaxy-preview
```

Galaxy preview keeps **individual stars visible**. The [optional density overlay](docs/galaxy_overlay.md) starts off; enable **Subtle density overlay** for faint N/k-weighted context below the points after clearing selection cuts. Use **Structure analysis** for unsmoothed maps of a selected subset; the full-parent overlay is disabled while those cuts are active. Strength starts at **12%** and is capped at **25%**. It follows the same perspective as the stars, preserving their positions, colours, brightness and click selection. **Coverage** remains a separate view. Stars and context refresh in memory as verified data arrives; Milky Way Home is the normal startup view; the bright-star catalogue remains available from Views.

The [structure review](docs/galaxy_structure_review.md) explains why equal quotas in Sun-centred shells create a spherical cloud around the Sun. The original sample's **Survey population** option offers a recovered global-random-prefix display (`--galaxy-data sample --galaxy-distribution population`). The new archive instead uses centre-detail spatial sampling with per-cell N/k counts. Neither approach changes positions or reconstructs obscured or unobserved stars. Structure analysis follows the GC/type/quality selection before drawing, distinguishing selected points from unchanged original survey-weight sums; finer central detail is not a measurement of Galactic mass density.

A [full, unthinned Gaia render](docs/full_gaia_render.md) streams every eligible native source/AP record into face-on and edge-on integer count maps. Each of the **975,641,818** eligible model positions contributes once to each full-extent frame, without spatial sampling, weights or a 30-kpc volume cut. Central crops are saved separately. The run verifies input hashes, units, unique identities, exact importer eligibility/hold counts and full-frame totals, while preserving Current and the disk floor.

The [Gaia–StarHorse distance review](docs/gaia_starhorse_comparison.md) investigates why the full distribution remains Sun-centred. It compares **9,777 native distance pairs** using **9,811 reciprocal probable release associations**, preserving changed IDs, all measurements and unmatched records. It also maps the complete **562,424-row StarHorse/APOGEE thin index**, documents Gaia's native 100-kpc model-distance bound and links published star-count and young-arm benchmarks. These diagnostics do not replace active distances; Current remains the default.

The [galaxy feasibility audit](docs/gaia_galaxy_feasibility.md) evaluates the scientific limits separately from display sampling. Its full-archive diagnostic checks every pinned native source/AP row and produces unsmoothed face-on and edge-on count maps without a viewer point cap. It distinguishes model distances, formal precision cuts and exploratory hot-star candidates; a large source count alone does not establish a complete spiral reconstruction.

The [Gaia young-star pipeline](docs/gaia_young_stars.md) downloads the complete native `ap_hot` product and bounded quality/extinction enrichment, preserving uncertainties and source metadata. Its [verified Rust young-tracer layer](docs/gaia_young_layer.md) is available under **Gaia · galaxy → Nearby young tracers**. It offers **12,842 hotter O/B candidates**, **226,807 broader hot candidates** and explicit quality/age comparison profiles as individual stars, with native uncertainty inspection and no sky-cell quotas. All 110 selected columns remain intact; published-map comparisons and independent GPU checks are documented. Current remains the viewer default.

The [BeSSeL/VERA radio-tracer layer](docs/maser_tracers.md) adds separate measured diamonds alongside Gaia: **199 Reid 2019 publication entries** or **99 VERA 2020 entries**, retaining all native measurements and metadata. The default parallax S/N ≥5 cut shows **168 Reid tracers** or **55 VERA star-forming regions**. Publications are selectable alternatives because they overlap; their entries never inflate Gaia's star count. Native radio error intervals and published arm labels are inspectable. Two missing-parallax VERA entries remain stored without 3D positions. The downloader supports verified staging on the newly attached Samsung T5, with a 20-GiB working reserve protecting the 10-GiB floor. Milky Way Home is the normal startup view; the bright-star catalogue remains available from Views.

```bash
./target/release/starmaps-app --catalogue galaxy-preview --galaxy-data young \
  --maser-tracers --max-stars 300000
```

```bash
./target/release/starmaps-app --catalogue galaxy-preview
# Optional faint context:
./target/release/starmaps-app --catalogue galaxy-preview --gc-radius-kpc all --density-overlay
```

The [StarHorse/APOGEE downloader](docs/starhorse_apogee.md) now acquires a bounded sample across the corrected APOGEE DR17 footprint alongside Gaia. It retains all 37 export fields, native kpc distances and five distance percentiles, flags and exact Gaia EDR3 IDs, with complete before/after population-index and selected-membership checks. It publishes a separate candidate for later release-aware crossmatching and Rust import. The first verified sample contains **9,979 records**, covering **185/192 angular cells and all nine distance ranges** within the published footprint. The persisted allocation reserves **1 GiB for StarHorse** and gives Gaia the remaining configured acquisition budget; the common free-space floor is **10 GiB**, with a separate **2 GiB** preview cap. Current remains the default.

```bash
./.venv/bin/python scripts/download_starhorse_apogee.py --plan-only
./.venv/bin/python scripts/download_starhorse_apogee.py
```


From the repository root, using the existing environment:

```bash
./.venv/bin/python scripts/run_bco1.py
```

For a new environment (tested with Python 3.13):

```bash
python3.13 -m venv .venv
./.venv/bin/python -m pip install -r requirements.txt
./.venv/bin/python scripts/run_bco1.py
```

The app opens a borderless window across the detected display area. Press **Esc** to exit. Paths resolve from the repository, so the launcher also works from another working directory when given its absolute path. Normal viewing uses local files and does not query online services.

## Compare catalogues

The current catalogue remains the default on every normal launch. Click **Current / Hipparcos / Gaia** in the panel, or press **F1 / F2 / F3**, in either view. Switching keeps the orientation, zoom, radius and brightness; it clears old information cards and selects All Stars. The header identifies the source, native magnitude band, epoch and selection count. Imported caches load in the background after integrity checks; the previous scene stays visible if loading fails. On macOS, the function keys may require **Fn**; the panel buttons work without it.

For a comparison, launch normally, press **N**, then **H** to center Orion at the same fixed sky direction in every source. Switch sources with the panel to compare. Drag to look around and use the wheel to zoom. Press N to return to the external view, then **4** for a 100 pc sphere. The [measured Orion comparison](docs/orion_comparison.md) explains Gaia's five missing bright primaries, the native magnitudes / epochs, colour differences and projection verification.

You can also start with a particular source and view:

```bash
./.venv/bin/python scripts/run_bco1.py --catalogue hipparcos-1997 --view sky
./.venv/bin/python scripts/run_bco1.py --catalogue gaia-dr4 --view sky
```

The existing environment includes the required Arrow reader. In a new environment, install `requirements-catalog.txt` to use the imported catalogues. Their separately verified local caches must be present in [the catalogue collection](data/processed/catalogue_sources.json); the viewer never downloads or rewrites them.

| Source | Sun sky at native magnitude ≤6.5 | Approved external records, before radius / display limits | Native epoch |
| --- | ---: | ---: | --- |
| Current | 8,390, using legacy V | 9,028; legacy distances | J2000 assumed |
| Hipparcos 1997 | 8,870, Johnson V | 20,870; parallax SNR ≥10 | J1991.25 TT |
| Gaia DR4 selections | 11,848, Gaia G | 190,782; reviewed static 3D core | J2017.5 TCB |

This table describes the original source selections used by Python and Rust's main-only mode. Rust's optional VBS sky supplement is described above; it adds no external records.

G and V have different responses; these counts do not measure catalogue improvement by themselves. There is no crossmatch or propagation to a common epoch. Sky-only records stay in Sun sky and remain absent from External view. The Sun-sky selection is uncapped. Python's imported External scenes show up to **20,000 stars**, choosing the brightest native apparent magnitudes **within the selected radius**; the header reports any cap. Adjust this explicitly with `--max-stars 50000` if needed. Rust defaults to 200,000, enough for the reviewed Gaia core. The complete caches remain intact. Python's Hipparcos colours and M/G filters now use native spectra; Gaia colours use native BP−RP without inventing spectra. Imported planet filters remain unavailable. See [viewer selection and limitations](docs/viewer_catalogues.md) and [the colour policy](docs/rust_viewer.md#colour-restoration).

## Try the two views

The app starts in External view with a **2 pc radius**, so only a few nearby stars appear. Press **4** for 100 pc or **9** for 1,500 pc. The Sun is a reference marker at the origin; the surrounding wireframe shows the selected radius. Perspective makes nearer points appear farther from the screen center than equally offset, more distant points.

Press **N** for Sun sky, then **H** to center Orion. With no constellation selected, H uses Orion as its target. Choose a constellation with the panel's `<` / `>` buttons and press H to center that selection, with **celestial north up and east left**. Selecting a constellation highlights stars; it does not hide the rest of the sky or draw connecting lines. Current / Hipparcos highlight Orion's seven bright corner/belt stars; Gaia and other constellation choices highlight catalogue members inside their sky boundaries.

Sun sky uses a rectilinear (gnomonic) perspective projection from the origin, with a default **60° field of view across the longer viewport dimension**. This gives a narrower, camera-like view with less edge stretching than the previous roughly 107° horizontal / 96° vertical field at 1600×1000. The field stays bounded on wide and portrait displays, and the header shows the actual horizontal × vertical angles. Hold the **left mouse button and drag over the sky to look around**, or use the arrow keys. Drag right to look right and drag up to look up; the observer stays fixed at the Sun. Drag sensitivity follows the field of view, so zooming in gives finer control. Use the **mouse wheel over the sky** or **[ / ]** to zoom, and **backslash** to reset the field to 60°. Zoom is limited to 20°–80°. A flat perspective still stretches angular patterns toward the edges; narrow the field for a closer look. Changing a star's distance along the same direction cannot change its screen position. Stars behind the camera are clipped. The distance slider has no effect on the sky geometry or membership. The view uses catalog apparent magnitudes, keeps stars with `mag <= 6.5`, and excludes the Sun and the synthetic Galactic-center entry. Panel filters still apply; choose **All Stars** for constellation checks. Magnitude 6.5 is a fixed chart cutoff, not a guarantee of visibility under particular observing conditions.

Press N again to return to External view. Orientation is shared between views. Sun-sky turns use the current camera axes, so left/right and up/down behave like turning your head. External rotation still uses fixed world axes. Space restores the initial Galactic orientation (looking along Galactic +Z), while H gives a north-up equatorial orientation toward the selected constellation.

## Controls

| Control | Function |
| --- | --- |
| Panel catalogue buttons; F1 / F2 / F3 | Current / Hipparcos / Gaia, in either view |
| N | Switch External / Sun sky |
| H | Center selected constellation; defaults to Orion |
| Left-drag over sky | Sun sky: turn your head from a fixed position; right looks right, up looks up |
| Arrow keys | Sun sky: look up/down/left/right, one degree per key step |
| Wheel over sky; `[` / `]` | Sun sky: zoom in / out, independent of distance and brightness |
| Backslash | Sun sky: restore the 60° field of view |
| X / B | Rotate X by +1 / −1 degree (camera axis in Sun sky; world axis in External) |
| Y / I | Rotate Y by +1 / −1 degree (camera axis in Sun sky; world axis in External) |
| Z / V | Roll around the viewing direction in Sun sky; rotate world Z in External |
| Space | Reset orientation |
| External radius slider; `-` / `=` | Increase / decrease external radius |
| 0–9 | Radius shortcuts: 1, 5, 20, 50, 100, 200, 400, 750, 1,000, 1,500 pc |
| R / T; brightness slider or buttons | Increase / decrease display brightness offset |
| A; Mode button | External only: Sun Apparent / Absolute Mag |
| S; Show Sun button | Toggle the external Sun reference marker |
| F | Toggle the external wireframe |
| Click star | Toggle its information card; in Sun sky a click is recognized on release, after ruling out a drag |
| Click card; C | Close that card; clear information cards |
| Q / Esc; Exit button | Quit |

**Sun Apparent** uses the catalog's apparent magnitude, regardless of the external camera's position. **Absolute Mag** compares intrinsic brightness at the 10 pc reference distance, with clamping and a display boost for small spheres. It does not show measured stellar radii. Entering Sun sky selects Sun Apparent and restores its brightness preset (+2); brightness adjustments change glyph appearance, not the magnitude cutoff. Sky mode does not animate twinkle. Starting a drag on the HUD never moves the view. A sky drag stops when released, when it reaches the HUD or leaves the window, on focus loss, or when changing views. Small pointer jitter is treated as a click.

Filters select stars with catalog exoplanet counts, M-type stars, G-type stars, or all stars. Spectral type alone does not identify a supergiant or a Sun-like main-sequence star. Information-card descriptions are marked **unverified catalog notes**; do not use that prose as scientific evidence.

## Data and coordinates

The active inputs are [`data/processed/updated_merged_star_exo_data.json`](data/processed/updated_merged_star_exo_data.json) and the [pinned HEASARC BSC5P reference](data/raw/README.md). The loader does not modify either file. It fills missing bright-star magnitudes by matching HR IDs to the reference, with a source label and reference checksum on every supplied value. Existing local magnitudes are preserved.

The new BSC candidate remains inactive. See the [97 additions / 83 exclusions review](docs/bright_catalog_comparison.md) and [complete entry table](data/processed/bright_catalog_review/entries.md): variable-star states and combined-system versus component magnitudes need explicit treatment before switching the app.

- Directions use `ra_decdeg` / `dec_decdeg` in degrees, assumed J2000 and approximated as ICRS. Astropy prepares Galactic unit directions for every star. Physical Sun-centered Cartesian coordinates in parsecs are calculated only when `dist` is known. Galactic +X points toward the Galactic center, +Y toward longitude 90°, and +Z toward the north Galactic pole.
- Stored `x/y/z` and rounded `GLON/GLAT` are not authoritative rendering inputs. Many stored Z signs disagree with southern declinations.
- Sun-sky eligibility requires finite, valid RA/Dec and apparent magnitude. External eligibility additionally requires a finite, positive distance. Unknown distances, absolute magnitudes and physical XYZ positions remain missing; they are never assigned a placeholder distance. The 51 recovered bright stars are sky only, and their cards say **Distance: Unknown (sky only)** and attribute photometry to HEASARC BSC5P.
- Optional names, HIP IDs, descriptions and constellation designations do not determine visibility. Missing HIP IDs receive stable negative internal IDs based on HR when available. Unknown spectral types use a neutral fallback palette.
- Constellation membership is calculated from sky boundaries with Astropy, rather than inferred from descriptions. The UI currently offers 14 constellations.
- Proper motion, precession to an observation date, atmospheric effects, horizon, observer latitude/longitude and daylight are not modeled. This is a fixed catalog sky, not a location-and-time planetarium.

The current audit finds:

| Item | Count / result |
| --- | --- |
| Local JSON entries | 9,111 |
| Catalog stars with sky directions and photometry | 9,079 |
| Eligible for External view before its radius filter | 9,028 |
| Stars with unknown distance, eligible for Sun sky only | 51 |
| Rejected incomplete/invalid rows | 30 |
| Excluded synthetic Sun / Galactic-center entries | 2 |
| Sun-sky stars at magnitude ≤ 6.5 | 8,390 |
| Previous loader retained | 3,081 |
| Missing HIP IDs retained with internal IDs | 82 |
| Maximum local RA/Dec disagreement with reference | 0.241 arcseconds |
| Reference entries missing photometry in original JSON | 67 |
| Missing bright magnitudes supplied from reference | All 51 at magnitude ≤ 6.5 |
| Magnitudes differing from reference by > 0.1 | 370 |

The pinned [HEASARC BSC5P reference](https://heasarc.gsfc.nasa.gov/W3Browse/star-catalog/bsc5p.html), its provenance and SHA-256 are in [`data/raw/`](data/raw/README.md). The reference has 9,110 HR entries. All 51 entries with missing local photometry and reference magnitude ≤6.5 are recovered. Coverage of the complete reference-bright set remains **8,307 of 8,404 HR IDs**: local HR 596 is absent, and 96 existing local magnitudes exceed 6.5 while their reference magnitudes do not. Those existing values are preserved pending review; this recovery does not resolve the wider photometry differences. Agreement of positions does not validate distances, descriptions or complete naked-eye coverage. [The generated audit](data/processed/catalog_validation.json) lists every recovered HR ID and every remaining reference-bright exclusion with its reason.

## Download a new Bright Star Catalogue candidate

```bash
./.venv/bin/python scripts/download_catalog.py --catalog bsc5
```

This downloads the full HEASARC BSC5P source into a new directory under `data/raw/candidates/bsc5/`. Each snapshot includes the original gzip export, all 53 columns as unit-preserving ECSV, source metadata/checksums, and a completeness/comparison report. Validation checks all 9,110 HR entries, retains the 14 historical non-stellar entries, and verifies that the typed table survives an ECSV round trip. The pinned source has 8,404 stars at V ≤6.5.

**The current catalog stays active.** The downloader never promotes candidates, even when verification passes. Source changes are saved for review and reported with a nonzero exit status. [Downloader commands, output formats, verification limits and tests](docs/catalog_downloads.md).

Download the complete Hipparcos main catalogue separately:

```bash
./.venv/bin/python scripts/download_catalog.py --catalog hipparcos
```

It preserves all 118,218 rows and 78 native fields, units, masks and original source documentation, verifies exact HIP membership and saves a candidate without switching the app. [Hipparcos acquisition and completeness tests](docs/hipparcos_downloads.md).

## Larger catalogues and the Rust rewrite

The [catalogue queue](docs/catalog_queue.md) lists all eight current and legacy candidates and their status. BSC5P and Hipparcos acquisition are verified. The [bounded Gaia DR4 downloader](docs/gaia_downloads.md) is implemented with planning, disk estimates, resumable jobs and completeness tests; its live schema/count/transport checks passed. The full G ≤12 sky sample (**3,052,346 rows**) and the parallax ≥10 mas, SNR ≥10 nearby sample (**1,864,797 rows**) are downloaded and verified as a separate candidate, with **4,858,776 distinct source IDs**. The [full audit](data/processed/planning/gaia_dr4_acquisition_verification.json) records completeness, native units, metadata fidelity and unchanged app inputs.

```bash
./.venv/bin/python scripts/download_catalog.py --catalog gaia-dr4 --estimate-only
```

The [measured Gaia space estimate](data/processed/planning/gaia_dr4_download_estimate.json) compares unfiltered nearby content with an explicit SNR ≥10 pilot. Planning/fetch examples and the selection tradeoff are in the Gaia guide. The active app remains on its current data.

The verified Gaia candidate occupies **1.65 GiB**. All source units, masks, reference epochs and quality flags are retained. The audit found `unreliable_astrometry=true` on **83.2% of the nearby selection**. The completed [quality review](docs/gaia_quality_review.md) explains the origins and selects **190,782 conservative nearby static 3D candidates**, targeting ≤1% quoted random distance uncertainty at J2017.5 TCB. This is a candidate policy, not certified absolute accuracy or activation. The requested full samples remain intact. See the [actual sizes and quality findings](docs/gaia_downloads.md#verified-acquisition-and-tests).

The first [normalized Parquet format and Rust importer](docs/normalized_catalogue.md) are implemented and verified against the complete Hipparcos candidate. They preserve all measurements and produce a separate Arrow cache; the current app and naked-eye selection remain active by default. See the [schema contract](schemas/normalized-catalog-v1.json), [acquisition plan](docs/catalog_acquisition_plan.md) and [remaining scaling plan](docs/rust_rewrite_plan.md). The [Gaia v2 normalizer and streamed Rust importer](docs/gaia_normalization.md) are verified for all 4,858,776 acquired sources, retaining sky directions and the 190,782-source 3D core. The [catalogue collection](data/processed/catalogue_sources.json) supports both viewers and CLI/API access. The [standalone Rust viewer](docs/rust_viewer.md) now loads and projects the data itself and draws batched GPU stars; the Python viewer remains the reference. Tycho adapters and larger-scale streaming remain planned.

## Test and verify

Run the automated suite from the repository root:

```bash
PYTHONPATH=src SDL_VIDEODRIVER=dummy ./.venv/bin/python -m unittest discover -s tests -v
```

Tests cover catalog retention, optional fields, source checksums and directions, distance norms, quaternion rotation, both projections, clipping, Orion orientation against analytic gnomonic coordinates, keyboard conflicts, guide alignment, bounded fields on wide/portrait displays, straight great-circle projections, camera-relative turns, mouse-drag direction and FOV sensitivity, click/drag separation, HUD/focus cancellation, wheel zoom, and the actual main loop switching views, zooming, turning and dragging. They also verify all 51 recovered stars by HR, preserve existing photometry, account for every reference-bright inclusion/exclusion, and check that the Sun-sky group contains 8,390 entries and stays identical when the distance selection changes. Unknown-distance stars must stay out of External view even at an infinite radius, across filters and after switching views; a recovered star near Orion is checked for an actual on-screen glyph. Tests need no network access; temporary fixtures do not modify catalog files.

Catalogue-switching tests additionally cover native bands/epochs, exact Gaia IDs, bright-sky completeness, distance-policy holds, radius-before-budget selection, boundary rounding, cache integrity/units/counts, failed-load retention and all three sources in both views without camera movement. The catalogue rendering script checks real cache IDs against actual sprite groups, captures each source/view combination and verifies unchanged data inputs. Its [report](assets/images/generated/catalogues/report.json) records the results.

The [VBS completeness and integration checks](docs/gaia_vbs.md#verification) also verify full native membership/counts/fields, unit preservation, fallback provenance, alias suppression, original main records and strict External exclusion. Run `./.venv/bin/python scripts/verify_gaia_vbs.py` after building Rust; `scripts/capture_gaia_vbs.py` captures both sky modes and the unchanged 3D core.

Regenerate the data audit and screenshots:

```bash
./.venv/bin/python scripts/validate_catalog.py --output data/processed/catalog_validation.json
./.venv/bin/python scripts/render_validation.py
./.venv/bin/python scripts/render_catalogue_validation.py
```

The audit reports discrepancies; a successful command means the audit ran, not that every value passed scientific validation. The rendering script runs the real main loop at 1600×1000 with SDL's headless driver and saves PNGs under `assets/images/generated/`, including a 15° rightward look and a subsequent mouse drag from the Orion view. Its Orion detail image magnifies actual rendered pixels without changing the projection.

For a bounded startup check of the normal launcher:

```bash
SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy BCO_UI_PROFILE=1 BCO_UI_PROFILE_FRAMES=3 ./.venv/bin/python scripts/run_bco1.py
```

For manual checks, launch normally, use All Stars, press N then H, and compare Orion with a trusted north-up chart. Betelgeuse should be upper left, Bellatrix upper right, Saiph lower left, Rigel lower right, with the three belt stars between them. Check Cassiopeia, Ursa Major and Crux too. Confirm that distance changes leave the sky fixed, rotation brings previously hidden stars into view, and switching back restores an external volume with the correct radius. Multi-display behavior, visual comfort and perceived brightness still need an interactive check on the target display.

[External screenshot](assets/images/generated/external.png) · [Sun-sky screenshot](assets/images/generated/sun_sky_orion.png) · [After looking 15° right](assets/images/generated/sun_sky_orion_turned.png) · [After mouse dragging](assets/images/generated/sun_sky_orion_dragged.png) · [Previous wide-field view](assets/images/generated/sun_sky_orion_before_fov.png)

![Magnified Orion region from the real render loop](assets/images/generated/sun_sky_orion_detail.png)

## Layout

- `src/starmaps/bco1.py`: Pygame app, UI, sprites and projection dispatch.
- `src/starmaps/catalog.py`: catalog loading, missing-photometry recovery, separate physical positions / sky directions, and north-up sky orientation.
- `src/starmaps/sky_camera.py`: field-of-view and focal-length geometry for the observer camera.
- `src/starmaps/reference_catalog.py`: shared reader for the pinned HEASARC reference.
- `scripts/`: launcher, BSC candidate downloader, catalog audit and headless rendering captures.
- `src/starmaps/catalog_download.py`: bounded acquisition, typed source parsing, completeness checks and candidate snapshots.
- `src/starmaps/hipparcos_download.py`: streamed native Hipparcos acquisition, all-field parsing and exact full-catalogue membership checks.
- `src/starmaps/gaia_download.py`, `src/starmaps/tap_client.py`, `src/starmaps/gaia_recovery.py`: bounded Gaia selections, indexed partitions, TAP/UWS checkpoints, timeout recovery and verified candidate publication.
- `scripts/verify_gaia_snapshot.py`: independent full-file Gaia audit and active app input checks.
- `src/starmaps/gaia_vbs.py`, `scripts/download_gaia_vbs.py`: complete very-bright astrometry acquisition and labelled sky supplement; `scripts/verify_gaia_vbs.py`: independent native Rust integration audit.
- `src/starmaps/gaia_quality.py`, `scripts/review_gaia_quality.py`: reproducible quality review, versioned static 3D policy, per-source dispositions and exact core IDs. Diagnostic lookup tools retain separate native source responses.
- `src/starmaps/normalized_catalog.py`, `src/starmaps/gaia_normalized.py`: Hipparcos v1 and streamed Gaia v2 normalization; `schemas/`: format and quality contracts.
- `src/starmaps/catalogue_sources.py`, `scripts/catalogue_sources.py`: verified catalogue collection, explicit source selection and streaming cache access.
- `src/starmaps/viewer_catalogues.py`: background cache loading, exact source IDs, native metadata, coordinate-frame conversion and bounded external scenes.
- `crates/starmaps-core/`, `crates/starmaps-catalog/`: initial Rust scientific calculations and Parquet-to-Arrow importer; Cargo workspace at the root.
- `tests/`: standard-library unittest suite.
- `data/raw/`: pinned reference source and provenance; `data/processed/`: active merged data and audit.
- `assets/`: rendering resources and generated screenshots.
- `docs/`: review findings and paper assets.
- `archive/`: legacy scripts, datasets and prototypes, retained for reference.
- `AI_first/`: existing project/process materials.

Scientific conventions: [Astropy coordinate transforms](https://docs.astropy.org/en/stable/coordinates/transforming.html) and [IAU constellation boundaries versus star patterns](https://iauarchive.eso.org/public/themes/constellations/).

### Spacecraft, landing sites and science-fiction subsets

Galaxies mode now has **Spacecraft & landers** and **Science-fiction subsets** entry buttons, mirrored in the local browser companion. The source-linked spacecraft view uses a dated public snapshot and available official 3D models. Surface sites retain coordinate/image uncertainty. Fiction tags support an individual book/film, a universe, all entries, union/intersection of selected works, and reusable subset export. The initial bibliography includes Project Hail Mary and Bobiverse; indexing is explicitly incomplete.

See [data coverage, provenance and rebuild instructions](docs/space_exploration_and_fiction.md) and [Mars rover driving feasibility](docs/mars_rover_simulation.md). The fiction catalogue is available as JSON and SQLite in `datasets/galaxy_atlas/`.

Science-fiction subsets now cover all six Bobiverse books with partial, source-linked star concordances and gold highlights in the main starmap. See [fiction subsets](docs/space_exploration_and_fiction.md). A bounded Jezero driving demo uses real HiRISE heights/imagery and Perseverance drive positions; see [Mars demo and controls](docs/mars_rover_simulation.md).

## Development direction and programme plans

Start with the [comprehensive staged project update plan](docs/STARMAP_STAGED_PROJECT_UPDATE_PLAN.md):
Stages 0–3 complete the approachable galaxy experience, 4–6 finish optional
investigation and release quality, and 7–12 sequence the wider domains,
learning packs, scientific layers and later presentation/deployment options.

The [MoveSpeed storage, retrieval and acquisition plan](docs/STARMAP_DATA_STORAGE_AND_ACQUISITION_PLAN.md)
defines the move from Samsung/internal bulk stores, bounded internal runtime
caches, new-source priorities and storage-to-frame performance tests.

Supporting planning entry points: [what the app already implements](docs/STARMAP_CURRENT_APP_REVIEW.md),
[visual exploration, learning and scientific depth — detailed delivery plan](docs/STARMAP_EXPERIENCE_DELIVERY_PLAN.md),
and the retained [galaxy scientific capability backlog](docs/STARMAP_GALAXY_SCIENCE_DELIVERY_PLAN.md).
The default experience leads with visualisation; explanations and scientific
tools appear on request. The [stellar catalogue and coverage plan](docs/STARMAP_STELLAR_CATALOGUE_AND_COVERAGE_PLAN.md)
and [preserved documents, artwork and sources](docs/archive/STARMAP_PRESERVATION_INDEX.md)
were synced from GitHub in commit `57315aa`.

Production development continues in the existing native Rust desktop workspace
at the repository root (`crates/`), preserving the Python BCO1 reference demo
and the current Mars rover implementation. The HTML study is a visual and
interaction reference; web migration and touch/kiosk deployment are later
optional decisions. These plans describe proposed work and must be reconciled
with the native application and verified data already implemented above.

- [Integrated programme roadmap](docs/STARMAP_PROGRAMME_ROADMAP.md)
- [Native Rust development plan](docs/STARMAP_NATIVE_RUST_DEVELOPMENT_PLAN.md)
- [Cosmological mapping](docs/STARMAP_COSMOLOGICAL_MAPPING_PLAN.md)
- [Interstellar dust integration](docs/STARMAP_DUST_INTEGRATION_PLAN.md)
- [Solar System, missions and education](docs/STARMAP_SOLAR_SYSTEM_AND_EDUCATION_PLAN.md)
- [Lesson library](docs/STARMAP_LESSON_LIBRARY.md)
- [UX/UI design specification](docs/STARMAP_UX_UI_DESIGN_SPECIFICATION.md)
- [BCO exhibition and presenter plan](docs/STARMAP_BCO_EXHIBITION_PLAN.md)

## Interface design prototype

[Open the high-fidelity design study](docs/ui-prototype/README.md) for Explorer, Education, Scientific, Missions, Rover, Experiments, BCO exhibition, Presenter and Audience views. The standalone HTML prototype uses local illustrative assets and serves only as a visual and interaction reference for the native Rust implementation; it is not the production frontend.
