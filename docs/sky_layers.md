# Sky figures, complete object layers and existing measurement providers

The native Rust viewer now uses derived, typed products over the existing catalogues. The original catalogue files and the original 503 photographed galaxy models remain unchanged. Current is still the startup star catalogue.

The work follows the five stages in the catalogue review:

1. A read-only registry exposes 13 provider namespaces, including the central star database, native distance providers, cluster/variable-star publications, newly completed stellar products, and the small display database. It attaches only requested databases and never duplicates billion-row data. Identifiers remain qualified by catalogue/release. NASA is included in the derived metadata registry.
2. All 88 constellation figures, plus the Big Dipper asterism, are selectable in sky view; external 3D inspection keeps an active figure. See [Earth sky](earth_sky.md) for all/none/subset controls, Dublin time, the horizon and Solar System planets. Graphs come from the existing `archive/python_scripts/constellationship.fab`. Duplicate undirected edges and self-edges are removed in the derived product. Big Dipper is an explicit seven-star subset of Ursa Major; Plough is an alias. HIP 55203 uses its native sexagesimal direction because numeric coordinates are absent. All 746 distinct anchors from the full figure file are retained. The original graph is untouched.
3. Every one of the 6,488 held NASA planets and 204,733 HECATE galaxies is searchable and available as a separate typed layer. There are 6,460 planet rows and 204,720 galaxies with positive native host/object distances. The 28 planets and 13 galaxies without such distances remain sky-only. The full 704-column NASA table and all original HECATE columns remain queryable. The old indexed host subset does not restrict this planet layer. Galaxy points do not require individual images; the 503 prepared models remain optional detailed visuals.
4. Existing Cepheids, clusters, masers, RRab and a bounded StarHorse comparison sample have independent population/profile controls. Native uncertainties, flags, ages, methods and identities are retained. An exact EDR3-ID lookup compares StarHorse and both Bailer-Jones methods without averaging or replacing a Gaia distance. The full StarHorse and Bailer-Jones providers are available through the registry. NASA co-reported DR3/DR4 host identifiers are recorded as host evidence; they are not promoted to an authoritative stellar best-neighbour mapping. No such general mapping was present in the held inputs.
5. Selective expansion uses the newly completed local PS1 RR Lyrae and Gaia red-clump catalogues: 10,000 deterministic RRab-score-selected candidate rows from 239,044 native rows, and every 1,000th native red-clump row (8,729 from 8,729,562). Their full native databases remain queryable. These are explicitly bounded exploratory display pilots. GLADE+, DECaPS inference, additional planet-candidate tables and OpenNGC/addendum were not acquired because this task specifies existing data. The expansion inventory records these missing inputs rather than substituting invented objects.

## Using the viewer

Open **Sky patterns & catalogue objects** in the left controls. Select a figure to centre it; switch between **Earth sky** and **3D map**. Figures are pinned independently of the ordinary star draw budget and magnitude/type filters. Use the catalogue search for a planet name, host name, PGC identifier, galaxy alias or tracer identity. Search covers every published object, including unlinked planets and sky-only entries. Planets at a common host remain separate selectable records in the inspector.

In sky view, the complete figure is an Earth/Sun-perspective angular pattern. The 3D map keeps reviewed positions separate from an optional uncertain pattern-star overlay. **Include uncertain pattern-star distances** is enabled initially: it adds native Hipparcos inverse-parallax estimates only at parallax/error ≥ 2, using amber rings and dashed amber connectors. This is an exploratory display threshold, not a validated distance policy. Native parallax and its formal error are available on inspection; transformed endpoints are not posterior intervals. The original reviewed distances are unchanged. Orion has 7 reviewed and 14 uncertain anchors, including Betelgeuse, Rigel and the belt stars; one much weaker measurement remains sky-only. The complete figure remains in the Earth-sky inset. Ursa Major has 16 reviewed anchors; both dippers have all seven. No common depth is assigned. Native epochs are retained; this is not a date-propagated apparent-sky calculation. Pattern stars are clickable and searchable by name/HIP ID; Betelgeuse also accepts the search spelling Beatlegause.

Enable **Exoplanets** or **HECATE galaxies** separately. Planet markers locate the host system, not resolved planetary orbits. HECATE points carry the native distance method, uncertainty endpoints, aliases, morphology and angular dimensions. **Fit all HECATE galaxies** accounts for the complete positive-distance range, including the roughly 435 Mpc maximum. The ordinary map supports that scale while an object layer is enabled. F5 opens the existing independent Mpc atlas, which now also offers the complete catalogue layer/search alongside its photographed subset. Its photographed-model filters are labelled separately.

