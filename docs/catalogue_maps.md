# Full-catalogue images and spiral-structure work

**Full-catalogue maps** is an additional Rust viewer window, available from the top toolbar in every stellar mode. Current remains the startup default. The ordinary star viewer and its individual stars remain available when this window is closed.

```bash
./target/release/starmaps-app --catalogue-maps
# Or open a particular image directly:
./target/release/starmaps-app --map-frame detail_face
./target/release/starmaps-app --map-frame full_edge
```

Choose **Face-on** or **Edge-on**, then **Entire extent** or **Central 60 kpc**. Drag to pan, use the wheel to zoom, and **Fit image** to reset. Hover to inspect an exact integer record count and physical coordinates. Textures use nearest-pixel filtering; zoom does not invent resolution below the native 200-pc or 50-pc bins. Colours show logarithmic **record counts per pixel**, not flux, mass density, or a simulated photograph.

The images reuse the [completed full Gaia render](full_gaia_render.md). Each full image contains **all 975,641,818 eligible native model positions**, counted once, with **zero outside the frame**. Both integrate the complete third coordinate. No live draw limit, GC selection sphere, spatial thinning, population weights, smoothing, fitted arm curves or gap filling affects them. Full bounds are ±110 kpc. The central 50-pc images crop only the displayed two coordinates:

| Image | Records in frame | Outside displayed crop |
| --- | ---: | ---: |
| Full face-on | 975,641,818 | 0 |
| Full edge-on | 975,641,818 | 0 |
| Central face-on | 959,267,926 | 16,373,892 |
| Central edge-on | 964,448,972 | 11,192,846 |

The original main catalogue has **2,000,033,276 source entries**. The eligible 3D population applies the already verified stellar-probability, native model-distance/interval, direction and epoch rules. Other entries stay in the database with their actual classification/missing-data state; no distances are fabricated to make every source appear in 3D. AP measurement rows overlap main-source identities and are not extra stars.

## GC origin, acquisition and spiral arms

The live Galaxy view orbits the **GC guide**, and its retained-point selector can apply an explicit GC-centred radius. Those are display/selection choices. The current [bulk acquisition](../datasets/galactic-acquisition/README.md) keeps full published StarHorse files across the sky with **no GC radius, Sun-distance quota or quality thinning**. The original Sun-shell coverage sampler is a separate historical diagnostic, not the current full-file acquisition policy.

Coordinates use the common guide convention: **GC=(0,0,0)** and **Sun=(−8.2,0,0) kpc**. Changing the origin does not change the observed catalogue population. The full Gaia result remains Sun-centred even without thinning: **77.97%** of these eligible model positions lie within five kpc of the Sun. Extinction, Gaia's selection and distance inference remain relevant. The faint native ~100-kpc envelope is not a measured physical edge of the Galaxy or viewport clipping.

Spiral-arm work uses populations associated with recent star formation: the [Gaia young layer](gaia_young_layer.md), [radio maser tracers](maser_tracers.md), and published Cepheid distances. Published nearby Gaia maps compare young-star overdensities and young clusters; their analysis differs from a plot of the entire mixed-age catalogue. [Gaia Collaboration, Drimmel et al.](https://arxiv.org/html/2206.06207v3).

The complete **3,424-entry Skowron et al. 2025 Cepheid table** is now acquired from its explicitly linked publisher MRT, independently decoded field by field against Astropy, and indexed separately at `datasets/cepheid-tracers/tracers.duckdb`. Native survey identity, exact Gaia DR3 ID, all three reported distance estimates and uncertainties, mid-IR photometry/extinction, variability period/mode, native model age and Q remain intact in **28 Parquet columns including the raw record**. Its native distance units are **pc**, age units **Myr**; missing Q sentinel `9999` is preserved natively and represented as null in the derived inspection table. The coordinate epoch is unspecified; no propagation or DR4 association is performed. [Publication](https://arxiv.org/abs/2406.09113).

![Actual full Gaia count image and separately selected Cepheid points](../datasets/cepheid-tracers/verification/gaia-cepheid-comparison.png)

This comparison adds no arm labels, curves or synthetic stars. An explicit exploratory **known Q<5 and native age ≤200 Myr** subset contains **2,554 entries**, with **2,549** inside the displayed face-on 60-kpc crop. It is not a reproduction of the published dynamical-age selection. The complete native table includes **12 reported distances beyond 50 kpc**, up to **180.882 kpc**, and four unknown Q values. Q alone is therefore not a sufficient reliability filter. Those records remain stored; they have not been promoted into the active Galaxy view or declared reliable Galactic arm members.

The next scientific comparison is the published young-Cepheid selection and its outliers, followed by associations with the separate young-star and maser populations. Cepheids can complement the sparse maser footprint, especially in the third and fourth Galactic quadrants. Extinction and heterogeneous survey coverage still limit the map. [Drimmel et al. 2025, Spiral Structure](https://arxiv.org/abs/2406.09127).

## Publication and verification

The new map cache is `datasets/catalogue-maps/gaia-full-v1/`: four little-endian uint64 rasters, a manifest and pinned original reports. It adds **42.4 MB of integer rasters** and does not rescan or redownload the Gaia archive. Original NumPy histograms are indexed `[x,y]`; publication explicitly transposes them to texture rows `[y,x]`. Every pixel remains an exact original count.

Rust verifies file hashes, units, expected source population, unique frame identities, byte dimensions, maxima and exact in-frame/out-of-frame accounting before displaying the maps. Counts are shaded independently of the live scene; sidebar star filters do not change this image. Epochs and distance uncertainty measurements remain in the native source products and original eligibility report. The image itself does not spread sources across their uncertainty intervals.

The [verification report](../datasets/catalogue-maps/verification/verification.json) records:

- Every published integer pixel matches the correctly oriented verified source array; pixel-based centroids agree with independently recorded native coordinate centroids.
- **320 actual GPU pixels** checked across four images, with RGB discrepancies no larger than one byte value.
- All full-frame sums equal **975,641,818**; central crop counters are exact.
- Normal startup remains Current with the maps closed, and protected catalogue hashes are unchanged.
- **22 focused Python tests and 52 Rust library tests passed**, excluding the unrelated whole-extragalactic-image inventory test.

[Central face-on capture](../datasets/catalogue-maps/verification/detail_face.png) · [Edge-on capture](../datasets/catalogue-maps/verification/detail_edge.png).

```bash
./.venv/bin/python scripts/publish_catalogue_maps.py
./.venv/bin/python scripts/download_cepheid_tracers.py
./.venv/bin/python scripts/plot_cepheid_comparison.py
PYTHONPATH=src:tests ./.venv/bin/python -m unittest \
  test_catalogue_maps test_full_gaia_render test_maser_tracers -v
cargo test --locked -p starmaps-app --lib -- \
  --skip prepared_galaxies_are_not_stars_and_images_are_verified
cargo build --release --locked -p starmaps-app
./.venv/bin/python scripts/verify_catalogue_maps.py
```

Background bulk downloads and hourly progress checks continue unchanged. Large products remain on the external disk, with 20-GiB working reserves protecting the 10-GiB physical minimum. Native catalogue completeness and numerically correct rendering establish what the stored data show; neither proves a complete observational census of the Milky Way.
