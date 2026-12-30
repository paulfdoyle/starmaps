# Catalog download and enrichment review

The legacy acquisition code is under `archive/python_scripts/`. This review inspects it without running its top-level downloads or rewriting source catalogs. The active renderer reads prepared local data; these archived scripts are not invoked by `scripts/run_bco1.py`.

The first replacement is now implemented in `scripts/download_catalog.py` for BSC5P. See [candidate acquisition, verification and preservation of runtime inputs](catalog_downloads.md). The findings below describe the archived scripts and remain relevant before reusing their enrichment logic.

## Inventory

| File in `archive/python_scripts/` | Intended purpose |
| --- | --- |
| `DB-download-hippacarus.py` | Interactive VizieR downloader for Hipparcos, Hipparcos-2, Tycho, Tycho-2, BSC, HD and APASS |
| `gaia-retieve1.py` | Query Gaia DR3 for a nominal 100-light-year sample and derive absolute G magnitude |
| `gaia-retieve2.py` | Similar Gaia query, adding temperature, luminosity and radius |
| `gaia-BSCmatch.py` | Find Gaia candidates around BSC positions |
| `queryDistance.py` | Attempt to resolve an HR/HD identifier to Gaia data |
| `updateDistfromSimbad.py` | Enrich merged records with distances |
| `updateABSMAGfromSimbad.py` | Enrich distances and derive absolute magnitudes from SIMBAD V photometry |
| `fixnames.py`, `star_details.py`, `ExoplanetInfor.py` | Additional per-object SIMBAD lookups |
| `checkfields.py` | Inspect VizieR column metadata |
| `TemplateGenerator-CSV-Files.py` | Summarize downloaded CSV schemas |

## Findings, in priority order

### P1 — Gaia's nominal 100-light-year query selects the wrong volume

