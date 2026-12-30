# Bright Star Catalogue candidate downloader

Run the new acquisition command from the repository root:

```bash
./.venv/bin/python scripts/download_catalog.py --catalog bsc5
```

It fetches the complete [HEASARC BSC5P export](https://heasarc.gsfc.nasa.gov/W3Browse/star-catalog/bsc5p.html), saves a separate candidate snapshot, and compares it with the pinned reference and current merged catalog. It uses the project's existing dependencies and Python's standard HTTP client; Astroquery is not required.

The same launcher supports the **complete Hipparcos main catalogue** with `--catalog hipparcos` and **bounded Gaia DR4 selections** with `--catalog gaia-dr4`. See [Hipparcos commands and exact membership checks](hipparcos_downloads.md), [Gaia estimates, selections and checkpoint/completeness behavior](gaia_downloads.md). BSC5P remains the default; the sections below describe its adapter. Tycho remains planned in the [acquisition plan](catalog_acquisition_plan.md).

**This command never activates a candidate or overwrites the active catalog, including when verification passes.** The app continues reading `data/processed/updated_merged_star_exo_data.json` and its existing pinned photometry reference. Acquisition and runtime promotion are separate operations.

## Commands

Normal acquisition creates a uniquely named child directory under `data/raw/candidates/bsc5/` and prints its path. Every invocation creates a new snapshot; there is no overwrite flag or mutable `latest` link.

```bash
# Adjust bounded HTTP settings if necessary.
./.venv/bin/python scripts/download_catalog.py --timeout 30 --retries 2

# Import and verify an existing source export without network access.
./.venv/bin/python scripts/download_catalog.py \
  --input-file data/raw/heasarc_bsc5p.tdat.gz

# Choose a different candidate parent directory.
./.venv/bin/python scripts/download_catalog.py \
  --output-dir data/raw/candidates/bsc5-review
```

`--reference` selects the pinned raw comparison file. `--current-catalog` selects an existing merged JSON for read-only comparison. Defaults point to the app's current inputs. Script/default data paths resolve from the repository; the launcher works from another working directory when given its absolute path. Relative command-line paths resolve from the caller's working directory.

Exit statuses:

| Code | Meaning |
| --- | --- |
| 0 | A structurally complete candidate matches the pinned raw source and core values; ECSV round trip passed |
| 1 | Acquisition, parsing, completeness, comparison or output writing failed; no final snapshot published |
| 2 | A complete candidate was saved, but its source differs from the pinned reference and requires review; argparse also uses 2 for invalid command-line arguments |

A changed source is not automatically considered wrong. This first version conservatively requires byte identity with the pinned export for the `verified_against_pinned_reference` status. Even a gzip-header-only change therefore requires review. Comparison differences are recorded to help distinguish source changes from parser or scientific discrepancies.

## Snapshot contents

| File | Contents |
| --- | --- |
| `source.tdat.gz` | Original downloaded bytes, including the complete embedded source header and records |
| `source-header.txt` | Extracted TDAT metadata, field declarations, units, descriptions, UCDs and source dates |
| `catalog.ecsv` | All 53 source columns with units, null masks, typed identifiers, descriptions, field metadata and acquisition provenance |
| `manifest.json` | Source/table/citation, acquisition time, URL and response headers, software versions, pipeline checksum, file sizes and SHA-256 checksums |
| `verification.json` | HR completeness, stellar/non-stellar counts, missing-value counts, reference comparison, ECSV round trip and current-catalog differences |

The ECSV representation preserves units and table metadata using [Astropy's documented ECSV format](https://docs.astropy.org/en/stable/io/ascii/ecsv.html). Integer fields remain integer-valued with masks for missing IDs; numeric fields use 64-bit storage. Original TDAT type/format declarations remain in column metadata. The verbatim source is retained alongside the typed representation.

Examples of retained units:

| Field | Unit / interpretation |
| --- | --- |
| `ra`, `dec` | Degrees, native equatorial J2000 values as supplied |
| `parallax` | Arcseconds, **not milliarcseconds** |
| `pmra`, `pmdec` | Arcseconds/year, with the source's FK5 J2000 description |
| `vmag` and color indices | Magnitudes; photometric-band UCDs, codes and uncertainty flags remain available |
| `radvel`, `rotvel` | Kilometers/second |
| `m_sep` | Arcseconds, from the BSC `Sep` field definition; the TDAT header omits this unit |
| `cra`, `cdec` and older-epoch strings | Native sexagesimal strings, with descriptions/UCDs retained |

Units explicitly written in the TDAT declaration are preserved. Magnitude/color units are supplied from numeric photometric UCDs; the `m_sep` unit comes from the [BSC field documentation](https://vizier.cds.unistra.fr/viz-bin/VizieR-3?-source=V/50/catalog). Each column records `unit_origin` so these assignments can be distinguished from explicit source units. No ICRS coordinate conversion, epoch propagation, distance inference, crossmatch or photometric recalibration is performed.

Read a candidate with Astropy:

```python
from astropy.table import Table
import astropy.units as u

candidate = Table.read("SNAPSHOT/catalog.ecsv", format="ascii.ecsv")
print(candidate.meta["source_metadata"])
print(candidate["parallax"].unit)                 # arcsec
print(candidate["parallax"].quantity.to(u.mas))   # explicit conversion, if needed
```

Replace `SNAPSHOT` with the printed snapshot directory.

## Completeness and verification

Checks enforce the expected BSC5P table identity and declared row count, all **9,110 unique integer HR IDs from 1 through 9,110**, and no missing or unexpected HR IDs. This is stronger than accepting the total row count alone. Native coordinate, parallax, proper-motion and magnitude units are checked, and every stellar entry must have valid RA/Dec and finite V magnitude.

The full source contains **9,096 stellar records** and **14 historical non-stellar HR entries** documented by HEASARC. All 14 remain in the candidate with their source values and masks; they do not count as stars eligible for the bright-sky selection. The pinned source has **8,404 stellar records at V ≤ 6.5**. Known-star tests include Sirius's 0.375 arcsecond parallax converting to 375 mas, catching the old factor-of-1,000 error.

Every ECSV column is read back and checked against the parsed source for values, masks, numeric/string kind, units, description and metadata. The raw source is compared with the pinned file by checksum; HR-keyed RA/Dec, magnitude and parallax differences are also reported.

The current-catalog comparison reports HR membership, changed magnitudes, maximum positional separation and changes to actual Sun-sky membership under the existing 6.5 magnitude policy. With the current inputs, it finds:

- 97 reference-bright HR entries outside current Sun-sky membership, including missing local HR 596 and 96 existing local magnitudes above the cutoff.
- 83 currently included stars outside the candidate's bright set because the sources disagree around the magnitude cutoff.
- All 51 previously recovered bright stars present in the complete candidate source.

These are scientific review items. Completeness against a declared catalog does not establish that it perfectly reproduces every naked-eye star under all observing conditions. Verification against the pinned source confirms reproducible acquisition and conversion; it is not a new independent measurement of stellar properties.

The [detailed bright-set comparison](bright_catalog_comparison.md) now reviews all 97 additions and 83 exclusions against saved Hipparcos photometry. It includes a complete entry table, source provenance, magnitude differences, multiple-star and variability evidence, and unresolved cases. Reproduce it with `scripts/review_bright_catalog.py`; the app remains on its current inputs.

## Failure handling

HTTP requests have explicit timeouts, an 8 MiB compressed-size limit and a 32 MiB decompression limit. Transient errors, truncated HTTP responses and selected server errors receive bounded retries; permanent errors fail immediately. Gzip integrity, data terminators, column definitions and record widths are checked before accepting a table.

Files are written in a temporary staging directory and published by a directory rename only after completeness checks and ECSV round-trip verification succeed. A failed parse or write does not leave a final partial snapshot. Original source inputs and previous snapshots are never overwritten.

## Tests

```bash
# Downloader-specific offline tests.
PYTHONPATH=src ./.venv/bin/python -m unittest discover -s tests -p test_catalog_download.py -v

# Full regression suite, including the existing catalog and renderer.
PYTHONPATH=src SDL_VIDEODRIVER=dummy ./.venv/bin/python -m unittest discover -s tests -v
```

Tests cover source completeness, preservation of all fields/masks/units, invalid and duplicate IDs, missing stellar photometry, truncated data, source changes requiring review, retries, timeouts, atomic failure, immutable snapshots, nonzero CLI failures, and unchanged active inputs. Tests use the pinned local source and mocked HTTP; normal test runs do not contact catalog services.

The first live candidate was generated successfully by `scripts/download_catalog.py`. Its source matched the pinned export exactly. Inspect the snapshot's manifest and verification report before designing a separately reviewed merge or promotion step.
