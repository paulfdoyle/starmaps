# Review of the 97 additions and 83 exclusions

**Keep the current runtime catalogue for now.** The downloader faithfully preserves BSC5P, but substituting its V magnitudes would mix changes in variable-star brightness with changes between component and combined-system photometry. A structurally complete catalogue is not automatically a faithful static naked-eye sky.

The [complete 180-entry review](../data/processed/bright_catalog_review/entries.md) lists every addition and exclusion, ordered by magnitude difference. The [CSV](../data/processed/bright_catalog_review/entries.csv) retains the source flags, both magnitudes, Hipparcos evidence, individual source links and recommended follow-up. The [machine-readable summary](../data/processed/bright_catalog_review/summary.json) records input checksums, counts and limitations. These are review outputs; no replacement magnitudes were applied.

## What was compared

The current Sun-sky selection is the actual runtime loader, including the 51 previously recovered stars and its V ≤ 6.5 cutoff. The candidate is the complete saved BSC5P snapshot `20261222T224616213365Z-122628cde2d8-29de3efe`, with the 14 historical nonstellar HR records excluded from stellar membership. Matching uses HR identity, not names or proximity.

| Membership | HR entries |
| --- | ---: |
| Current Sun sky | 8,390 |
| Candidate V ≤ 6.5 | 8,404 |
| Bright in both | 8,307 |
| Added by a direct substitution | 97 |
| Excluded by a direct substitution | 83 |
| Net increase | 14 |

Of the additions, **96 already have current catalogue rows**, with V above 6.5. Only **HR 596** lacks a current row. All 83 exclusions still exist in BSC; its V value puts them outside the cutoff. Thus “excluded” means excluded from the bright selection, not deleted from the source catalogue.

## Where the current magnitudes came from

For all **179 existing changed entries**, the current magnitude agrees with the independently retrieved Hipparcos `Vmag` to 0.01 mag (the largest floating-point storage difference is below 0.000001 mag). All 179 also match the earlier archived `star_database_colors.json`. Their HD identifiers match Hipparcos and BSC as well. This establishes source-value correspondence and persistence through the local processing history; the original ingestion path is undocumented, so it does not prove which intermediate database supplied those numbers. Matching HD also does not establish that the photometry covers the same components.

