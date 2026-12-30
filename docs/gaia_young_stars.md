# Gaia DR4 hot-star acquisition and nearby young-star tracers

This pipeline downloads the entire official `ap_hot` catalogue and constructs
a reproducible **young-star tracer candidate** selection. Verification means
native measurements, completeness, identities, units, joins and selection
rules have been checked. It does not confirm the age of every individual star
or assign stars to spiral arms.

Current remains the viewer startup default. The existing source/AP archive,
catalogues and rendering caches are retained. The candidate database and maps
are separate products. An optional [verified Rust young-tracer layer](gaia_young_layer.md)
now exposes the five candidate profiles as individual stars; normal startup
continues to use Current.

## Verified result

| Profile | Sources |
| --- | ---: |
| Nearby OB candidates | 226,807 |
| Hotter candidate subset | 12,842 |
| Parallax S/N >=10 subset | 194,653 |
| Native model-age upper bound <=200 Myr | 48,793 |
| Next-best hot parameters, separate comparison | 41,688 |

The subsets overlap. All **1,211,183** parent records remain queryable,
including **11,618** without usable model-based XYZ. Independent checks found
zero missing/extra parent IDs and zero duplicates, matched every retained
native hot/base/enrichment/local-quality value, and rehashed **7,200** product
files. **44 tests passed**. An actual completed rerun of all four stages took
about six seconds, preserved manifests/counters and required no new downloads.
The new workspace occupies **2.40 GiB**.

See the [measured assessment](../data/processed/gaia-young-verification/assessment.md),
[verification report](../data/processed/gaia-young-verification/report.json),
[workflow checks](../data/processed/gaia-young-verification/workflow-checks.json),
and [individual-star maps](../data/processed/gaia-young-verification/nearby-young-stars.png).
The broader sample retains radial gaps; the hotter subset has localized
concentrations. These features have not been assigned spiral-arm names.

## Acquisition

```sh
./.venv/bin/python -u scripts/download_gaia_young.py
./.venv/bin/python -u scripts/build_gaia_young.py
./.venv/bin/python scripts/verify_gaia_young.py
```

The downloader defaults to `--stage all`. `--stage hot` and `--stage enrich`
resume the two acquisition stages independently. The builder also supports
`--stage base` and `--stage sample`. Run the downloader to completion before
the final sample stage. Every stage uses an exclusive workspace lock.

