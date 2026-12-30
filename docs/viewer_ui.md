# Native viewer interface

Run `cargo run --release --locked -p starmaps-app` from the repository root, or `./target/release/starmaps-app` after building. Normal startup uses **Current**. Choosing another catalogue changes the running view and leaves the startup default unchanged. The Python reference viewer is unchanged by this interface update.

## Shared layout

- The top bar selects **Current**, **Hipparcos**, **Gaia · bright / nearby**, **Gaia · galaxy** (the existing `galaxy-preview` star view), or the separate **Galaxies · F5** mode. Stellar modes retain **3D map** and **Sun sky**. [Galaxies](galaxies_mode.md) has its own 3D map, Earth sky and image gallery, with independent Mpc coordinates, filters and camera; it does not add external galaxies to Gaia's stellar records.
- The resizable sidebar separates **Gaia selection · Galactic centre**, **Camera**, **Appearance**, **Scientific subsets**, and collapsed data/download details. It scrolls on shorter windows. Advanced display limits, measurement metadata and shortcuts collapse independently.
- The footer separates records within the **draw limit**, all records passing the **selection**, and stars **on screen**. A drawn record may be outside the camera field or overlap another glyph. On-screen counts describe submitted glyphs, not individually distinguishable visible points.
- Clicking a star opens a movable, scrollable **Star measurements** inspector with its exact ID, photometry, colour provenance, distance availability and, where available, model intervals and sampling weights. Supplementary Hipparcos V photometry stays labelled. Escape closes the download window first, then star information, then the viewer.

| Mode | Main controls |
| --- | --- |
| Current / Hipparcos / Gaia · External | Distance radius in pc, 10/100/1,500 pc presets, point size, optional display budget |
| Current / Hipparcos / Gaia · Sun sky | Orion target, 20–80° field of view, fixed-position dragging, mouse-wheel zoom, point size |
| Gaia · Sun sky | Very-bright supplement toggle, explicitly labelled Hipparcos V fallback |
| Galaxy · Individual stars | Face-on / edge-on, continuous view scale in pc, reset to Galactic centre, distance intervals, optional faint density overlay |
| Galaxy · GC selection | 3D radius from GC (30 kpc default), optional height cut (off), 12-sector occupancy; independent of camera scale |

The point-size slider changes illustrative glyph sizes. Native magnitudes and catalogue colours are preserved. External excludes unknown or unapproved distances. Sun-sky membership does not depend on External's radius or draw budget. Galaxy starts with individual stars and density overlay off; the dense nearby core remains an explicit command-line option.

## Legacy coverage sample versus survey population

Under **Advanced sampling diagnostics → Load legacy Sun sky-cell sample**, **Equal sky/distance quotas** retains the original equal-quota Sun-centred sky/distance selection. It is useful for seeing where data exists. Its point density is deliberately distorted: comparable numbers in a 0–0.3 kpc shell and a 50–100 kpc shell create a strong artificial concentration around the Sun. Zooming out or changing the orbit centre does not correct this.

**Survey population** uses Gaia's global `random_index` ordering instead. Every verified stratum retains its first k ranks; the smallest retained final rank among truncated populations gives a bound below which no eligible source in the verified footprint can be missing. Fully retained small/empty populations do not limit it. The viewer merges that recovered global prefix, applies the draw budget in rank order, and withholds invalid-distance records without backfilling later ranks. It uses actual stars and unchanged positions, native colours, photometry and distance intervals. It does not duplicate points or make sampling weights change stellar flux.

The usable count depends on the least-complete retained prefix. A fixed-size requested prefix is recovered only when enough safe source records exist; capacity-limited counts and incomplete footprints are shown explicitly. As the downloader extends prefixes, available detail grows automatically. The 256-per-stratum display limit does not constrain this mode. The optional nearby-core overlay is kept separate and cannot be combined with the population mode.

