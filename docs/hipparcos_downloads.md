# Full Hipparcos main-catalogue downloader

```bash
./.venv/bin/python scripts/download_catalog.py --catalog hipparcos
```

This downloads **all 118,218 records and all 78 native fields H0–H77** of `I/239/hip_main.dat` from the CDS/VizieR Harvard mirror, together with the original catalogue ReadMe. It creates a new candidate under `data/raw/candidates/hipparcos/`. It does not merge data, infer distances, change the app's input files, or activate a snapshot—even when verification passes.

“Full” means the complete **main catalogue**. Double/multiple and variability annex tables, notes files, epoch photometry, the Tycho catalogue and the 2007 new reduction are separate products. References/flags pointing to those products are retained, but their contents are not downloaded here. [Catalogue and file inventory](https://vizier.cfa.harvard.edu/ftp/cats/I/239/ReadMe).

## Commands

```bash
# Adjust bounded network settings.
./.venv/bin/python scripts/download_catalog.py --catalog hipparcos \
  --timeout 60 --retries 2

# Choose a different candidate parent directory.
./.venv/bin/python scripts/download_catalog.py --catalog hipparcos \
  --output-dir data/raw/candidates/hipparcos-review

# Verify/import a previously saved native main table without network access.
./.venv/bin/python scripts/download_catalog.py --catalog hipparcos \
  --input-file SNAPSHOT/hip_main.dat --readme SNAPSHOT/ReadMe
```

Replace `SNAPSHOT` with an existing snapshot directory. Offline import requires **both** original files; a CSV or VOTable subset is not a native main-table input. Every invocation creates a distinct snapshot; earlier candidates and supplied files are never overwritten. There is no mutable `latest` link or promotion flag. Running from elsewhere works with the launcher's absolute path; relative explicit arguments resolve from the caller's directory.

`--current-catalog` optionally selects the JSON whose before/after checksum is recorded; it is read only. `--reference` belongs to the BSC adapter and is rejected for Hipparcos. Omitting `--catalog` still uses BSC5P, preserving the existing CLI.

Exit 0 means the complete source and lossless typed conversion passed the implemented checks. Exit 1 means acquisition/parsing/verification/writing failed and no final candidate was published. Argument errors use exit 2. BSC retains its existing exit-2 meaning for a saved changed source requiring review.

## Preserved data and units

The original `hip_main.dat` bytes and complete `ReadMe` remain in every snapshot. The parser reads the ReadMe's byte ranges, formats, units and field labels rather than splitting on arbitrary whitespace. It requires the expected I/239 main-table identity and all H0–H77 declarations. Fields are native, not renamed to match the current merged JSON.

| Source fields | Unit / meaning |
| --- | --- |
| `HIP` and `HIP_repeat` | Integer H1 and H31 identifiers; the source labels H31 `---`, so only that unnamed column receives a descriptive name |
| `RAdeg`, `DEdeg` | Native ICRS degrees at epoch J1991.25, not positions propagated to J2000 |
| `Plx` and astrometric errors | Milliarcseconds; preserve missing, zero and negative measurements |
| `pmRA`, `pmDE` and their errors | mas/year; pmRA includes cos(declination) |
| `Vmag`, `Hpmag`, `BTmag`, `VTmag` | Distinct Johnson V, Hipparcos Hp and Tycho BT/VT measurements; all retain their magnitude units and source context |
| `rho`, `e_rho` | Arcseconds, not mas |
| `Period`, `F1` | Days and percent respectively |
| Uncertainty, component, combined-light and variability fields | All retained, including blanks as masks and original descriptions/declarations |

Astrometry and band conventions follow the catalogue definitions. A V magnitude is not substituted with Hp or VT, and the proper-motion convention is explicit. [Hipparcos field documentation](https://heasarc.gsfc.nasa.gov/W3Browse/catalog/hipparcos.html).

Typed columns use 64-bit integers/floats and masked strings. Each column records its original byte range, source format/unit/label, H-number and declaration. Table metadata records source checksums, release, URLs, epoch/frame, photometric bands, null policy and acquisition settings. Blank native fields become masked values; no row is discarded for missing astrometry, photometry, identifiers in optional catalogues or distance evidence. No reciprocal-parallax distance column is generated.

## Completeness and fidelity checks

- Exactly **118,218** rows, all tagged `H`, with unique positive integer H1 IDs.
- Exact membership in a pinned, independently requested **VizieR HIP-ID selection**, not a contiguous integer range. The original VOTable, query/provenance and canonical ID list are saved. Missing/unexpected IDs fail even if the row count is unchanged.
- H31 must equal H1 in every row. Each native record must have 450 bytes plus LF and the expected field separators; truncated, appended, non-ASCII and invalid numeric content fails.
- All 78 fields must retain their identities. Required units, finite unmasked numeric values, coordinate bounds and consistent RA/Dec missingness are checked. Missing coordinates and nonpositive parallaxes are counted, not removed.
- The compressed ECSV is read back and **every column** compared for values, masks, numeric/string type kind, units, description and metadata. Table metadata must match too.
- The current JSON checksum must remain unchanged during acquisition. The app launcher/runtime data path is never modified.

The membership reference is under `data/raw/fixtures/hipparcos/` and accompanied by its original source response. Its ascending newline-delimited HIP ID list has SHA-256 `28fe5260c7ccdfba96d1167aca50be76e617dfc8d6d6ba4f198a70c6c6cf2793`. The pipeline pins this fingerprint, rather than silently accepting a modified local ID list. The comparison is independent of parsing the native file, but both products represent the same original catalogue; it is not an independent astronomical survey.

Completeness against that selection and conversion fidelity do not establish distance reliability, resolve component photometry, classify every entry, or approve switching the renderer. The bright-set investigation remains separate.

## Snapshot contents

| File | Purpose |
| --- | --- |
| `hip_main.dat` | Verbatim complete native source |
| `ReadMe` | Original file inventory, byte-by-byte schemas, units and explanatory notes |
| `catalog.ecsv.gz` | Typed, masked, unit-bearing source table and provenance |
| `hip_ids.txt.gz` | Pinned canonical full HIP identity set |
| `membership.vot.gz` | Original identifier-selection VOTable, losslessly compressed |
| `membership.source.json` | Selection URL/parameters, retrieval time and reference checksums |
| `verification.json` | Completeness, missing values, parallax counts, round-trip results and unchanged-runtime checksum |
| `manifest.json` | Release/citation, acquisition URLs/headers/times, source units/frame/bands, software/pipeline versions and file checksums/sizes |

Read a candidate using existing project dependencies:

```python
from astropy.table import Table
import astropy.units as u

stars = Table.read("SNAPSHOT/catalog.ecsv.gz", format="ascii.ecsv")
print(stars["Plx"].unit)                 # mas
print(stars["Plx"].quantity.to(u.arcsec)) # explicit conversion, masks retained
print(stars.meta["coordinates"])
```

## Streaming, retry and publication behavior

The main table is approximately 53 MB of native text. HTTP reads are bounded to 1 MiB chunks and streamed to disk; no unlimited network response or giant list of row strings is retained. The parser preallocates typed arrays and fills them record by record. ECSV writing/readback still needs working memory for the complete table; this is not yet a streaming million-row normalizer.

Limits are 64 MiB for native data and 256 KiB for ReadMe, separate from the smaller BSC transport limit. Requests have a configurable 0–120 second timeout (strictly positive), zero to five retries, bounded backoff and an explicit identity content encoding. Partial HTTP responses, length mismatches, oversized responses and HTTPS downgrades are rejected. Only transient transport failures and selected HTTP statuses are retried. Raw entity hashes, response headers, final URLs and attempt counts are recorded.

Retries restart the failed **file** from byte zero. Persistent checkpoints and byte-range resume are not implemented for this adapter; the source is small enough for a bounded full-file retry. Offline import avoids repeat network requests when original files already exist. Acquisition uses a staging directory and publishes by directory rename only after all checks pass. Normal exceptions clean up staged outputs; a hard process kill may leave a hidden `.staging-*` directory, which is not a published snapshot.

## Verified live acquisition

The 23 December 2026 [candidate manifest](../data/raw/candidates/hipparcos/20261223T084001548402Z-58ceabb104d6-8d534a21/manifest.json) and [verification report](../data/raw/candidates/hipparcos/20261223T084001548402Z-58ceabb104d6-8d534a21/verification.json) record a successful complete acquisition:

- 118,218 unique HIP IDs, all 78 fields, no missing/unexpected IDs and a successful full ECSV round trip with actual gzip encoding checked.
- 117,955 records with precise catalogue directions; 263 with missing astrometry retained.
- 4,245 nonpositive parallaxes and 263 masked parallaxes retained. Positive parallax alone is not a distance-quality criterion.
- Native source: 53,316,318 bytes, SHA-256 `58ceabb104d647160d9437ce6e513a02a036bb4ad9f8879a5a22fd52943616e0`.
- Active runtime JSON unchanged: SHA-256 `424bdc9a15e285b4370b68e146f6dcdd076e68d90866a1e94b774a5aaa5e72d8` before and after.

The app remains on its current merged catalogue and pinned BSC reference. New source data is not automatically a reviewed replacement display policy.

## Offline tests

```bash
PYTHONPATH=src ./.venv/bin/python -m unittest discover -s tests -p test_hipparcos_download.py -v
PYTHONPATH=src SDL_VIDEODRIVER=dummy ./.venv/bin/python -m unittest discover -s tests -v
```

Tests use five original native records with source provenance plus the complete pinned ID list/VOTable. A full-size synthetic table tests all 118,218 identities, numbering gaps and same-count substitution errors; it is not scientific validation of synthetic measurements. Publication tests use an explicitly mocked five-row completeness policy solely for temporary output mechanics. The real CLI always requires the complete pinned main-catalogue membership. No test contacts catalogue services.