The complete native hot catalogue contains **13,045,699 rows**, in **1,788
files**, totalling **1,043,756,047 bytes**. All native columns, uncertainty
fields, flags, modes, nulls and original VOParquet metadata are retained.
Eight download workers use disjoint immutable assignments with exact HTTP
range resume, official MD5 checks, local SHA-256 receipts and strict int64
identity/sky-region checks. Row counts must match the complete official
inventory. The initial download and verification took approximately 76 seconds.
[Official table counts](https://gea.esac.esa.int/archive/documentation/GDR4/Catalogue_consolidation/chap_cu9cva/sec_cu9cva_ingestion/ssec_cu9cva_ingestion_counts.html).

The enrichment parent is exactly `flags_esphs IN ('0','1') AND
teff_esphs>10000`: **1,211,183 native IDs**, independently enumerated from the
complete downloaded hot table. This is the explicitly bounded enrichment
scope; the remaining hot records stay in the complete native product.

Two resumable UWS lanes fetch 48 disjoint exact integer ID ranges. LEFT joins
retain the hot parent when source/AP values are absent. Every returned ID set
must equal the independently enumerated local parent, and overflow/error
responses are rejected. The original VOTable responses, query strings, UWS
job URLs/receipts, schemas and typed Parquet round trips are retained.

Additional measurements include GSP-Phot extinction and reddening values and
their intervals, absolute G magnitude and age intervals, chosen library,
log-posterior/likelihood, posterior spread and MCMC acceptance. Astrometric
extras include the native tentative parallax bias, excess noise, visibility
periods and image-fit diagnostics. DR4 astrometric goodness of fit, origin
flags and winning-source IDs are recovered from the existing local archive.
There is no second full AP-XP download.

The new workspace has a **16 GiB cap** and checks live free space with a
**24 GiB working reserve**, providing margin above the requested **10 GiB
physical free-space floor**. Checkpoints survive a limit or connection failure.
The full bulk source/AP pass is complete and no longer grows its allocation.

## Measurement and identity model

Files live under `data/raw/candidates/gaia-young-dr4-v1/`. Native `ap_hot`
measurements remain in `hot/`; original quality responses in `enrichment/`.
Verified joined parent rows live in `sample-v1/` and are referenced by the
small `young-stars.duckdb` companion database. Native wide data are external
Parquet views, rather than duplicate SQL copies.

`ap_hot_native` and `catalogue_objects` expose all 13,045,699 hot-catalogue IDs.
`hot_parent_measurements` contains exactly one row per selected parent ID.
Additional views expose candidate profiles. IDs are always signed 64-bit
integers, and identity includes the Gaia release. These measurements enrich
existing Gaia objects; their count is not added to the main-source star count.

Native hot field names stay unchanged. `s_` fields come from the main source,
`a_` from the existing AP-XP projection, `q_` from the downloaded quality
enrichment, and `sq_` from local astrometric extras. Original field units and
definitions accompany the values. Missing data stay null. Missing-distance
or direction records stay in the parent and cannot receive a fabricated XYZ.

Coordinates retain native ICRS directions at J2017.5 TCB. Derived Galactic
maps use the same reference convention as the existing preview: Sun at
(-8.2,0,0) kpc, centre guide at (0,0,0), and no solar-height offset. This is
an explicitly adopted guide convention, not a new Galactic-centre measurement.

## Selection and uncertainty

The full declared policy is stored in `sample-v1/selection.json` and in DB
provenance. It is a project selection informed by published Gaia work, rather
than an ESA golden sample or an exact reproduction of a DR3 analysis.

The primary nearby OB-candidate profile uses best ESP-HS parameters (flag `0`),
hot temperatures with finite uncertainties, GSP-Phot temperature confirmation,
stellar gravity/classification, native photometry/astrometry quality flags,
RUWE <=1.4 and DR4 astrometric goodness of fit <=3. It requires adequate
visibility periods, corrected parallax S/N >=5, ordered native model-distance
intervals with relative half-width <=20%, and agreement with parallax within
three formal parallax errors. The model-distance volume is <=5 kpc from the
Sun with |z|<300 pc. Luminosity, extinction and GSP-Phot fit/library checks
reject additional contaminants. Exact thresholds and per-row failure bits
are queryable; cumulative counts and nonexclusive failure counts are recorded.

The published tentative parallax bias is **subtracted** from the measurement.
Both native values remain unchanged. The high-S/N inverse corrected-parallax
distance is a separate sensitivity diagnostic. It never replaces a missing
GSP-Phot distance and is not labelled a Bayesian distance posterior.
[Native bias definition](https://gea.esac.esa.int/archive/documentation/GDR4/Gaia_archive/chap_datamodel/sec_dm_main_source_catalogue/ssec_dm_gaia_source.html#tentative_parallax_bias).

Separate profiles retain a hotter subset (`Teff - native uncertainty >15000 K`),
a parallax S/N >=10 subset, a model-age upper bound <=200 Myr subset, and a
next-best ESP-HS flag `1` comparison. A native half-interquantile uncertainty
is not promoted to a calibrated Gaussian bound. Unknown ages remain unknown.
Native age estimates are model dependent; the hotter subset is a population
proxy and does not assign individual ages.

ESP-HS flags other than `0`/`1` can include cool sources mistaken for hot stars.
The full catalogue retains them, while the declared enrichment and candidate
selection isolate quality-controlled subsets. [ESP-HS guidance](https://gea.esac.esa.int/archive/documentation/GDR4/Data_analysis/chap_cu8par/sec_cu8par_apsis/ssec_cu8par_apsis_esphs.html).

The native modules are used separately to avoid the documented consolidated
temperature/parameter error affecting 71,213 sources. The retrieved known-issues
page is saved under `probes/`. Other survey systematics remain; in particular,
GSP-Phot intervals understate uncertainty, extinction is model dependent, and
selection effects remain. [Known issues](https://www.cosmos.esa.int/web/gaia/dr4-known-issues),
[GSP-Phot limitations](https://gea.esac.esa.int/archive/documentation/GDR4/Data_analysis/chap_cu8par/sec_cu8par_apsis/ssec_cu8par_apsis_gspphot.html).

## Query and verify

```python
import duckdb
db = duckdb.connect('data/raw/candidates/gaia-young-dr4-v1/young-stars.duckdb', read_only=True)
print(db.execute('SELECT count(*) FROM nearby_ob_candidates').fetchone())
print(db.execute('SELECT source_id,teff_esphs,teff_esphs_uncertainty,a_distance_gspphot,'
                 'a_distance_gspphot_lower,a_distance_gspphot_upper,ag_esphs '
                 'FROM younger_hot_candidates LIMIT 10').fetchall())
```

```sh
PYTHONPATH=src:tests ./.venv/bin/python -m unittest \
  test_gaia_young test_gaia_bulk test_gaia_archive test_gaia_async -v
```

Verification independently checks exact complete parent membership and
uniqueness, every native hot/base/enrichment value in the final parent,
units, null/position exclusions, selection counts and independent Astropy
coordinates. The report and individual-star plots are written under
`data/processed/gaia-young-verification/`.

The nearby plots show actual retained stars, with no fitted arms, synthetic
stars or density smoothing. Their five-kpc selection is not a Galactic edge.
The parallax comparison uses the same Gaia data and is not independent
observational validation. The next scientific acceptance step is comparison
with independent young-cluster/Cepheid tracers and sensitivity to the declared
selection, before naming any observed concentrations as spiral arms.
[Published Gaia arm-tracer methodology](https://arxiv.org/html/2206.06207v3).
