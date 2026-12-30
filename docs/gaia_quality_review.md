# Gaia DR4 nearby quality review

Reviewed 23 December 2026. **Use 190,782 nearby source records as the conservative static 3D candidate core.** Keep every other acquired record with a review disposition. The current app, active catalogue, BSC source and Hipparcos/Rust candidates are unchanged. This work builds a quality decision layer, not a Gaia normalizer or Rust importer.

The [machine-readable report](../data/processed/gaia_quality_review/gaia-dr4-f35366208f2e/analysis-v1/report.json), [per-source decisions](../data/processed/gaia_quality_review/gaia-dr4-f35366208f2e/analysis-v1/nearby_decisions.parquet) and [exact core source IDs](../data/processed/gaia_quality_review/gaia-dr4-f35366208f2e/analysis-v1/core_source_ids.txt.gz) identify the result. IDs remain exact integers, with release and source-manifest identity retained in metadata. A source record is not proof of one physical single star.

## Why 83.2% are flagged

The original nearby query selected measured `parallax >= 10 mas AND parallax_over_error >= 10`, including faint sources and all measurement origins. These are query-selected candidates, not an independently established physical 100 pc census.

| Astrometric origin | Flag true | Flag false | Flag missing |
| --- | ---: | ---: | ---: |
| Standard AGIS (`all_source_astrometry`) | 510,170 | 278,018 | 0 |
| Source environment / SEAPipe | 1,041,790 | 0 | 19,797 |
| Non-single-star models | 0 | 0 | 15,011 |
| Crowded-field model | 0 | 0 | 11 |
| Total | **1,551,960** | **278,018** | **34,819** |

