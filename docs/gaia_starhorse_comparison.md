# Why the full Gaia distribution remains Sun-centred

The concentration persists in the **full, unthinned 975,641,818-record eligible Gaia model-position parent**. It is not created by the preview's point budget. Gaia's observed population, availability of model distances, extinction and distance inference all affect this distribution. Changing the camera or selecting around the Galactic centre cannot recover unobserved stars or remove distance-estimation bias.

This review keeps the active catalogue, viewer distances and **Current startup default** unchanged. All outputs are separate diagnostics using actual downloaded measurements. No synthetic population, distance rescaling or catalogue substitution was applied.

## What the complete parent maps show

| Stored parent | Records | Within 5 kpc of Sun | Within 1 kpc of Galactic plane |
| --- | ---: | ---: | ---: |
| Gaia eligible model positions | 975,641,818 | 77.97% | 82.99% |
| StarHorse/APOGEE DR17 complete six-field index | 562,424 | 79.36% | 80.86% |

These are different selected populations, not a controlled distance comparison. The StarHorse index contains directions and median distances for its entire parent, but uncertainty and flag fields have only been acquired for our 9,979-record full-field sample. Its complete footprint is a diagnostic, not an approved replacement 3D catalogue. Its narrow spokes also reflect targeted spectroscopy; they must not be interpreted as spiral arms.

![Full stored Gaia and StarHorse parent footprints](../data/processed/galaxy_preview_verification/starhorse-distance-20261225T175243Z/full-parent-footprints.png)

Top: face-on; bottom: edge-on. Independent logarithmic colour scales show actual records per 50-pc pixel, without smoothing, spatial thinning or expansion weights. Each ±30-kpc panel is a two-dimensional crop integrating the full third coordinate. Both datasets have a clear flattened component edge-on, while their observed counts remain concentrated near the Sun. They do not provide a complete face-on reconstruction of spiral arms.

The complete Gaia render covers all 2,000,033,276 stored main-source records and joins native AP measurements before applying the existing model-position eligibility policy. All 975,641,818 eligible records fit in each ±110-kpc full frame, with zero frame losses. Its hashes, eligibility counters and integer map totals were checked in the [full-render verification](full_gaia_render.md).

## Why this happens

