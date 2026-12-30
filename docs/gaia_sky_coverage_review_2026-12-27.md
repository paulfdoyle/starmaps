# Gaia coverage and the missing Milky Way band

This is the historical investigation before implementation. The subsequent
[faint-sky layer and all-source diagnostic view](gaia_faint_sky_and_diagnostics.md)
address the rendering work identified here; the original findings below remain
as evidence of the earlier behaviour.

Audit date: 2026-12-27. The attached image shows a Sun-centred point distribution
offset from the GC guide. Its pixels alone do not identify the selected sampling
mode or active filters; the findings below come from the current code, local
completion receipts, importer manifest and existing independent full-data render.

## Earth sky uses a bright-star selection

The source previously labelled **Current** is the original merged bright-star
catalogue, with missing measurements recovered from a pinned BSC table. It is not
an untouched copy of the complete published Bright Star Catalogue. It is now
labelled **Bright star catalogue**, with that provenance in its tooltip. The
internal `legacy` ID and data remain the same.

The current native viewer applies apparent magnitude **≤6.5 in every stellar
Earth-sky source** (`Catalogue::scene_with_supplement` in
`crates/starmaps-app/src/lib.rs`). The bright-star sky has 8,390 entries in the
existing verified catalogue; Hipparcos uses V, Gaia uses G with labelled V
supplements. These bands are not equivalent visual selections. Gaia bright /
nearby reads a separate 4,858,776-ID bounded cache, not the billion-row bulk
archive. Switching from Gaia galaxy to Earth sky requests `legacy` explicitly
(`app_navigation.rs`).

The ordinary **3D star map** also uses these separate catalogues, with an
explicit Sun-centred distance radius. Its original bright-star source has
9,028 usable 3D positions; the Gaia bright / nearby cache has 190,782 approved
nearby positions. Increasing its camera radius cannot turn that cache into the
full Gaia galaxy archive. The separate **Gaia · galaxy** mode uses the bulk
archive and sampling described below.

There is no integrated faint-star Milky Way sky layer. A brighter sprite setting
cannot recover the sources excluded by the magnitude selection. The naked-eye
Milky Way band is the combined light of many individually faint stars along the
disc. ESA's [Gaia sky map explanation](https://www.esa.int/ESA_Multimedia/Images/2018/04/Gaia_s_sky_in_colour)
describes integrating brightness and colour across sky patches, including dark
lanes from foreground dust.

For an Earth-sky background, usable direction and observed photometry suffice;
individual distances and the galaxy renderer's AP join are unnecessary. Our
existing main-source archive should support a much richer sky layer. Derive a
tiled angular flux map from its faint sources, accumulating flux proportional
to 10^(-0.4m), with explicit photometry checks and exposure controls. Rotate the
same sky directions through the Earth-observer transform and horizon mask. Keep
bright stars individually selectable and exclude them from the background's
flux sum to avoid double counting. Count maps are useful diagnostics but are
not calibrated brightness images. This layer has not been implemented by this
audit.

## Main-source download is complete; 3D rendering selects a subset

Both `data/raw/candidates/gaia-archive-v1/worker-*/progress.json` receipts report
`phase: complete` and all assigned files verified:

| Product | Worker 0 rows | Worker 1 rows | Total |
| --- | ---: | ---: | ---: |
| Main source | 1,193,185,284 | 806,847,992 | 2,000,033,276 |
| AP / ap_xp | 474,573,780 | 525,365,500 | 999,939,280 |