Both compared fields describe **V magnitudes**. This is not a general Gaia-G-versus-V mix-up. Hipparcos provides Johnson V; its source flags among these 179 entries are H: 136, G: 35, T: 8. H denotes a transformation from Hp using color information, G ground-based V, and T a Tycho-based value. Its separate `Hpmag` and percentile fields are in **Hp**, not V, and cannot be substituted as V-band means or full amplitude ranges. [Hipparcos field definitions](https://heasarc.gsfc.nasa.gov/W3Browse/catalog/hipparcos.html).

BSC's `vmag_code` is a different code system: H refers to original Harvard Revised photometry and R to a reduced Harvard value, not to the Hipparcos H transformation. Of all 180 records, 12 have H, 40 R, and 128 blank. Preserve these flags and the uncertainty markers; a blank is not an uncertainty estimate. [BSC field definitions](https://heasarc.gsfc.nasa.gov/W3Browse/star-catalog/bsc5p.html).

Lower magnitudes mean brighter stars. Here **ΔV = BSC V − current V**; additions have negative differences, exclusions positive ones. The gap distribution for the 179 comparable entries is:

| Absolute difference | Entries |
| --- | ---: |
| ≤ 0.10 mag | 77 |
| > 0.10 to 0.20 | 30 |
| > 0.20 to 0.50 | 21 |
| > 0.50 to 1.00 | 21 |
| > 1.00 | 30 |

Small changes can cross an abrupt 6.5 cutoff without indicating a serious error. They may reflect measurements, transformations, variability or component treatment; we do not have per-measurement evidence to attribute every small difference. Exactly V=6.50 remains included in both selections.

## Variable stars: a bright-state value is not a permanent sky

| Entry | Current V | BSC V | Assessment |
| --- | ---: | ---: | --- |
| T CrB, HR 5958 | 10.08 | 2.00 | Recurrent nova; do not render permanently at an outburst value |
| U Ori, HR 2063 | 10.62 | 5.40 | Periodic-variable flag; requires V light-curve/representative-state review |
| R Cas, HR 9066 | 9.97 | 4.80 | Periodic-variable flag; same policy question |
| R Ser, HR 5894 | 9.70 | 5.20 | Periodic-variable flag; same policy question |
| R Leo, HR 3882 | 10.35 | 6.02 | Periodic-variable flag; same policy question |
| Chi Cyg, HR 7564 | 7.91 | 4.23 | Periodic-variable flag; same policy question |

T CrB provides the strongest independently checked example: AAVSO lists **2.0–10.8 V** and identifies it as a recurrent nova. The BSC value equals the listed bright end, while the current value lies near the faint end. Neither catalogue number is a claim about its brightness today. Choosing the brightest catalogue number would introduce a conspicuous star into a static ordinary sky without an observation date. [AAVSO VSX: T CrB](https://vsx.aavso.org/vsx/index.php?oid=10602&view=detail.top).

The changed set has 28 Hipparcos P flags and 56 BSC variable identifiers (55 among the existing 179 rows). Some BSC identifiers are numeric suspected-variable references. These are evidence for follow-up, not proof that phase accounts for the complete difference in every case.

Hipparcos **D means duplicity-induced variability**, not necessarily intrinsic variation. There are 44 D entries here. R denotes revised color treatment, not a recurrent-variable class. Do not count D or R indiscriminately as physical variables. [Hipparcos flags](https://heasarc.gsfc.nasa.gov/W3Browse/catalog/hipparcos.html).

## Multiple stars: a component is not an unresolved point

Hipparcos explicitly marks **41 changed entries** as combined-light V: **12 additions and 29 exclusions**. Its combined-light flag describes photometry even when the mission resolved astrometric components. These flags overlap the variability and multiplicity flags; the counts must not be added together. [Hipparcos combined-light definition](https://heasarc.gsfc.nasa.gov/W3Browse/catalog/hipparcos.html).

For distinct unresolved components measured in the same band, fluxes add:

`m_total = -2.5 × log10(sum(10 ** (-0.4 × m_component)))`

| Example | BSC component V values | Summed V | Current V | Interpretation |
| --- | --- | ---: | ---: | --- |
| HR 5385 + 5386 | 6.86 + 5.12 | 4.92 | 4.86 at HR 5385 | Consistent with a combined-versus-component difference; not an exact match |
| HR 282 + 283 | 6.84 + 6.04 | 5.62 | 5.69 at HR 282 | Same interpretation, supported by the explicit combined-light flag |
| 65 Psc, HR 230 + 231 | 7.00 + 7.10 | 6.30 | 5.55 at HR 230 | Combined light can pass the cutoff despite both components failing it, but this does **not** explain the full gap |
| Alrescha, HR 595 + 596 | 5.23 + 4.33 | 3.94 | 3.82 at HR 595 | Existing system representation; adding a second flux source blindly would double-count light |

These are illustrative checks of identified pairs, not permission to group arbitrary nearby stars automatically. The 65 Psc residual and HR 365's 5.87→7.83 change remain open despite their combined-light flags. HR 4947's 5.63→6.54 change also lacks an explanation in the inspected flags.

**HR 596 is an omitted component record, not a missing naked-eye Alrescha.** The early archive contains HR 596 with a blank magnitude; the present JSON omits it. HR 595 remains at V=3.82. The supplemental Hipparcos record for HIP 9487 marks that V as combined light and gives a 1.876 arcsecond separation. BSC provides two HR components. Restore the component in a future source model, but choose one consistent combined-system representation for a naked-eye chart. [Alrescha component identities](https://www.stelledoppie.it/index2.php?iddoppia=7550&menu=29).

**Theta¹ Ori / HIP 26220 / HR 1893 needs special treatment.** Current V=4.98 versus BSC V=6.73 is not safely explained as ordinary stellar variability. ESA warns that its main-catalogue Hp photometry is affected by the multiple Trapezium system and directs users to corrected component values in the Double and Multiple Systems Annex. Its V source is H, so interpreting the current value as isolated-component V is unsafe. [ESA catalogue entry and notes](https://hipparcos-tools.cosmos.esa.int/cgi-bin/HIPcatalogueSearch.pl?hipId=26220).

The CSV also flags component-scope checks for HR 5756, 8493, 6926, 8265 and 8603. In particular, Hipparcos photometry for 5756, 8493 and 8603 refers to component B. None receives an automatic new magnitude.

## Disposition of every changed entry

These mutually exclusive categories prioritize follow-up. They are **not a count of fully explained physical causes**; for example, a small threshold change may also have a combined-light flag and is assigned to the combined-light category first.

| Review priority | Added | Excluded |
| --- | ---: | ---: |
| Combined-light flag | 12 | 29 |
| Component scope / duplicity | 16 | 1 |
| Periodic variability | 20 | 4 |
| Other variability evidence | 11 | 16 |
| Small threshold crossing without higher-priority evidence | 19 | 23 |
| Unresolved photometric discrepancy | 17 | 9 |
| Recurrent nova | 1 | 0 |
| Contaminated multiple-system photometry | 0 | 1 |
| Missing component row | 1 | 0 |
| **Total** | **97** | **83** |

There are **26 explicitly unresolved source discrepancies**, plus residual questions in flagged systems. A flag can identify a plausible issue without quantitatively resolving it. The complete review retains these uncertainties instead of manufacturing a corrected value.

## Conditions for switching the app

1. Retain the complete BSC acquisition as source data, with V, units, codes, uncertainty, component and variability metadata. Do not overwrite it with presentation choices.
2. Introduce a separate display-photometry policy: select a documented representative V for the fixed sky, or support dated variability. Record the chosen source and scope; avoid taking maxima or averaging magnitudes from incompatible sources.
3. Distinguish stellar components from unresolved observer-visible systems. Combine distinct component fluxes exactly once and apply the visibility limit to the resulting displayed system. A future relocated observer also needs component distances and absolute luminosities; a combined V value cannot simply be assigned to each component.
4. Verify the 26 unflagged discrepancies and the residuals in flagged systems using independent V photometry and component identities. Review the Trapezium annex and variable-star light curves explicitly.
5. Before promotion, test important constellation/system selections, no duplicate flux, the 51 distance-unknown sky stars, no fabricated external positions, and controlled rendering comparisons. This review changes neither projection nor rendering.

## Reproduce the review offline

The Hipparcos subset is a saved VizieR `I/239/hip_main` query for exactly the 179 existing HIP IDs; an additional one-record query covers Alrescha. The VOTables preserve source field descriptions, units and masks. Their adjacent `.source.json` files record URLs, query selections, retrieval times and checksums. The script validates response IDs and checksums, verifies the candidate files and computes bright membership using the current runtime loader. It makes no network requests and never writes an input file.

```bash
./.venv/bin/python scripts/review_bright_catalog.py \
  --candidate data/raw/candidates/bsc5/20261222T224616213365Z-122628cde2d8-29de3efe \
  --output-dir /tmp/starmaps-bright-review

PYTHONPATH=src ./.venv/bin/python -m unittest discover -s tests -p test_catalog_review.py -v
```

Choose an output directory without previous review files; existing reports are not overwritten. The source matches and counts are reproducible checks. A row's recommended follow-up is still a scientific review task, not a newly measured magnitude.
