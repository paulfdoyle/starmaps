# Verified galaxy catalogue viewer

For full GLADE+ navigation, the viewer now defaults to a [counted density overview](glade_performance.md), retaining every eligible record without sampling. Individual-marker modes remain available under Appearance; loading, filtering and click selection preserve native data.

The [progressive observed-image layer](observed_galaxy_images.md) now adds verified real imagery in the HECATE source. Newly imaged entries use observed planes with unknown depth, and their exact centre dots are suppressed while images are visible. All other catalogue records remain available. Native measurement coordinates/distances stay unchanged.

**Galaxies / F5** opens the full native catalogue-point viewer. It is separate from the illustrated 503-galaxy collection and from **Milky Way (Gaia) / F4**. A normal app launch still opens **Current**.

```sh
cargo build --release --locked --offline -p starmaps-app
./target/release/starmaps-app
# Open the new galaxy view directly:
./target/release/starmaps-app --catalogue galaxies
```

## Available data

Verified snapshot on 26 December 2026; the GLADE figures increase as verified partitions arrive. Counts are native records, not an asserted count of distinct physical galaxies across catalogues.

| Source | All native rows loaded | Galaxy-class records | Distance-map centres | Galaxy sky directions |
| --- | ---: | ---: | ---: | ---: |
| NED-LVS 2026-12-16 | 2,134,938 | 2,106,468 | 2,102,252 | 2,106,468 |
| HECATE v1.1 | 204,733 | 204,733 | 204,720 | 204,733 |
| GLADE+ CDS, first two verified partitions | 1,000,000 | 1,000,000 | 796,706 | 1,000,000 |

NED's galaxy filter includes native `G` and `G_Lens`. Other types, galaxy systems, quasars and stellar labels remain stored and selectable. Of the galaxy-class rows, 4,214 have unusable native distances and two have unresolved native names; those 4,216 rows are held from the distance map. Their supplied directions remain in Sky. HECATE has 13 unusable distances. GLADE retains rows with unknown/invalid distances or `f_dL=0` without assigning distance-map positions. GLADE `G` means a source not identified as a quasar by its contributing catalogues, not independent confirmation of every entry.

Each source is an alternative selection. HECATE, NED and GLADE overlap; their totals are never added together to claim unique galaxies. NED's repeated native measurements remain separate rows with source-file locators. Unknown names do not become fabricated galaxy IDs. OpenNGC and the source-specific Messier tables remain separately queryable in the [acquisition database](../datasets/extragalactic-acquisition/README.md).

The GLADE plan covers **23,181,758 native entries**. This is a download target, not a count already rendered or a census of every known galaxy. The UI shows verified rows and target separately. Failed/CDS-busy responses do not enter the render cache.

## Coordinates and appearance

The **Distance map** is explicitly a native catalogue-distance coordinate plot in **Mpc**, using the supplied J2000 direction and native radial estimate. `x = D cos(dec) cos(ra)`, `y = D cos(dec) sin(ra)`, `z = D sin(dec)`. These J2000 directions use the existing ICRS Cartesian convention without an unprovided frame/epoch correction.

**Luminosity distance is not comoving separation.** NED/GLADE luminosity-distance values remain labelled as such; this view does not silently introduce a cosmology or claim a comoving cosmic-web reconstruction. Native distances, reported errors/intervals, redshifts and method flags remain available in the inspector and original files. Native float32 measurements widen exactly to float64 in the cache; native float64 values remain unchanged. Only the GPU upload uses float32 positions.

**Sky** projects native directions from a fixed observer and includes supplied directions even when distance is unknown. A marker represents one supplied catalogue centre. Its size, opacity and method colour are display controls, not measured galaxy shapes, luminosities or individual stars. No procedural galaxies or missing distances are generated. The viewport is rectangular; there is no circular mask, spatial thinning, brightness limit or hidden point budget. Every eligible record is submitted; the camera and viewport determine which points are on screen. Large-distance outliers can make a fitted catalogue appear small: wheel zoom or **View scale Mpc** changes the camera without removing those records.

## Controls and selections