```bash
./target/release/starmaps-app --catalogue galaxy-preview --galaxy-distribution population
# Compare the same native data with the original coverage allocation:
./target/release/starmaps-app --catalogue galaxy-preview --galaxy-distribution coverage
```

This changes display selection, not which catalogue stars are acquired. The population remains the selected **Gaia/GSP-Phot survey**, not a volume-complete Milky Way census. Extinction, missing observations/APs and model-distance errors remain. Separate Galactocentric radius/azimuth/height diagnostics are needed to identify physical regions without retained evidence; those gaps must not be filled by moving stars or assuming a spiral model.

## Download and coverage counts

**Downloads & acquisition coverage** is available while comparing any catalogue. Its count belongs to the Galaxy model sample, not the catalogue currently selected in the top bar. **Transfer details** expands cumulative network bytes, speed, ETA and disk details. **Downloads & coverage** opens the full sky-cell/distance grid.

The counters describe different stages:

1. **Downloaded stars**: records in the committed downloader checkpoint.
2. **Model stars loaded**: records in the most recent independently verified Rust preview. A newer checkpoint can briefly exceed this while verification runs.
3. **Pairs with samples**: cell/range combinations containing retained samples, including early eight-star prefixes.
4. **Pairs at coverage target**: combinations with the planned 256-record prefix, or all records in a smaller/empty verified population.
5. **Drawn / selected / on screen**: draw limit, selected retained records before that limit, and camera projection. The draw limit is independent of scientific selection.

The sky has 192 HEALPix level-2 cells. Nine distance ranges from the Sun produce 1,728 joint pairs. Reaching all cells and all ranges separately does not imply every pair is sampled or that the Galaxy census is complete. GSP-Phot distances remain model estimates with retained native uncertainty intervals.

The unattended bulk downloader transfers and validates complete files before publishing stars. A large cell can advance its byte counter for many minutes while its verified star count remains unchanged. **Auto-refresh verified stars** checks every five seconds, retaining the current camera and selected ID; failed verification keeps the previous scene. Transfer telemetry never triggers a catalogue reimport on its own.

The ongoing downloader has no cumulative network-transfer allowance. The saved allocation, bounded raw cache, writer reserves and **at least 10 GiB free disk space** remain enforced. The UI only reads local progress; it makes no Gaia or AI requests.

## Scientific subsets, full canvas and Structure analysis

**Gaia · galaxy / F4** starts with **GC-centred spatial sample**, using the existing verified centre-detail cache. The alternative **Observed Gaia counts** retains the global random sample and preserves the observed distribution, including its concentration near the Sun. These are display sampling policies over the same archive, not interchangeable density estimates. Current remains the application's startup default.

Both modes apply an explicit **3D radius from the Galactic centre**, initially **30 kpc**, to retained verified model positions. An optional **|z| height** restriction starts **off**: no disc is imposed. These cuts precede the draw limit, never move coordinates, and do not depend on camera zoom or pan. Clear the radius limit to inspect the full retained model extent. **GC sector occupancy** counts selected records in 12 azimuth sectors and GC distance bands before drawing; occupancy is not completeness. The guide convention is Sun=(−8.2,0,0) kpc, GC=(0,0,0).

**Optional distance-quality cuts** starts collapsed and off. Native interval-width and parallax-SNR thresholds remain explicit, initially 20% and 10 when enabled. A parallax cut favours nearby stars; neither cut certifies distance accuracy. Full-archive counts, retained preview size and selected/drawn records are separate. See [the selection review](gaia_gc_selection.md) and [sampling details](gaia_population_preview.md).

**Scientific subsets** selects native published O/B/A/F/G/K/M/UCD/AGBC/WD labels, other classifications or UNKNOWN, and optionally confirmed NASA planet hosts. Quality flags/provenance appear in the star inspector. UNKNOWN includes records not yet enriched. Types are not guessed from colour; no host tag does not imply no planets. Filtering applies before the draw budget. Galaxy type-filtered points do not acquire a valid new population weight; the faint density overlay is disabled when filtering. The Structure analysis window follows the same GC volume, type/host and distance-quality selections **before the draw limit**. Original weights are preserved without recalibration for subsets.

