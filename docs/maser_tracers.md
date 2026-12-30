# Verified BeSSeL / VERA radio-tracer layer

The Rust Galaxy viewer can overlay published radio maser measurements on Gaia's individual stars. These are **separate tracer entries**, often associated with star-forming regions, rather than extra Gaia stars. Current remains the startup default; the overlay starts off.

## Use the layer

```bash
cargo build --release --locked -p starmaps-app
./target/release/starmaps-app --catalogue galaxy-preview --galaxy-data young \
  --maser-tracers --max-stars 300000
```

In **Gaia · galaxy**, expand **Radio spiral tracers · BeSSeL / VERA** and enable **Show measured maser tracers**. Diamonds are radio entries; points remain Gaia stars. Select a diamond to inspect its native parallax, error, proper motion, velocity and references. The layer also works over the archive preview.

Choose one publication at a time. The Reid compilation already includes VERA measurements: the two tables must **not** be summed as independent physical sources, averaged, or associated with Gaia IDs by position alone. Changing radio controls does not change Gaia membership or its counters.

The default radio cut is **native parallax S/N ≥5**, an explicit project display policy. A slider changes that cut. VERA defaults to its native **SFR** category; its AGB/RSG sources are separately available for diagnostics. Reid's supplied arm codes can be filtered; VERA has no per-row arm labels, so none are assigned. The Reid table does not supply a separate per-row source-type field, and includes named evolved stars; those entries are not silently reclassified.

Use **Fit radio footprint · Galactic centre**, then **Face-on** or **Edge-on**, for the wider footprint. The young Gaia sample's five-kpc boundary remains its scientific selection boundary. Radio entries are selected independently of the Gaia radius/height filters; normal rectangular viewport clipping still applies. **Show radio distance-error endpoints** draws reported radial error limits. A selected marker also shows its finite interval.

For a reproducible global view:

```bash
./target/release/starmaps-app --catalogue galaxy-preview --galaxy-data young \
  --maser-tracers --galaxy-focus core --view-scale 22000 --max-stars 300000
# Add --galaxy-edge-on for the perpendicular view.
# Select the alternative publication with --maser-catalogue vera2020.
```

## Pinned scientific sources and completeness

These are complete **specific publication tables**, not a claim to have acquired every later BeSSeL/VERA measurement.