`gaia-retieve1.py:20` and `gaia-retieve2.py:25` use `1 / distance_parsecs` as the parallax threshold against Gaia's milliarcsecond column. A 100-light-year radius is about 30.66 pc and requires **32.6156 mas**, whereas these scripts use **0.0326156 mas**. Their effective reciprocal-parallax distance limit is 1,000 times too large. Gaia's parallax units are specified in the [ESA DR3 data model](https://gea.esac.esa.int/archive/documentation/GDR3/Gaia_archive/chap_datamodel/sec_dm_main_source_catalogue/ssec_dm_gaia_source.html).

The saved `archive/python_scripts/gaia_100ly_stars.csv` provides direct evidence: it has 2,000 rows, zero within the claimed 100-light-year radius by the scripts' reciprocal-parallax method, and distances from approximately 102 to 30,649 pc. This does not independently validate those inferred distances; it demonstrates that the saved output fails its own selection criterion.

Correct the unit conversion and validate the output selection. Keep the query, units, uncertainty/quality policy and selection bounds in the manifest.

### P1 — Gaia absolute magnitudes have the distance-modulus sign reversed

`gaia-retieve1.py:31` and `gaia-retieve2.py:36` add the distance modulus. Ignoring extinction, the correct relation is `M_G = m_G - 5 log10(d_pc) + 5`. For the first saved CSV record, the stored value is **28.1887**, while the correct calculation from the same magnitude and parallax gives **9.1704**.

Fix the sign, retain the photometric band explicitly, and test that at 10 pc absolute and apparent magnitude agree. Include an example away from 10 pc, since that identity alone cannot detect this sign error. Gaia G and Johnson V magnitudes should not be silently treated as interchangeable.

### P1 — SIMBAD enrichers skip the records that most need enrichment

`updateDistfromSimbad.py:40` and `updateABSMAGfromSimbad.py:50` attempt to parse the existing distance. A blank string causes `continue` before any lookup. All **67** blank-distance records with HD IDs in the current original JSON follow this path, including the **51** bright stars recently restored to the Sun-sky view.

An offline execution of the updater function definitions against temporary copies confirmed **zero lookup calls** and unchanged records for all 67 cases. Missing old values should disable comparison with an old measurement, not prevent acquiring a new one. Preserve unknown distance when the lookup fails or its quality is insufficient.

### P1 — Parallax equality is not a star identifier

`queryDistance.py:27` searches `gaiadr2.gaia_source` using only `WHERE parallax = ...`. That can return an unrelated source with a similar measurement, or no source because measurements differ. A single shared scalar does not establish object identity.

Use a release-specific source identifier or a validated crossmatch. If position matching is necessary, propagate coordinates to a common epoch, retain candidate separations and component IDs, and preserve ambiguous/unmatched cases explicitly. Gaia source IDs must also retain their release identity; see the [ESA source-ID documentation](https://gea.esac.esa.int/archive/documentation/GDR3/Gaia_archive/chap_datamodel/sec_dm_main_source_catalogue/ssec_dm_gaia_source.html).

### P1 — The BSC-to-Gaia coordinate conversion can remove the entire input

`gaia-BSCmatch.py:20` converts BSC `RAJ2000` / `DEJ2000` directly with `pd.to_numeric(..., errors='coerce')`, then drops failures. These BSC columns are sexagesimal hours/minutes/seconds and signed degrees/minutes/seconds, rather than decimal degrees, as specified by [VizieR's BSC table](https://vizier.cds.unistra.fr/viz-bin/VizieR-3?-source=V/50/catalog). A representative two-row sexagesimal fixture becomes zero rows after this conversion.

Parse the declared coordinate units, or request the computed decimal `_RAJ2000` / `_DEJ2000` fields. The subsequent fixed 5-arcsecond search also lacks epoch propagation. For example, the current catalog's proper motion for 61 Cyg A predicts about **84.5 arcseconds** over 16 years, much larger than that radius. A cone-search candidate table is not yet a resolved crossmatch: retain the input association, separations, candidate multiplicity and selection rationale. VizieR documents its input-row association field in the [table-query examples](https://docs.astropy.org/projects/astroquery/en/latest/vizier/vizier.html#query-with-table).

### P1 — The second Gaia query requests columns absent from the DR3 table

`gaia-retieve2.py:18` requests `ap.teff_val`, `ap.lum_val`, and `ap.radius_val` from `gaiadr3.astrophysical_parameters`. Relevant DR3 fields include `teff_gspphot`, `lum_flame`, and `radius_flame`, with method-specific interpretations and uncertainties; see the [ESA table schema](https://gea.esac.esa.int/archive/documentation/GDR3/Gaia_archive/chap_datamodel/sec_dm_astrophysical_parameter_tables/ssec_dm_astrophysical_parameters.html).

Select documented fields after deciding which estimates are appropriate. Use a left join when missing optional astrophysical parameters should not remove a star from the base sample.

### P2 — SIMBAD handling targets an old API and mixes quantity types

`updateDistfromSimbad.py:22`, `updateABSMAGfromSimbad.py:22`, and the name/detail helpers expect uppercase fields such as `PLX_VALUE`, `FLUX_V` and `MAIN_ID`. Astroquery's SIMBAD interface changed in 0.4.8, including lower-case result columns except for case-sensitive optical filters; see the [migration documentation](https://docs.astropy.org/projects/astroquery/en/latest/simbad/simbad_evolution.html). An offline modern-style `plx_value` / `V` response makes the absolute-magnitude helper return `(None, None)` rather than using the available data.

The distance updater also returns a `Quantity` from one branch (`:20`) and a numeric parsec value from another (`:25`). A mocked quantity response raises `UnitConversionError` when compared with an existing float distance; it also cannot be written with ordinary `json.dump` without conversion. Do not assume a `distance_result` column is a physical distance: its meaning and units must be checked against the selected service field. Missing/masked/nonpositive parallaxes and zero old distances also need explicit handling.

### P2 — The generic downloader loses acquisition metadata and hides failures

`DB-download-hippacarus.py:19` removes the row limit, but does not request all columns. VizieR defaults to `"*"` (standard columns); `"**"` requests all columns, as explained by the [VizieR client documentation](https://docs.astropy.org/projects/astroquery/en/latest/vizier/vizier.html#specifying-keywords-output-columns-and-constraints-on-columns). At `:25`, `result[0]` takes only the first returned table without checking its identity. At `:29`, plain CSV discards Astropy's units and metadata and overwrites a working-directory-dependent filename. This prevents a reliable reconstruction of field units, table identity and acquisition settings from the saved file alone.

At `:32`, exceptions are printed and swallowed. The function returns normally after an empty result or failed request, so command-line automation receives success unless another error occurs. A mocked service failure confirmed this behavior.

Use explicit table IDs, preserve raw VOTable/ECSV or equivalent metadata, write atomically, and return a nonzero exit status on failure. Add bounded retries and checkpoints. Large Tycho/APASS requests should use a deliberate bulk/batched strategy rather than loading an unlimited response and then another pandas copy into memory.

### P2 — Sampling, paths and dependencies prevent a reproducible refresh

Both Gaia scripts apply `TOP 2000` without deterministic ordering and label the output as a nearby-star catalog rather than a capped sample. Several scripts start network requests or file writes at import time. Updaters still use old `../datasets/` paths, which no longer resolve to the active catalog layout when run as originally intended. Astroquery is present in the current environment but absent from the application's `requirements.txt`; a fresh documented installation cannot run these downloaders.

Schema labels also need correction: `TemplateGenerator-CSV-Files.py:52` labels the Henry Draper catalog as Bright Star, and `:53` labels APASS as 2MASS, contradicting the downloader's menu.

## Verification performed

- Read the acquisition scripts, related enrichment helpers and saved schema descriptions.
- Checked VizieR, Gaia DR3 and SIMBAD documentation against the selected fields and units.
- Recalculated the saved Gaia CSV's selection and magnitude values without modifying it.
- Executed selected function definitions through AST extraction with mocked services and temporary files. This avoids the legacy scripts' top-level network and write side effects.
- Reproduced blank-distance skipping, swallowed download failures, modern SIMBAD column mismatch, quantity/float comparison failure and sexagesimal coercion loss.

No bulk catalog requests were submitted, and no catalog or downloader source files were changed. These checks do not prove which historical script produced every field of the active merged catalog; its complete provenance remains unresolved.

## Recommended implementation sequence

1. Establish an app-native acquisition entry point under `scripts/`, with noninteractive arguments, explicit catalog/table/release selection and output paths under `data/raw/`. Start with the small BSC source required by the sky view; keep existing archived scripts as references.
2. Save raw responses and a manifest containing service URL, table/release, exact query and filters, retrieval time, row count, schema/units, coordinate frame/epoch, and checksum. Treat capped samples as samples, with an explicit truncation indicator.
3. Normalize and enrich separately into `data/processed/`. Preserve HR/HIP/HD/release-specific Gaia IDs, nullable distances, band-specific photometry, uncertainties, source references and crossmatch quality. Optional physical data must not remove sky-visible stars.
4. Add offline tests for unit conversions, known-star examples, signs, nulls, schema changes, coordinate epochs, multi-table/ambiguous results, timeouts, retries, atomic output and completeness. Test incomplete responses against declared selection criteria before accepting a new snapshot.
5. Add a small, explicit live integration check after those pass. Produce a comparison report against the pinned source and the current 8,390-star Sun-sky membership before promoting any regenerated catalog.