1. **The observation and available-distance selection is observer-dependent.** Flux limits and foreground extinction preferentially remove faint/distant stars. GSP-Phot additionally requires suitable photometry, BP/RP spectra and a parallax measurement; its documented processing scope is G < 20. A complete download of that product is not a volume-complete census. [ESA GSP-Phot scope and limitations](https://gea.esac.esa.int/archive/documentation/GDR4/Data_analysis/chap_cu8par/sec_cu8par_apsis/ssec_cu8par_apsis_gspphot.html).
2. **The native model imposes a heliocentric distance boundary.** ESA defines `distance_gspphot` as a posterior median and restricts log10(distance/pc) to [0,5], giving 1 pc–100 kpc. Our complete native-file statistics reach 99,999.890625 pc. The outer 100-kpc envelope is a model boundary, not the physical edge of the Galaxy. [ESA field definition](https://gea.esac.esa.int/archive/documentation/GDR4/Gaia_archive/chap_datamodel/sec_dm_main_source_catalogue/ssec_dm_gaia_source.html).
3. **A precise parallax and a model distance are different products.** Weak parallaxes leave more dependence on photometric/spectral models and priors. ESA warns that formal GSP-Phot intervals are underestimated and that distant luminous Magellanic-Cloud members can receive foreground-dwarf solutions. This does not establish a universal correction for every star. [ESA limitations](https://gea.esac.esa.int/archive/documentation/GDR4/Data_analysis/chap_cu8par/sec_cu8par_apsis/ssec_cu8par_apsis_gspphot.html).
4. **Recovering an observed parent is different from recovering physical density.** N/k sampling weights can expand the selected observed catalogue, but cannot correct missing stars, extinction or biased distances. The unweighted full-parent maps demonstrate that preview sampling is not the whole explanation.

The viewer's explicit **GC selection radius**, initially 30 kpc, can independently create a GC-centred selection boundary. It is separate from the native 100-kpc Sun-centred distance limit. Neither should be confused with camera clipping. The full-frame diagnostic bypasses that viewer selection radius.

## Controlled comparison of matched stars

StarHorse/APOGEE supplies **Gaia EDR3 IDs**. Matching their numbers directly to DR4 would lose or misidentify records. We downloaded all official neighbourhood candidates for the sample, then queried all reverse candidates and required one probable association in each direction. This follows the release-aware [ESA association table](https://gea.esac.esa.int/archive/documentation/GDR4/Gaia_archive/chap_datamodel/sec_dm_cross_match/ssec_dm_dr3_neighbourhood.html); its probable flag is evidence rather than an absolute identity guarantee.

| Check | Result |
| --- | ---: |
| Original StarHorse full-field sample, all retained | 9,979 |
| Positive unique native EDR3 IDs | 9,849 |
| Unique reciprocal probable DR4 associations | 9,811 |
| Accepted associations whose numeric ID changed | 221 |
| Missing native ID / no probable match / no neighbour | 130 / 36 / 2 |
| Native DR4 main-source records found | 9,811 |
| Native AP records found | 9,784 |
| Ordered positive finite distance pairs | 9,777 |
| Pairs after excluding StarHorse output flags containing `BAD` | 9,247 |

The labelled `BAD` exclusion is a sensitivity test; it retains warning flags and is not a claim that every remaining measurement is reliable. All measurements and unmatched rows remain in `matched-measurements.parquet`, including the original flags and distance percentiles.

Gaia's native **pc** values are converted to derived **kpc** by division by 1,000. StarHorse's five native distance percentiles are already in **kpc**. All retained native columns, numeric types, nulls, units and descriptions are preserved separately under `sh_`, `g4_` and `g4ap_` prefixes.

For the 9,247 pairs without native StarHorse `BAD` flags:

| Native StarHorse distance | Pairs | Median Gaia / StarHorse | 16–84% spread of ratios | Within 20% |
| --- | ---: | ---: | --- | ---: |
| 0–1 kpc | 2,605 | 1.005 | 0.980–1.092 | 88.4% |
| 1–3 kpc | 1,415 | 0.974 | 0.891–1.043 | 91.7% |
| 3–6 kpc | 1,365 | 0.955 | 0.846–1.084 | 84.0% |
| 6–10 kpc | 1,251 | 0.957 | 0.785–1.204 | 65.4% |
| 10–16 kpc | 1,160 | 0.964 | 0.700–1.323 | 49.1% |
| 16–25 kpc | 851 | 0.925 | 0.543–1.531 | 36.3% |
| 25–50 kpc | 419 | 0.652 | 0.192–1.711 | 15.8% |
| ≥50 kpc | 181 | 0.264 | 0.064–0.912 | 9.9% |

![Matched native distance comparison](../data/processed/galaxy_preview_verification/starhorse-distance-20261225T175243Z/distance-comparison.png)

Overall the median ratio is **0.993**, with **70.6%** of pairs agreeing within 20%. For the **5,169** pairs also having native parallax signal-to-noise ≥10, agreement within 20% rises to **87.9%**. That cut also makes the sample much more local: 93.4% are within 5 kpc using Gaia distances, versus 58.4% before the SNR cut. A global high-SNR cut would therefore work against distant coverage.

The extreme distance tail includes possible halo/satellite members and problematic solutions; it is not a calibrated Milky Way disc sample. StarHorse itself uses Gaia EDR3 parallaxes, spectroscopy and multi-band photometry, and is not independent ground truth. See the [corrected StarHorse data and model](https://data.aip.de/projects/aqueiroz2023.html). The StarHorse update corrected ages/masses while leaving distances unchanged.

Native 16–84% intervals overlap in only **31.8%** of the no-`BAD` pairs. Median fractional interval half-widths are 0.84% for Gaia and 3.41% for StarHorse. These are formal model intervals, not demonstrated accuracy or an independent significance test. The extinction panel is conditional on a biased sample and is not evidence that extinction alone causes a particular distance discrepancy.

The [same-star face/edge comparison](../data/processed/galaxy_preview_verification/starhorse-distance-20261225T175243Z/matched-face-edge.png) uses identical DR4 directions in both columns to isolate the distance effect. **Its point density is deliberately biased by our initial sky/distance quotas.** Do not use it to infer either catalogue's population density; use the complete-parent figure above.

## Published comparisons: realistic targets

| Primary source | Figures to inspect | Relevance |
| --- | --- | --- |
| [Bailer-Jones et al. 2021](https://arxiv.org/html/2012.05220v2) | **21–22**, face/edge distributions and distance uncertainty; **26**, StarHorse comparison | Observed Gaia maps have Sun-centred concentration, radial features and extinction gaps. Figure 26 shows increasing distance disagreement at larger distances. Its EDR3 geometric/photogeometric and DR16 comparison differs from our DR4 GSP-Phot/DR17 test and is not a transferable calibration. |
| [Queiroz et al. 2023](https://arxiv.org/html/2303.09926) | **3**, combined spectroscopic-survey XY and RZ footprints | A useful targeted spectroscopic footprint benchmark. The drawn bar ellipse is a guide, not a fitted spiral reconstruction. Our APOGEE-only index is a smaller, different population. |
| [Gaia Collaboration, Drimmel et al.](https://arxiv.org/html/2206.06207v3) | **12**, OB versus RGB; **13**, OB overdensity and young clusters; **15**, young Cepheids | The relevant spiral-arm target is a selected young population. Nearby arm segments appear in OB stars, whereas old RGB counts are smoother. Extinction dominates more distant radial features. These figures explicitly specify tracer selection and statistical estimators. |

## Recommended next work

Keep the current all-star view as an **observed Gaia/model-distance distribution**. It can show a disc and coverage, but its raw counts do not currently justify a clean whole-Galaxy spiral reconstruction.

Build a separate, verified **young-tracer arm map** with documented distance methods, uncertainties and coverage; compare it to the published OB/cluster/Cepheid results. Use the existing hot-star pipeline as a candidate source, validating membership and contamination before interpreting arms. Display actual individual stars, and keep any published overdensity estimator an explicit optional analysis layer.

For distance validation, expand the matched comparison using the complete StarHorse/APOGEE full-field catalogue, plus suitable independent cluster/red-clump/Cepheid constraints. Retain several named distance solutions per source and release association evidence. Neither uniformly stretching Gaia distances nor filling unseen regions with invented stars is supported by this review.

## Reproduce and verify

Outputs and native evidence are in [the retained review directory](../data/processed/galaxy_preview_verification/starhorse-distance-20261225T175243Z/). The scripts use a 512-MiB analysis workspace cap and 20-GiB working reserve, protecting the requested 10-GiB floor. About **123.6 GiB** remained free at completion.

```bash
OUT=data/processed/galaxy_preview_verification/starhorse-distance-20261225T175243Z
# Network stage: resumable official association queries, with count completeness checks.
./.venv/bin/python scripts/compare_gaia_starhorse.py --output "$OUT" --stage match
# Local extraction from the pinned, verified complete Gaia archive:
./.venv/bin/python scripts/compare_gaia_starhorse.py --output "$OUT" --stage extract
./.venv/bin/python scripts/compare_gaia_starhorse.py --output "$OUT" --stage analyse
./.venv/bin/python scripts/compare_gaia_starhorse.py --output "$OUT" --stage footprint
./.venv/bin/python scripts/verify_gaia_starhorse.py --output "$OUT"
./.venv/bin/python -m unittest discover -s tests -p test_gaia_starhorse_comparison.py -v
```

Verification checks every joined native value/type/unit/null, exact 64-bit IDs, both association directions, saved response hashes and completeness counts, pc/kpc conversion, interval ordering and reported bins. Independent trigonometry reproduces the coordinate transform and full StarHorse count maps. Protected catalogue hashes and the startup default are checked again. Numerical preservation and complete processing do not certify every inferred physical distance.