All 1,041,790 flagged SEAPipe records have `source_id == winning_source_id_astro`. This matches the documented secondary-source flag condition. Their formal astrometric errors are known to be underestimated, so high formal SNR cannot establish good distance precision. The source-environment and standard-AGIS cases need different interpretations. [ESA field definitions](https://gea.esac.esa.int/archive/documentation/GDR4/Gaia_archive/chap_datamodel/sec_dm_main_source_catalogue/ssec_dm_gaia_source.html), [ESA known issues, cached copy](https://www.dejavu.org/cgi-bin/get.cgi?url=https%3A%2F%2Fwww.cosmos.esa.int%2Fweb%2Fgaia%2Fdr4-known-issues&ver=95).

The AGIS flag tests combined astrometric uncertainty, observation coverage, and a duplication/ecliptic condition. SNR tests one parameter's quoted error; a mismatched or poorly constrained solution can still report high SNR. Gaia documents increased spurious-solution risk from crossmatching and relaxed acceptance criteria in DR4, while noting that some flagged solutions are useful. Without independent corroboration, retain them for review rather than automated 3D placement. [DR4 processing and unreliable-solution discussion](https://gea.esac.esa.int/archive/documentation/GDR4/Data_processing/chap_cu3ast/sec_cu3ast_proc/ssec_cu3ast_proc_secondary.html).

The measured population is dominated by faint flagged records:

| Native G range | Nearby rows | Flagged rows |
| --- | ---: | ---: |
| G <12 | 58,367 | 840 |
| 12 ≤G <16 | 148,618 | 5,728 |
| 16 ≤G <18 | 75,043 | 9,246 |
| 18 ≤G <20 | 237,070 | 198,162 |
| G ≥20 | 1,345,699 | 1,337,984 |

Median G is **21.35** for flagged sources and **15.04** for clear sources. Their median native SNR values are **32.61** and **550.41**, respectively. Selecting large positive measured parallaxes can preferentially retain spurious apparent neighbours. These observations explain the sample's composition; they do not prove which individual flagged sources are false. Every nearby row has a valid positive parallax error, and all stored SNR values agree with parallax/error within the float-precision tolerance. The large fraction is not a unit or boolean-parsing error.

## Diagnostic evidence

The [stratified probe](../data/raw/reviews/gaia-dr4/quality-diagnostics-20261223/sampling.json) retrieved 396 records using a fixed seed and explicit origin/flag/brightness strata. Live identifiers and overlapping measurements matched the frozen snapshot. Of these, 128 standard-AGIS records were suitable for reconstructing the published flag: 64 flagged and 64 clear. All 128 predictions matched. Among the flagged examples, 53 triggered the combined-error condition, 61 the visibility condition and one the duplication/ecliptic condition; triggers overlap. These are mechanism checks, **not population estimates of individual trigger rates**.

A separate [complete diagnostic supplement](../data/raw/reviews/gaia-dr4/core-diagnostics-20261223/manifest.json) retrieved all **217,866** pre-screened candidate IDs. It adds goodness of fit, RA/Dec errors and positional correlations, tentative parallax bias, visibility information, combined astrometric error and blending status. Every requested ID, original overlapping value, native unit, raw response and typed-table round trip was verified. No sample-based assumption is used to accept a core record.

## Adopted policy

The versioned [policy contract](../schemas/gaia-3d-quality-v1.json) defines a conservative project selection, rather than a universal Gaia validity rule:

1. Finite ICRS direction at native **J2017.5 TCB**; positive finite parallax and error, with consistent stored/recomputed SNR.
2. `unreliable_astrometry` explicitly false; origin `all_source_astrometry`; DR4 six-parameter code **95**; winning astrometric identity equals the source identity. Missing flags and special-model solutions require review.
3. Native SNR ≥100 and **0 <RUWE ≤1.4**. The RUWE cap is an additional conservative project choice. DR4 recommends `astrometric_gof_al` for interpreting fit quality, so require a finite value **≤3** as well. A small RUWE alone is insufficient. [DR4 fit-statistic definitions](https://gea.esac.esa.int/archive/documentation/GDR4/Gaia_archive/chap_datamodel/sec_dm_main_source_catalogue/ssec_dm_gaia_source.html#ruwe).
4. `blended == 0`; positive angular errors; finite correlations within [-1,1]; a positive-semidefinite 3×3 positional correlation matrix, allowing 1e-6 eigenvalue tolerance for rounded correlations.
5. A finite published DR4 `tentative_parallax_bias`. Retain native parallax and compute the separate corrected estimate using `p_corrected = p_native - bias`. Require corrected SNR ≥100 too. This uses the published DR4 field, not a correction from another release.

| Cumulative check | Remaining nearby records |
| --- | ---: |
| Acquired nearby sample; valid directions, epoch, errors and SNR ratios | 1,864,797 |
| Explicit clear astrometric flag, standard origin/code and matching identity | 278,018 |
| Native SNR ≥100 | 245,324 |
| RUWE ≤1.4 and >0 | 217,866 |
| DR4 goodness of fit ≤3 | 190,785 |
| Unblended | **190,782** |
| Valid positional covariance and bias-corrected precision | **190,782** |

Thus a flag/SNR/RUWE-only rule would have admitted **27,081** additional poor-fit candidates. Three more records need blending review. No remaining candidate failed the covariance or bias-corrected precision checks. Every one of the 1,864,797 nearby records has a primary disposition and overlapping reason bits; held records have null review distances so they cannot accidentally become renderable positions.

The core's corrected inverse-parallax distance has median **78.50 pc**. Its median quoted fractional distance uncertainty is **0.139%**, the 95th percentile **0.699%**, and the maximum **0.998%**. Median formal distance sigma is **0.104 pc**; the 95th percentile is **0.575 pc**. These linearized uncertainties omit uncertainty in the tentative bias, residual calibration and source modelling. The largest applied bias is about **0.715% of native parallax**. **The policy does not certify ≤1% absolute spatial accuracy.** Store both native and corrected estimates and their processing provenance.

Photometry and radial velocity do not gate static position eligibility. No selected core record has the native G-photometry warning, but that is an observed result rather than a geometry rule. **65,231 core records lack radial velocity** and remain usable for this static policy. They are not thereby approved for full space-motion propagation.

For greater density, flag-clear candidates with RUWE ≤1.4 number **231,705** at SNR ≥50 and **240,089** at SNR ≥20. These are pre-screening counts only: the extra records lack the complete diagnostic pass used above. Acquire/review their diagnostics before adding a lower-precision 3D tier. Do not recover flagged records merely by raising SNR.

## Contract for the next implementation

- Normalize all source measurements and masks, including held records. Carry the versioned disposition, reason bits, reference frame/epoch, origin and winning IDs; do not silently delete or assign fake distances.
- Use the reviewed nearby core as the first automatic static 3D eligibility set. Bind any future normalizer input to the raw and supplement manifest checksums. Preserve angular errors/correlations and native versus tentative-bias-corrected parallax separately.
- Retain the independent G ≤12 sky sample. Unknown distances or a held 3D disposition must not remove sky directions. This review has not approved automatic external placement of the additional, more distant G ≤12 records.
- Treat SEAPipe/crowded-field sources and NSS binaries through dedicated origin-aware adapters and validation. Missing NSS parallaxes in `gaia_source` are a documented upstream issue; the originating tables are the recovery route, not guessed distances. Physical duplicate/component matching remains separate.
- Keep Gaia at J2017.5 TCB for this policy. Do not mix it silently with native-epoch Hipparcos positions. A common display epoch needs proper-motion errors, the full relevant covariance, and explicit handling of missing radial velocities before propagation.
- Keep photometric eligibility separate. Geometry screening does not validate G-to-V conversion, luminosity, extinction, variability, or component/system flux.
- The [Gaia normalizer and Rust importer](gaia_normalization.md) are now implemented and verified against this core while retaining all acquired measurements and sky-only records. Their tests must preserve these distinctions, reproduce the selected membership, and verify any Cartesian positions/covariances against an independent astrometric implementation before activation.

## Reproduce and test

The cache and decisions require the existing optional catalogue dependency in `requirements-catalog.txt`. The cache is explicitly an analysis projection, not the normalized-catalogue format. Raw source and diagnostic files remain separate and immutable after their verified manifests are written.

```bash
# New cache directory required. Source snapshots are read only.
./.venv/bin/python scripts/review_gaia_quality.py \
  --snapshot data/raw/candidates/gaia-dr4/gaia-dr4-f35366208f2e \
  --cache NEW_CACHE

# The probe and full candidate supplement preserve queries/units/source metadata.
./.venv/bin/python scripts/probe_gaia_quality.py --cache NEW_CACHE --output NEW_PROBE
./.venv/bin/python scripts/enrich_gaia_quality.py --cache NEW_CACHE --output NEW_SUPPLEMENT

# Or reuse the already verified diagnostic directories shown above.
./.venv/bin/python scripts/review_gaia_quality.py --cache NEW_CACHE \
  --diagnostics NEW_SUPPLEMENT --probe NEW_PROBE --output NEW_REVIEW

PYTHONPATH=src ./.venv/bin/python -m unittest discover -s tests -p test_gaia_quality.py -v
```

Validation: **108 Python tests passed**, including nine new quality-policy tests. They cover null/true flags, extreme SNR, DR4 parameter codes and origins, ratio/error failures, precision boundaries after bias correction, high GOF with low RUWE, invalid covariance, blending, epoch and winner checks, and exact identities above 2⁵³. The exported core ID file was independently compared to the decision Parquet, including uniqueness, null distances for held rows and zero failure bits for accepted rows. Active launcher, renderer, loader, sky camera, JSON and pinned BSC checksums still match the original baseline.