- Pick **NED**, **HECATE** or verified **GLADE** from the source selector. Search native IDs, names and supplied aliases. `M31` also recognizes a supplied `Messier 031` label; this is label normalization, not an inferred crossmatch.
- Left-drag or arrow keys orbit/look. Right/middle/Shift-left-drag pans the distance map; wheel zooms continuously. Sky keeps the observer fixed and changes direction/FOV.
- **Fit selected catalogue** fits the current selection. **Clear filters** restores all galaxy-class records for the selected projection. The list shows at most 300 entries for usability; this is not a render limit.
- Click a centre or list entry to inspect the native measurements, flags and provenance. **Centre this catalogue object** changes the camera target. **Close inspection** closes the inspector without changing stored data.
- **All native distance estimates** imposes no quality cut. **Exclude unreliable redshift distances** uses NED's supplied redshift-quality flag, retaining independent distance estimates even when the redshift is flagged. It does not invent a comparable flag for other sources.
- **Distance-based estimates** selects NED's adopted `zIndependent` distances and GLADE's `f_dL=2`. HECATE's native `DMETHOD` stays intact but is not mapped to this category without a further method review. GLADE's distance-method meanings follow the [published catalogue description](https://academic.oup.com/mnras/article/514/1/1403/6595338).
- **Reported relative error ≤30%** requires a finite positive reported error and positive distance, with error/distance ≤0.3. Missing errors stay unknown; the threshold is not a guarantee of accuracy. NED retains 1,421,775 galaxy distance centres under this cut in the verified snapshot.
- **Detailed models · Andromeda & 502 more** opens the prepared photo-based models and their stellar/planet drill-down, with catalogue-only markers hidden initially. **Browse all downloaded galaxy images** opens the growing HECATE photograph browser beyond those 503 models. Search or click a photograph to frame the native object; unknown-distance entries stay sky-only. **All verified galaxy catalogues** returns to the point catalogue viewer.

Examples:

```sh
./target/release/starmaps-app --catalogue galaxies --galaxies-catalogue hecate
./target/release/starmaps-app --catalogue galaxies --galaxies-catalogue glade --galaxies-view sky
./target/release/starmaps-app --catalogue galaxies --galaxies-catalogue ned --galaxies-quality error30
./target/release/starmaps-app --catalogue galaxies --galaxies-catalogue ned --inspect-id M31
./target/release/starmaps-app --catalogue galaxies --galaxies-catalogue illustrated
./target/release/starmaps-app --catalogue galaxies --galaxies-catalogue hecate --galaxies-view images
```

For compatibility, an existing `--inspect-id` invocation without an explicit `--galaxies-catalogue` still opens the illustrated/drill-down mode. `--galaxies-dir` explicitly selects that mode as well.

## Incremental publication and storage

`scripts/publish_galaxy_catalogues.py` consumes only sealed acquisition proofs, checks their size/SHA-256 on first normalization, retains every source row, and writes immutable Arrow parts on the external disk. It read-back checks every normalized value, ID, flag, null mask and row count before publishing an atomic local index. Cache fields carry explicit units, native-column labels, available original field metadata and photometric band labels. All original native columns and complete metadata remain in the authoritative Parquet/native files.

```sh
./.venv/bin/python scripts/publish_galaxy_catalogues.py         # one refresh
./.venv/bin/python scripts/publish_galaxy_catalogues.py --watch # ordinary unattended worker
```

Use only one publisher; `.publisher.lock` prevents duplicate workers. `datasets/extragalactic-render/publisher-status.json` and `publisher.log` report it. A changed normalizer requires a restart; an old worker cannot stamp new code's hash on old code's output. A `STOP` file stops it. Errors leave the previous public index intact.

The local index is `datasets/extragalactic-render/index.json`; Arrow parts are `/Volumes/Samsung_T5/starmaps/extragalactic-render/v1/`. Both disks enforce the shared 20-GiB writer reserve protecting at least 10 GiB physical free. The viewer performs no downloads. No AI calls are used by acquisition or publication.

The Rust importer independently checks part hashes, source provenance, unit declarations, row/type inventories and unique source-row locators. It loads/filters off the UI thread and uploads every eligible centre to resident GPU buffers. Vertex buffers split at 128 MiB; only camera uniforms change per frame. The current safety bound is 30 million loaded source rows, sufficient for the reviewed GLADE plan, not an unlimited-memory promise.

The publisher checks for newly sealed products every ten seconds. The viewer checks the local index every five seconds and loads a changed selected source in a worker. It retains the current camera and selected source-row locator across refresh. Unchanged sealed parts are reused. Publication does not wait for the hourly chat timer, and transport backoff does not prevent viewing already verified data.

## Verification

```sh
PYTHONPATH=src ./.venv/bin/python -m unittest discover -s tests -p test_galaxy_render.py -v
cargo test --locked --offline -p starmaps-app --lib extragalactic_catalogue
cargo test --locked --offline -p starmaps-app --bin starmaps-app catalogue_refresh_tests -- --ignored
cargo test --locked --offline -p starmaps-app --bin starmaps-app flight_tests
./.venv/bin/python scripts/verify_galaxy_catalogues.py
```

Tests use bounded real-source fixtures under `datasets/extragalactic-render/test-fixtures/`, with original locators/provenance, and isolated temporary directories under `datasets/`. They check IDs/numeric precision/units, source flags and distance unknowns, no type/row thinning, incremental reuse, and retention of the previous index after a failed proof. The explicit refresh integration test reads the first two actual sealed GLADE partitions and checks increased GPU point bytes, camera preservation and selection preservation. It never writes to the live public index.

`datasets/extragalactic-render/verification.json` records independent complete-source SQL comparisons and generation-specific native Metal captures. The snapshot has **zero native numeric/ID/type/method mismatches** across all three caches. NED map/Sky, GLADE map, HECATE map and M31 inspection have been captured on the real GPU. NumPy independently checks reference projection coordinates and checks visible glyph pixel neighbourhoods. These reference glyphs are an audit subset, not a display sample. Submitted counts are distinct from on-screen counts. Original illustrated-mode flight/drill-down tests also pass.

![Full NED catalogue distance-coordinate view](../assets/images/generated/galaxy-catalogues/ned-map.png)