| Publication | Archived entries | Default qualifying 3D entries | Acquisition and independent check |
| --- | ---: | ---: | --- |
| [Reid et al. 2019, Table 1](https://arxiv.org/abs/1910.03357) | 199 | 168 | [Publisher machine-readable table](https://content.cld.iop.org/journals/0004-637X/885/2/131/revision1/apjab4a11t1_mrt.txt); Astropy and independent native-header byte-slice decoding agree on every field. |
| [VERA collaboration / Hirota et al. 2020, Table 1](https://academic.oup.com/pasj/article/72/4/50/5824859) | 99 | 55 SFR | [Publisher HTML](https://oup.silverchair-cdn.com/article-minimal/5824859), checked against the [versioned author TeX](https://arxiv.org/src/2002.03089v1). Every numeric astrometric, velocity and source-type value agrees; original reference strings from both versions remain stored. |

VERA's 99 entries comprise **68 SFR, 29 AGB and 2 RSG**. Two entries, **G007.47+00.06** and **G021.88+00.02**, lack native parallaxes. They remain queryable with sky coordinates and null distance/XYZ. No kinematic estimate or distance from another publication fills those nulls. Missing proper motions also remain null and do not invalidate a measured parallax position.

All native fields, numeric types, units, nulls and reference metadata survive in typed Parquet: **20 Reid columns including the raw record**, and **18 VERA columns including raw publisher/author cells and reference links**. Original tables, notes and HTTP receipts are retained. The Reid table's reported uncertainty adjustments are already incorporated; this code does not apply them again. Preliminary/in-preparation references retain their historical status.

## Geometry and uncertainty policy

Native parallaxes and errors are in **mas**, proper motions in **mas/yr**, and reported VLSR in **km/s**. Original sexagesimal J2000 equatorial positions remain intact and are treated as ICRS directions for plotting. The unspecified coordinate observation epoch remains null; there is no epoch propagation or velocity extrapolation.

For positive finite parallax `p` and error `e`, the point distance is `1000/p` pc. The lower endpoint is `1000/(p+e)` pc; the upper endpoint is `1000/(p-e)` only when `p>e`. Otherwise the upper limit remains unbounded/null. These are **transformed reported measurement-error endpoints, not Bayesian distance posterior percentiles**. They differ from Gaia's native model-distance medians/percentiles. Formal errors do not establish immunity from calibration or source-structure systematics.

The common plot frame uses Galactic axes translated so that **Sun = (−8.2,0,0) kpc** and **GC guide = (0,0,0)**, with no solar-height offset. This matches the viewer's existing guide; it is not a new fit to either paper's Galactic parameters. Native measurements never move to manufacture spiral structure. No fitted arms or interpolated stars are added.

## Comparison with our Gaia young-star map

![Native measured radio tracers alongside unchanged Gaia hotter candidates](../datasets/maser-tracers/verification/radio-vs-gaia-young.png)

The default Reid subset extends **0.413–20.408 kpc from the Sun**, while our unchanged **12,842 Gaia hotter candidates** are restricted to **distance ≤5 kpc and |z|<300 pc**. Radio positions trace a wider, thin-plane footprint, including six qualifying entries beyond the GC's x-plane. This still leaves a large, strongly uneven footprint; it is not a complete whole-Galaxy star census or an unbiased density map. The published Reid analysis uses arm modelling beyond these individual measurements. [Paper](https://arxiv.org/abs/1910.03357).

Within the matching local Gaia volume:

| Radio selection | Entries inside Gaia volume | Median distance to nearest Gaia hotter point | Entries with a Gaia hotter point within 100 pc |
| --- | ---: | ---: | ---: |
| Reid, S/N ≥5 | 118 | 82.2 pc | 71 |
| VERA SFR, S/N ≥5 | 43 | 63.0 pc | 33 |

This is **population proximity**, not an identity crossmatch, independent distance calibration or a statistical confirmation of named spiral arms. Nearby concentrations are useful qualitative checks, while selection effects, crowding and uncertain Gaia model distances remain. Native radio arm labels do not become Gaia labels. Outside the local volume, Gaia's absent young-layer points provide no disagreement test.

VERA's footprint is particularly sparse in the fourth Galactic longitude quadrant. We preserve that observed coverage rather than synthesizing the missing side. Its paper discusses source-structure variability and calibration systematics when comparing VLBI results. [VERA publication](https://arxiv.org/abs/2002.03089).

## Storage, acquisition and database

```bash
./.venv/bin/python -m pip install -r requirements-catalog.txt
./.venv/bin/python scripts/download_maser_tracers.py
```

The ordinary downloader performs no AI calls. It checks row completeness and independent source agreement before publishing, records URLs, retrieval timestamps, headers, byte lengths and SHA-256, reuses hash-verified immutable downloads, limits each response to **4 MiB** and the acquisition workspace to **32 MiB**, and uses bounded retries. Failed/error pages cannot satisfy the table checks. Original CDS/VizieR failed-response probes remain under `raw/probes/`; they are not catalogue data.

Data lives under `datasets/maser-tracers/`: `raw/`, `processed/v1/`, `verification/`, and `tracers.duckdb`. The database has one row per **publication + native row locator**, with a unique entry index and views of each complete native Parquet table. Rounded names are not forced to be unique physical identifiers. Neither the Gaia source database nor its identities are rewritten.

The newly attached **Samsung T5** is writable **exFAT**, with roughly **466 GiB free** at setup. A bounded write/read/fsync test passed. `storage.json` directs this downloader to `/Volumes/Samsung_T5/starmaps/download-cache/maser-tracers` while mounted. It retains small verified products internally; the viewer works without the disk attached. Explicit `--staging-dir` paths on an unmounted external volume fail before directory creation. Automatic staging falls back locally when the configured disk is absent.

Every download chunk checks **20 GiB working reserves on both participating volumes**, protecting the requested **10 GiB physical floor**. This task stages only about one MiB of scientific source files; it does not relocate existing Gaia data or change other downloaders' paths/budgets. The external staging folder is ready for subsequent bulk acquisitions, which require their own space accounting and verification. Current remains active and the default.

## Reproduce verification

```bash
PYTHONPATH=src:tests ./.venv/bin/python -m unittest \
  test_maser_tracers test_gaia_young test_gaia_young_layer -v
cargo test --locked -p starmaps-app --lib -- \
  --skip prepared_galaxies_are_not_stars_and_images_are_verified
cargo build --release --locked -p starmaps-app
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
  ./.venv/bin/python scripts/review_maser_tracers.py --capture
```

The [verification report](../datasets/maser-tracers/verification/verification.json) records native-table equality including types/units/nulls, exact publication membership, independent coordinates and uncertainty arithmetic, local comparison results, unchanged protected catalogue hashes and free space. Rust verifies publication hashes, units, row counts, unique identities, directions, inverse-parallax arithmetic and XYZ before loading; a bad publication fails closed. **26 Python tests and 48 Rust library tests passed**, with the unrelated image-inventory test excluded as shown above.

The capture pass compares exact Gaia IDs with/without each radio publication, verifies radio membership, checks projected diamond coordinates independently against Astropy and tests visible pixels in actual GPU screenshots. It also checks normal startup remains Current with the radio overlay disabled. Face-on/edge-on captures are under `verification/`. The Python tests include low-S/N/unbounded and missing distances, native completeness, source errors/truncation, reference preservation, corrupt-cache rejection, disk reserve and unmounted/oversized-download guards. The unrelated whole-extragalactic-image inventory test is excluded from this focused Rust run.
