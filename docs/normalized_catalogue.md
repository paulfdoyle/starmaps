# Normalized catalogue v1 and first Rust importer

This page describes v1 for the verified **Hipparcos ESA 1997 main table**. The independent [Gaia v2 adapter and streamed Rust importer](gaia_normalization.md) are also implemented and verified. Python produces immutable measurement tables; Rust validates and imports those tables into a separate Arrow cache. Both outputs are candidates. The current Pygame launcher, merged JSON and pinned BSC source remain active and unchanged.

The [machine-readable schema](../schemas/normalized-catalog-v1.json) describes the format and the first adapter. The Rust importer retains this Hipparcos v1 adapter and also supports the separately versioned Gaia v2 adapter. The [catalogue collection](gaia_normalization.md#select-and-compare-catalogue-versions) selects them independently; later adapters follow the [catalogue queue](catalog_queue.md). This is an importer and geometry foundation, not a Rust renderer or a completed migration of the legacy JSON.

## Run

Catalogue processing has one optional Python dependency; the existing app does not import it:

```bash
./.venv/bin/python -m pip install -r requirements-catalog.txt

./.venv/bin/python scripts/normalize_catalog.py \
  --snapshot data/raw/candidates/hipparcos/20261223T084001548402Z-58ceabb104d6-8d534a21
```

The command prints the newly created normalized directory under `data/processed/candidates/hipparcos-normalized/`. Use that directory for `NORMALIZED` below. `NEW_IMPORT` must be a new output directory and `NEW_REPORT.json` a new report file; these are placeholders, not predefined paths.

```bash
cargo run --locked -p starmaps-catalog -- import \
  --input NORMALIZED --output NEW_IMPORT

./.venv/bin/python scripts/verify_rust_import.py \
  --normalized NORMALIZED --imported NEW_IMPORT --output NEW_REPORT.json
```

Run Cargo from the repository root, or supply its absolute workspace `--manifest-path`. The Python launchers resolve project paths independently of working directory. Release builds can use `cargo run --release --locked ...`; no speedup is claimed from the debug verification run. Cargo.lock pins the tested Rust dependencies; `requirements-catalog.txt` pins PyArrow 27.0.0. Existing application requirements and startup remain separate.

Normalization and import return nonzero on failure. They publish by a directory rename after verification, preserve earlier candidates, and expose no activation flag. Existing Rust output directories and Python verification files are rejected. The normalizer always creates a unique output child. Interrupted ordinary failures clean staged directories; a hard process kill can leave an unpublished hidden staging directory.

## Measurement tables

Each Parquet file has version/table metadata. Fields carry explicit units; `1` denotes an identifier/code/dimensionless quantity. Nulls remain Arrow nulls, never zero or fake distances. Floating measurements use float64. Source numeric IDs use uint64 and also have an exact decimal string representation; alias values are strings, preserving their catalogue-specific syntax and IDs above 2^53.

| Table | Contents and identity |
| --- | --- |
| `sources.parquet` | One row per source record, with catalogue, release, original table, exact source ID and source key |
| `identifiers.parquet` | Source-keyed HIP/HD/BD/CoD/CPD aliases, retaining missing aliases as absent associations |
| `astrometry.parquet` | One row per source: native RA/Dec, parallax, proper motions and errors, with explicit units and reference epoch |
| `photometry.parquet` | Four band rows per source: Johnson V, Hipparcos Hp, Tycho BT and VT, including null measurements; magnitude/error, statistic, original field, source code and component/system scope |
| `distances.parquet` | One explicit processing disposition per source, with nullable estimate/error and reason; policy recorded in metadata |
| `source_measurements.parquet` | Source key plus **all 78 native fields**, original names, null masks, units, H-number/byte declarations, descriptions and full source/acquisition metadata |

A source key such as `hipparcos/1997/HIP/9487` identifies a catalogue record, not a proven single physical star. No crossmatch, catalogue concatenation, binary deblending or deduplication is performed. Native HIP IDs are not filtered using the legacy JSON's synthetic-marker rules.

All six tables have checked foreign keys. Sources, astrometry, distances and native measurements have exactly one row per source; source/band pairs are unique and complete. Optional measurements never remove a source. The raw measurement table makes every mapping auditable while keeping unrelated fields out of the importer's geometry path.

The dataset also preserves `source_manifest.json` and the original source ReadMe, plus checksums tying it to the downloaded snapshot. Its manifest records each Parquet file's rows, size and checksum, the normalizer version/checksum, membership fingerprint and policies. Every table is read back and compared for exact values, nulls, types and metadata before publication. Source photometry, scope flags and normalized astrometric fields are checked against the native measurements.

## Epoch, photometry and distance choices

**Directions remain ICRS at J1991.25 TT.** No proper-motion propagation, precession or conversion to the current app's Galactic coordinates occurs. Precise RA/Dec are nullable; approximate native sexagesimal fields remain in the native measurement table but are not silently substituted. Astrometric reference epoch is not a photometric observation date; individual photometric epochs are not supplied by this main-table mapping and remain unspecified.

V, Hp, BT and VT stay distinct bands. The main-table V value is labelled `catalogue_value`, Hp `median`, and BT/VT `mean`. Missing V uncertainty stays null. Blank scope flags mean `unspecified`, not an assertion that the source is single. `*` means combined, a letter identifies a measured component, and `-` retains uncorrected multiple-system scope where the relevant native band flag uses it. No combined flux is split or counted twice. The detailed original flags and descriptions remain available for scientific review.

Distance policy **`inverse_parallax_snr10_v1`** accepts only finite positive parallax and positive uncertainty with parallax/error ≥10. The estimate is `1000 / parallax_mas` pc, and its first-order uncertainty is `1000 * error_mas / parallax_mas²` pc. Other rows receive null estimates and reasons: missing parallax, nonpositive parallax, missing/invalid error, or low signal-to-noise. All original measurements remain intact.

This is a deliberately explicit **processing policy**, not a posterior distance estimate or proof of good astrometry. It applies no zero-point correction, prior, extinction correction or binary-quality screening. The acceptance counts should not be read as astronomical completeness. A later policy can provide a new version while retaining the measurements and current candidate. Apparent V and an accepted distance produce a provisional absolute V using the distance modulus; its component/system scope remains the original scope.

## Rust workspace

`crates/starmaps-core` contains file-format-independent calculations for ICRS unit directions, screened inverse parallax and the distance modulus. `crates/starmaps-catalog` reads Parquet in 8,192-row batches, validates the measurement graph and builds a typed `stars.arrow` IPC file. It has no graphics, Python or network dependency at runtime.

The importer checks manifest versions, complete Hipparcos membership, paths, file sizes/checksums, required units, coordinate validity, exact numeric IDs, native repeated IDs, cross-table relationships, band identity/statistics, scope flags and native measurement consistency. It **independently recomputes distance decisions and estimates** rather than trusting supplied derived values. Unsupported formats, missing rows/bands, orphan/duplicate associations, changed native values and inconsistent distance estimates fail without publishing a cache.

The cache retains every source record, including those without usable coordinates. Unit directions are nullable; physical XYZ are nullable and calculated only when direction and accepted distance exist. The cache's frame/epoch and distance policy are explicit. `sky_eligible` means direction plus V photometry; it does not apply the naked-eye cutoff. `external_eligible` additionally requires an accepted distance. Neither flag is a complete rendering/display policy.

The importer scans input in batches but currently keeps source/relationship maps and the final output arrays in memory. It is suitable for this first 118k tier; it is **not a constant-memory million/billion-record streaming engine**. Partitioned joins, cache eviction and spatial indices remain later work. No GPU or end-to-end rendering performance result is implied.

## Verified full-data run

- [Normalized manifest](../data/processed/candidates/hipparcos-normalized/hipparcos-v1-d3aab4e76e6c/manifest.json) and [normalization checks](../data/processed/candidates/hipparcos-normalized/hipparcos-v1-d3aab4e76e6c/verification.json).
- [Rust importer report](../data/processed/candidates/rust-import/hipparcos-v1-d3aab4e76e6c/verification.json).
- [Independent Python/Astropy comparison](../data/processed/candidates/rust-import/hipparcos-v1-d3aab4e76e6c-python-verification.json).

The run retained **118,218 source records, 472,872 band measurements and every native field**. It has **117,955 records with precise directions and V**, including 8,870 at the source's V ≤6.5 cutoff, and **20,870 accepted screened distance estimates**. The 263 records lacking precise astrometry, 4,245 nonpositive parallaxes and low-signal-to-noise measurements remain present. These are properties of the new Hipparcos candidate, not replacements for the current app's counts or policies.

All 118,218 cache rows were compared by exact source ID. Source V values, masks, scope and eligibility agreed. Rust direction components differed from Astropy by at most **1.11×10⁻¹⁶**; physical position components differed by at most **1.43×10⁻¹⁴ pc**. Absolute V values agreed with Astropy's distance modulus within the stated numerical tolerance. This verifies implemented transformations and interoperability, not the underlying stellar measurements.

The current app JSON remains SHA-256 `424bdc9a15e285b4370b68e146f6dcdd076e68d90866a1e94b774a5aaa5e72d8`. The existing app/renderer regression tests remain part of the validation. Its launcher has not been redirected to these files.

## Tests and checks

```bash
cargo test --workspace --locked
cargo fmt --all -- --check
cargo clippy --workspace --all-targets --locked -- -D warnings

PYTHONPATH=src SDL_VIDEODRIVER=dummy ./.venv/bin/python -m unittest discover -s tests -v
```

Additional full-data rejection tests are opt-in. After building the binary and creating a normalized candidate, set `STARMAPS_NORMALIZED_FIXTURE` to that candidate directory when running the Python suite. `STARMAPS_RUST_BINARY` can select another built binary; the default is `target/debug/starmaps-catalog`. Tests copy the input before deliberately damaging checksums, units, band coverage and distances, then require a nonzero exit and no published cache. Original source/candidate/app files are not changed. Without the optional dependency or fixture, the relevant tests are explicitly skipped.

The independent comparison script uses Astropy's coordinate and distance implementations over the full candidate. Re-run it for a new cache before reviewing any future activation. The [bounded Gaia downloader](gaia_downloads.md) has verified both complete requested selections. The [Gaia quality review](gaia_quality_review.md) and [versioned quality contract](../schemas/gaia-3d-quality-v1.json) now select 190,782 conservative nearby static 3D candidates. Bind their original and diagnostic manifests as implemented by the verified [Gaia v2 normalizer and Rust importer](gaia_normalization.md); held rows, epochs, native/corrected parallaxes and review reasons remain preserved. Do not copy the Hipparcos SNR-only policy to Gaia. A Rust viewer is still a separate implementation task.
