# Siena Galaxy Atlas and JPL small bodies

Current remains the startup catalogue. Both acquisitions use the mounted
`/Volumes/Samsung_T5` disk and independent ordinary Python supervisors. They
continue without model calls or hourly prompts. Each writer checks a 20 GiB
reserve on both volumes, protecting the requested minimum of 10 GiB physical
free space. A missing disk, STOP file or scientific blocker pauses work.

## Siena Galaxy Atlas 2020

The complete [SGA-2020 catalogue](https://www.legacysurvey.org/sga/sga2020/)
contains **383,620 distinct SGA_IDs**. Both native FITS tables are retained:
ELLIPSE has 123 columns and TRACTOR has 162. These are measurements of the same
galaxies, not two populations. All rows, native numeric widths, vector lengths,
element masks, NaNs, units, errors, flags and original FITS headers are preserved
in source-qualified Parquet tables and checked against the original FITS.
The original 715,896,000-byte FITS is retained unchanged, with HTTP version
metadata and a local SHA256. A local digest is not claimed to be a publisher
checksum for that catalogue file.

Native SGA positions are the supplied Tractor RA/DEC. D25_LEDA and D26 are
**angular diameters in arcminutes**, not radial distances. Z_LEDA is a
heliocentric redshift; its documented -1 sentinel is unknown. We do not infer a
cosmological distance or uncertainty. The native SGA catalogue consequently
starts in Sky and has no invented distance-map points.

The illustrated atlas can use **95,740 separately identified HECATE distance
measurements**, linked by unique positive PGC and a separation no greater than
30 arcseconds. The SGA direction stays unchanged. Native HECATE D, E_D, 68% and
95% bounds, the source path and digest remain explicitly associated; they do not
become SGA measurements. All 287,880 remaining SGA entries stay sky-only. Six
PGC matches with larger position disagreement remain unresolved. No nearest
neighbour, name guess, group mean or inferred error fills these gaps.

### Observed images

The queue acquires only the documented `*-largegalaxy-image-grz.jpg`
observations and corresponding `*-largegalaxy-image-r.fits.fz` registration.
It never uses model or residual products. **Both complete files must match the
publisher's per-group SHA256 list**. Group originals are shared between members.
Native JPEG/FITS dimensions, TAN WCS, source coverage and central image signal
are checked. A 512-pixel display cutout is a documented bilinear resampling
through the native FITS WCS, with the JPEG/FITS vertical flip handled explicitly.
Original bytes and source WCS remain available. No unseen structure is inferred.

SGA galaxies with separately linked distances use the same bounded,
photo-coloured point volumes as HECATE in 3D. Added depth and intrinsic shape
are explicitly illustrative, using the Andromeda sampler; source photographs
remain registered 2D observations in sky views and the inspector. Native D26
sets the model radius. A measured background/angular aperture changes display
alpha; model colours come from the cached observation. Unknown-distance objects
remain sky-only. Six-pixel enlargement changes only the display glyph. Original
catalogue coordinates, linked-distance provenance and measurements stay fixed.
See the [3D shape review](galaxy_3d_shape_review.md) for limits and performance.

One queue entry exists per SGA_ID. Internal image keys use `2^62 + SGA_ID` to
avoid collisions with legacy HECATE PGC keys; this tagged value is **not a PGC**
and is never a scientific identifier. In the combined atlas, a verified SGA image
with a reviewed PGC link suppresses the matching HECATE image/marker. Existing
model representations also suppress their duplicates. Separate catalogue rows
remain queryable. Source checksums, image IDs and retrieval receipts are retained.

The queue refreshes the viewer index every completed target; the app probes it
every five seconds. Every verified image is accessible in the paged browser and
the atlas overview. Full-detail texture resources remain bounded. Partial
footprints, failed QA and products over the reviewed 64 MiB **per-product**
transfer bound are held explicitly, never substituted with generated detail.
This is not a 64 GiB total allocation. The disk reserve limits the growing queue.

From the repository root:

```sh
./target/release/starmaps-app --catalogue galaxies --galaxies-catalogue sga --galaxies-view images
./target/release/starmaps-app --catalogue galaxies --galaxies-catalogue illustrated
```

Choose **Siena Galaxy Atlas 2020 → Images**, then click a photograph to approach
it. Sky also includes entries without native distances. Esc/scrolling out returns
to the atlas. The inspector labels any linked HECATE distance and uncertainties.

```sh
./.venv/bin/python scripts/download_sga.py status
./.venv/bin/python scripts/run_catalogue_acquisition.py status --control datasets/sga-2020
```

Control files are `datasets/sga-2020/`; native files, observations, derivative
receipts, Parquet, Arrow and `catalogue.duckdb` are under
`/Volumes/Samsung_T5/starmaps/sga-2020/`. The database exposes `native_ellipse`,
`native_tractor` and `catalogue_objects`. Join tables by SGA_ID, not row order.
Published known-bad quantities in individual group ellipse-fit files are not used;
the corrected main catalogue is retained unchanged.

For a fresh, reviewed acquisition, the stages are `download_sga.py native`,
`download_sga.py prepare`, `publish_sga.py`, then `download_sga.py run`.
Do not launch a second worker while its runner/supervisor lock is held.

## JPL Small-Body Database

The initial [JPL SBDB Query API](https://ssd-api.jpl.nasa.gov/doc/sbdb_query.html)
inventory measured **1,608,248 objects**. The acquisition requests all 79 fields
returned by the native field inventory plus the separately documented `kind`
field: 80 fields in total, with `full-prec=true`. The pilot estimates roughly
1.1 GiB of native JSON; the reviewed peak budget also covers Parquet and census
products. Live counts and completion are in `datasets/jpl-sbdb/status.json` and,
only after full validation, `manifest.json`.

All orbital and physical measurements, native nulls, units and supplied sigmas
are retained. Epoch and time of perihelion are **Julian dates TDB**;
epoch_mjd is MJD TDB. Semimajor axis/perihelion/aphelion are au; angles are degrees;
physical diameters are km. Native equinox, orbit_id, producer and source response
metadata remain intact. Query sigmas do not provide a covariance matrix; none is
reconstructed. Osculating elements are not current ephemerides. This importer
does not add invented positions, trajectories, shapes or rotation phases.

Requests are serial, with a product-specific contact User-Agent and server-error
backoff, following [JPL's API policy](https://ssd-api.jpl.nasa.gov/). Stable SPK-ID
keyset pages replace moving offset pages, through a pinned maximum SPK-ID.
Completed response/product pairs are reused only when their checksums, schema,
units and ID interval still match. Interrupted dynamic HTTP responses restart
their one bounded page; bytes from different responses are never appended.

A final single-response ID census must match the downloaded identities exactly,
with no duplicate SPK-ID, before the database becomes available. The capture is
explicitly **time-spanning**, not an atomic orbit-solution snapshot. Raw HTTP JSON
and hashes stay sealed. Parquet stores canonical JSON scalar cells, preserving
numeric strings versus JSON numbers and exact decimal digits; a readable SQL
view decodes them without rounding values into binary floating point.

The completed database is
`/Volumes/Samsung_T5/starmaps/jpl-sbdb/catalogue.duckdb`, with
`native_json_scalars`, `native_measurements`, `catalogue_objects` and
`final_census`. There is one entry per native SPK-ID for this local catalogue
capture. Asteroids/comets are not added to galaxy or stellar tables.

In **Solar System**, expand **JPL small-body database**. The completed 1,608,248-entry
capture passed its exact final ID census on 27 December 2026. Search names,
designations or SPK-IDs, optionally selecting an orbit
class and Near-Earth objects. Results are paged local queries, with every field,
unit and native missing value visible. The viewer stays responsive while querying.

Open the Solar System directly with:

```sh
./target/release/starmaps-app --catalogue galaxies --galaxies-catalogue illustrated --inspect-id Sun
```

```sh
./.venv/bin/python scripts/download_jpl_sbdb.py status
./.venv/bin/python scripts/run_catalogue_acquisition.py status --control datasets/jpl-sbdb
./.venv/bin/python scripts/query_small_bodies.py --search Ceres
./.venv/bin/python scripts/query_small_bodies.py --class TNO --limit 25
```

## Verification

```sh
./.venv/bin/python -m unittest discover -s tests -p test_sga_sbdb.py -v
cargo test --locked --offline -p starmaps-app --bin starmaps-app
cargo test --locked --offline -p starmaps-app --bin starmaps-app sga_volume_keeps -- --ignored --nocapture
```

`datasets/sga-2020/verification/` contains real native GPU captures of the SGA
browser, a linked-distance object, an unknown-distance object and normal Current
startup. Sixteen original JPEG/FITS pairs were checked independently for publisher
hashes, orientation and WCS registration. Native FITS-to-Parquet verification
covers all rows and columns. Unit tests cover vector masks/NaNs/widths, exact JPL
decimal values and units, duplicate/truncated IDs, resume corruption and missing
or extra final-census identities.
