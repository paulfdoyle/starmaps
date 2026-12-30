# Gaia very-bright stars in the Rust Sun sky

The Rust viewer now supplements its Gaia main-source sky with the complete acquired `gaiadr4.bright_source_astrometry` product. Current remains the startup catalogue. The Python viewer and existing normalized/imported catalogues keep their original selections.

```bash
cargo run --release --locked -p starmaps-app -- --catalogue gaia-dr4 --view sky
# Original main-source selection for comparison:
cargo run --release --locked -p starmaps-app -- --catalogue gaia-dr4 --view sky --no-vbs
```

The **VBS + Hipparcos V fallback (sky only)** checkbox switches the supplement without moving the observer or camera. Click an added star to see its exact Gaia ID, astrometry source, Hipparcos photometry fallback, measurement scope, colour provenance and unavailable approved distance. Drag to turn, use the wheel to zoom, and press H to return to Orion.

## Completeness and duplicate handling

The full product has **49 rows, 62 native fields and 48 distinct targets**. [ESA's product description](https://gea.esac.esa.int/archive/documentation/GDR4/Gaia_archive/chap_datamodel/sec_dm_bright_stars/ssec_dm_bright_source_astrometry.html) explains its limited coverage and precision. Alpha Centauri A/B have no solutions in this product; this feature does not manufacture their astrometry or claim a complete naked-eye sky.

| Disposition | Rows | Behaviour |
| --- | ---: | --- |
| Explicit matches already in the bright main sample | 10 | Keep main-source astrometry, G and any approved 3D position |
| New sky-only targets | 38 | Add VBS sky positions and labelled Hipparcos V fallback |
| Documented Acrux alias | 1 | Preserve native row; suppress duplicate rendering |
| Total native rows retained | 49 | No source rows discarded from the snapshot |

The extra ID `6053808308391810048`, labelled Acrux B, observed Acrux A (`6053808308391809920`); the retained [ESA documentation](https://gea.esac.esa.int/archive/documentation/GDR4/Data_processing/chap_vbs/sec_vbs_stars/) links the explanation. The literal HIP alias `60718b` is preserved, rather than inventing a numeric Hipparcos component identity.

Duplicate matching uses exact IDs or the product's explicit `matched_source_id`, with a two-arcsecond positional guard. An unlinked bright main neighbour within one arcsecond stops loading for review. It does not silently merge nearest neighbours. The original source tables remain separate and available for catalogue-evolution comparisons.

Sun sky therefore contains **11,886 records**, versus **11,848** with the supplement disabled. Betelgeuse, Rigel, Bellatrix, Alnilam and Alnitak are restored; Mintaka and Saiph retain their existing main-source entries. [Native screenshot](../assets/images/generated/gaia-vbs/gaia-vbs-sky.png) · [Main-only screenshot](../assets/images/generated/gaia-vbs/main-only-sky.png).

## Units, provenance and photometry

VBS astrometry stays in ICRS at **J2017.5 TCB**: RA/Dec in degrees, parallax/errors in mas, proper motions in mas/year. All 62 native fields, integer IDs, masks, correlations, diagnostics, descriptions, units and original field/table metadata are retained. The app does not propagate positions to a new epoch.

This astrometric product supplies no measured Gaia G photometry. ESA's lookup contains **estimated G derived from Hipparcos**; those estimates are retained with that label and are not used for display brightness. Added stars instead use the unchanged native Hipparcos `Vmag` value, in **Johnson V magnitudes**, joined through ESA's exact HIP identification. The runtime record identifies the catalogue, HIP, native field, unit, band, fallback role, combined/component scope, variability flag and unavailable photometric observation epoch. Hipparcos V is a supplied catalogue estimate, distinct from Hipparcos Hp. V and Gaia G are different passbands; mixing them is explicitly labelled in the panel and per-star card.

Added-star colours use native Hipparcos `SpType`, with B−V fallback; both are labelled as Hipparcos colour fallbacks. Main-source colours continue to use Gaia BP−RP. These are illustrative chart colours and glow sizes, rather than calibrated eye response or instantaneous brightness.

Every added star has `approved_distance_pc: null` and no Cartesian position. Native parallaxes, including positive values from six-parameter solutions, remain preserved measurements and do not automatically qualify for the reviewed 3D policy. **All 38 additions are excluded from External even at infinite radius.** The 190,782-source approved Gaia core remains unchanged.

## Acquisition and stored evidence

```bash
# Download/verify an immutable candidate; no registration:
./.venv/bin/python scripts/download_gaia_vbs.py
# Explicitly register that verified supplement for Rust Sun sky:
./.venv/bin/python scripts/download_gaia_vbs.py --register
```

The currently registered snapshot is [`gaia-dr4-vbs-v2-10e30e1e12bedc12`](../data/raw/candidates/gaia-dr4-vbs/gaia-dr4-vbs-v2-10e30e1e12bedc12/manifest.json), approximately 588 KiB on disk. It contains original VOTables, count-before/count-after queries, the zero-row native schema, query/HTTP timestamps and checksums, source documentation and identity lookup HTML, plus:

- `native.ecsv.gz` and `native.arrow`: all 49 rows / 62 native fields, preserving masks and metadata.
- `hipparcos-native.parquet`: all native normalized fields for the 48 exact fallback HIP records, with source-manifest and full-table checksums in the manifest.
- `lookup.json`: source identities and explicitly estimated G values.
- `sky-records.json`: 49 exact-ID adapter records, the preserved alias, band/provenance fields and null approved distances.
- `manifest.json`: snapshot version 2, sizes, hashes, units/source metadata, counts and policy.

Downloads are bounded to 101 rows and 4 MiB per TAP response. Publication requires matching independent documented IDs, both full-table counts of 49, all 62 fields, native unit scales and successful round trips. Checkpoints are reused only when queries, URLs and checksums match. A changed product requires a new work directory/version and review; existing published snapshots are never overwritten. Registration atomically adds `sky_supplements.gaia-dr4` to the collection, preserving its source descriptors and Current default. Re-registering the identical supplement is safe; replacement with a different snapshot is rejected in that collection.

The Rust loader verifies registered manifest and file checksums, then independently binds adapter coordinates/IDs to native Arrow and fallback values to native Hipparcos Parquet. JSON parsing preserves original f64 coordinate bits. A bad supplement causes source loading to fail while the prior scene remains available.

The [format contract](../schemas/gaia-vbs-supplement-v1.json) documents runtime version 1 and snapshot version 2. `--collection PATH` selects a separate collection for acquisition/registration or viewer comparison.

## Verification

```bash
cargo test --locked --workspace
PYTHONPATH=src SDL_VIDEODRIVER=dummy ./.venv/bin/python -m unittest discover -s tests -q
cargo build --release --locked -p starmaps-app
./.venv/bin/python scripts/verify_gaia_vbs.py
./.venv/bin/python scripts/verify_rust_viewer.py
./.venv/bin/python scripts/capture_gaia_vbs.py
```

Completeness tests reject truncated membership, duplicate IDs, wrong before/after counts, missing native fields, unit-scale changes, incorrect epochs, false fallback bands and unapproved distances. Other tests preserve masks/metadata, exact large IDs, native coordinate bits, alias handling and main-source precedence. The Rust exclusion test also injects a positive distance into a supplement and confirms External still rejects it.

The independent Python/Astropy audit checks all 38 additions against original Gaia astrometry and native Hipparcos V/colours, verifies the 49/48/1/10/38 accounting, all five restored Orion stars and unchanged main-source and External membership. Maximum projection difference is **7.5×10⁻¹² pixel**. Native Metal captures compare both sky selections at the same camera and render all 190,782 approved external records at 100 pc. Their counts measure submitted records, not individually distinguishable overlapping glyphs.

[Data/integration report](../data/processed/gaia_vbs_verification/report.json) · [GPU capture report](../assets/images/generated/gaia-vbs/report.json) · [Pure-catalogue regression report](../data/processed/rust_viewer_verification/report.json).