The [database and acquisition guide](star_database.md) distinguishes full-row main/AP products, the indexed database snapshot and the original 6.8-million-source model sample. **Milky Way (Gaia) / F4** now uses the [native archive rendering importer](gaia_render_importer.md) by default. The two main sample choices use the bulk archive; the old Sun-centred sample is under **Advanced sampling diagnostics**. Archive mode reports processed source rows, matched candidates with valid native distance intervals, sampled stars loaded, ready/imported native regions and distance bands from the Galactic-centre guide. It allocates finer detail near that guide without moving any star. The original Sun-centred cell/range grid remains specific to the legacy diagnostic. A separate archive progress section shows downloaded source rows, overlapping AP rows, verified files, compact bytes, transferred bytes and retained allocation. These counters do not claim that every archived source has entered the 3D renderer. Type/host filters apply to retained preview points; the full database remains separately queryable. Current remains normal startup default.

All External views now share left-drag orbit, right/middle/Shift-left-drag pan and mouse-wheel dolly. Current, Hipparcos and Gaia use one **Visible radius pc** control: the wheel changes the camera scale and the displayed distance range together. The guide sphere stays the same size on screen while zooming; zooming out includes more distant stars, and zooming in focuses on the nearer volume. The separate selection/camera sliders are removed. Galaxy selection remains independent of camera zoom. Sun sky retains a fixed observer and changes only orientation/FOV. **Full canvas** hides reserved control panels; Tab restores them. F11 toggles fullscreen. Escape closes floating panels/inspection, exits fullscreen or restores controls before quitting.

Current's optional guides are three orthogonal great circles in ICRS coordinate planes, drawn with the same perspective and origin as stars. Front/back halves use solid/dashed segments, and near-plane gaps are not bridged. These are reference geometry, not catalogue objects. The full star viewport is rectangular. A Sun-centred 100-kpc model selection can still have a curved spatial boundary; the renderer never stretches or relocates actual stars to fill it. An actual Current star was verified at logical pixel (1368,855) in a 1440×900 full canvas, outside its inscribed ellipse.

**Structure analysis** opens four live, nearest-neighbour **unsmoothed** histograms: face/edge-on selected counts and sums of original N/k survey weights. Native model positions are unchanged. Axes use kpc, the default pixels are 0.25 kpc, legends are logarithmic, and Sun/GC guides are labelled. Hover reports bin coordinates, selected record counts and original weight sums. Weights do not correct extinction, incompleteness or distance bias, and are not recalibrated for selected subsets. Zero means no retained evidence, not physical emptiness. The display follows the verified model-sample hash and selection generation in memory; no Python or network request is needed. The GC verifier independently checks selected memberships, bin totals and native GPU projection coordinates against Astropy.

```bash
./target/release/starmaps-app --catalogue galaxy-preview --galaxy-distribution population
./target/release/starmaps-app --catalogue galaxy-preview --structure-analysis
./target/release/starmaps-app --catalogue hipparcos-1997 --view sky --star-type O
./target/release/starmaps-app --catalogue gaia-dr4 --view sky --planet-hosts
./target/release/starmaps-app --hide-controls
```

## Verification commands

```bash
cargo build --release --locked --offline -p starmaps-app
cargo test --locked --offline --workspace
./.venv/bin/python scripts/capture_rust_viewer.py
./.venv/bin/python scripts/verify_rust_viewer.py
./.venv/bin/python scripts/verify_galaxy_autorefresh.py
./.venv/bin/python scripts/verify_gc_selection.py --output data/processed/galaxy_preview_verification/gc-review-new
```

The capture script covers the six catalogue/projection combinations. The runtime verifier compares membership, units, colours and projection coordinates with independent Python/Astropy references. The refresh verifier exercises automatic growth, deliberate checksum rejection, retained previous scene, and retry recovery using isolated fixtures. It does not change the live download checkpoint.