These totals match the [published DR4 table counts](https://gea.esac.esa.int/archive/documentation/GDR4/Catalogue_consolidation/chap_cu9cva/sec_cu9cva_ingestion/ssec_cu9cva_ingestion_counts.html).
AP rows are overlapping measurements, not an extra billion stars. Completion
here means all source rows of these two products in the retained column
projections, not all columns and products of the Gaia release. This audit reads
the existing receipts; it does not rehash hundreds of GiB of native projections.

The current centre-detail cache has processed **all 1,788 / 1,788 regions** and
reports `incomplete_footprint: false`. Ordered, exclusive accounting is:

| Main-source outcome | Rows |
| --- | ---: |
| Does not pass finite stellar-probability ≥0.9 | 366,736,366 |
| Subsequently held: no matching AP record | 656,698,469 |
| Subsequently held: no valid model distance | 956,623 |
| Accepted native model positions | 975,641,818 |
| Total | 2,000,033,276 |

There are no additional direction/interval holds in this completed generation.
Failing the stellar-probability test includes unknown or low-confidence
classifications; it does not prove that every excluded source is nonstellar.
Missing AP does not prove that a source could never receive a useful distance
by another reviewed method. These are this renderer's eligibility rules.

Thus **51.22% of main-source entries are excluded from this particular 3D
parent**, though they remain acquired. The centre-detail cache retains **261,465
points** from the accepted parent; the default external draw budget is 200,000,
before viewport and other selection effects. The normal galaxy display is not
drawing a billion individual stars. Centre-detail sampling also changes relative
point densities to allocate spatial detail. See [importer methods](gaia_render_importer.md).

The existing [full unthinned render](../data/processed/galaxy_preview_verification/full-unthinned-20261225T172657Z/assessment.md)
independently scanned all 2,000,033,276 source rows and 999,939,280 AP rows,
rehashed 4,813 native files, and counted every one of the 975,641,818 eligible
model positions exactly once in both full frames. **77.97% lie within 5 kpc of
the Sun**. The Sun-centred envelope persists without viewer thinning. It is not
solely a draw-budget issue or a mistaken coordinate origin. Strict parallax
precision selection would further favour nearby sources.

Gaia's observed optical population, dust/crowding, and distance inference all
matter. [GSP-Phot documentation](https://gea.esac.esa.int/archive/documentation/GDR4/Data_analysis/chap_cu8par/sec_cu8par_apsis/ssec_cu8par_apsis_gspphot.html)
describes model-based distances, underestimated formal uncertainties and some
distant sources inferred as foreground stars. The present evidence does not
quantify each cause separately. Adding all accepted point glyphs cannot create
a complete measured external spiral. Young stars, clusters, Cepheids and radio
masers with assessed distances remain useful complementary structure tracers.

## Gaia products outside this acquisition

“Complete main source” does not mean “all Gaia detections.” DR4's all-source
astrometry and photometry tables each have **2,793,009,568 rows**, nominally
792,976,292 more than the main table. These products overlap the main catalogue
and each other; their totals must not be added as independent stars. The main
table consolidates sources passing astrometric and photometric quality criteria.
The [all-source astrometry documentation](https://gea.esac.esa.int/archive/documentation/GDR4/Gaia_archive/chap_datamodel/sec_dm_all--source_catalogues/ssec_dm_all_source_astrometry.html)
explains its heterogeneous provenance, fallback solutions and transient records.
[All-source photometry](https://gea.esac.esa.int/archive/documentation/GDR4/Gaia_archive/chap_datamodel/sec_dm_all--source_catalogues/ssec_dm_all_source_photometry.html)
includes records with approximate raw magnitudes instead of calibrated G.

These broader products and special crowded-field/source-environment products
could add useful sky measurements after identity/provenance and quality review.
They are not evidence of another 793 million trustworthy missing 3D stellar
positions. The main-source archive already contains ample faint-star data for
the first Earth-sky Milky Way layer; a new bulk acquisition is not its primary
blocker. A source-direction/photometry audit should precede any expanded download.

## Verification of the label change and audit

- Nine existing Python catalogue tests passed, including returning to the renamed
  original source.
- The native bright-sky selection/budget test passed in the release build.
- `render_full_gaia.py --verify-only` passed for the existing unthinned products:
  both full-frame totals and exact fine/coarse consistency were confirmed, with
  the protected catalogue inputs and startup selection unchanged. This check
  verifies saved outputs; the original full scan is the native-file evidence.
- The release application was rebuilt, packaged, signed and installed at
  `~/Applications/Starmaps.app` with no catalogue data changes.
- [Earth-sky capture from the installed application](../datasets/earth-sky/verification/coverage-labels/bright-star-sky.png)
  shows the renamed source and the explicit magnitude-limit/background notice.

The audit and label change do not add a faint-star background or new 3D distance
solutions.