Object marker size is independent of ordinary star brightness. Galaxy markers use a batched mesh; opening the whole catalogue projects over 200,000 positions each frame and uses more memory/CPU than the old small subset. Compressed products expand in memory once and are shared between the two native modes. The full-catalogue capture verifies all 204,720 distance-bearing galaxies in one 3D frame; it is not a hardware-independent performance benchmark.

**Independent structure tracers** selects a publication/population or their overlay. Exploratory profiles are documented in each inspector: Cepheid quality/age/distance cuts, young cluster age/CMD criteria, radio-parallax selection, or the native bounded pilot. Clear the profile checkbox to retain held/review records in the display. Different populations use different colours; interval rendering is optional. The existing Gaia hot-star layer and full-catalogue coverage/uncertainty maps remain available through their existing controls.

Native estimates from different methods are not interchangeable. Positive distance does not certify accuracy. Reported minimum errors, formal errors and posterior percentiles retain their distinct meanings. Cluster distances are not assigned to member stars. Overlapping publications and EDR3/DR3/DR4 entries are not counted as new unique stars. Point allocation, catalogue footprints and extinction can create apparent gaps or concentrations; these controls do not establish or fit spiral arms.

```sh
cargo build --release -p starmaps-app --bin starmaps-app
target/release/starmaps-app --view sky --sky-pattern ori
target/release/starmaps-app --view external --sky-pattern big-dipper
target/release/starmaps-app --view sky --exoplanets
target/release/starmaps-app --view external --hecate --radius 500000000
target/release/starmaps-app --object-id 'Kepler-1711 b'
target/release/starmaps-app --catalogue galaxies --object-id 'hecate-v1.1:2'
```

## Publishing and querying

Run the generator from the repository root with the existing Python environment. It requires the already held source files, including the external volume for the optional native population providers; it performs no network acquisition. The app's published display layers themselves are local and do not require that volume.

```sh
.venv/bin/python scripts/build_sky_layers.py
```

Products live under `datasets/sky-layers/v1`, an atomic symlink to an immutable generated directory. A publication lock serializes builders. Source hashes are checked before/after generation; product hashes are checked by the Rust loader. The loader pins a generation before reading its files. Failed builds leave the published generation intact. JSON display products are gzip-compressed (around 34 MiB total); the small typed DuckDB adds around 34 MiB. Source tables are referenced in place. The original star database and catalogue source selector are not rebuilt or edited.

The display database contains `catalogues`, `providers`, `sky_objects`, `object_counts`, `pattern_vertices`, `pattern_edges`, `planet_host_links`, `planet_release_links`, `stellar_distance_alternatives`, full `planet_measurements`/`galaxy_measurements` views and typed display distance measurements. `object_counts` distinguishes published entries from positioned 3D entries; bounded display products are not represented as full native-catalogue counts. The expansion inventory holds those full native counts.

```python
from starmaps.sky_registry import connect

with connect(("layers", "stars")) as db:
    print(db.sql("SELECT * FROM layers.object_counts").fetchall())
    # Original wide NASA table, including parameters/errors/references:
    print(db.sql("SELECT pl_name,hostname,sy_dist FROM layers.planet_measurements LIMIT 10").fetchall())
    # Existing immutable main catalogue; query only the requested scope:
    print(db.sql("SELECT * FROM stars.catalogues").fetchall())

with connect(("starhorse",)) as db:
    # Native release/table-specific views and their distance measurements.
    print(db.sql("SELECT * FROM starhorse.products LIMIT 1").fetchall())
```

```sh
.venv/bin/python scripts/compare_stellar_distances.py \
  --edr3-id 4704313280294120064 \
  --output datasets/sky-layers/verification/distance-comparison.json
```

This verified example returns StarHorse 5,706 pc, Bailer-Jones geometric 5,146 pc and photogeometric 5,013 pc, each with its own endpoints and quality metadata. A missing StarHorse q8 match means absent from that bounded comparison sample, not absent from the complete native StarHorse catalogue. Exact-ID native lookups can take time to open the external provider's Parquet metadata.

## Verification

```sh
.venv/bin/python scripts/test_sky_layers.py
cargo test --release -p starmaps-app sky_layers --lib
cargo test --release -p starmaps-app --bin starmaps-app
cargo test --release -p starmaps-core
.venv/bin/python scripts/verify_sky_layers.py
```

The checks compare full planet/HECATE identity sets against their native catalogues; retain sky-only and unlinked objects; verify independent Astropy coordinate agreement, failed-publication rollback, hashes, graph normalization, framing and profile selection; and capture the actual GPU viewer. Captures/reports are in `datasets/sky-layers/verification`. This is not an exhaustive manual gesture test.

The figure product preserves the supplied file's historical Stellarium `modern_st` provenance recorded by the old downloader. Native NASA/HECATE/stellar publications retain their original files, references and credits. Image credits/policies and the existing model/observed-data distinction remain in the detailed galaxy atlas.
