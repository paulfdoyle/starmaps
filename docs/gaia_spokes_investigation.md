# Gaia radial spokes: full-catalogue evidence split

For the remaining Cloud-direction spokes after membership corrections, see the
[exact-source provenance and coverage audit](gaia_residual_cloud_beams.md).

The follow-up [membership-distance comparison](gaia_membership_distances.md)
adds published Cloud and cluster identities and host distances, with the full
catalogue rendered beside the unchanged Galaxy model. Its
[results and images](../datasets/gaia-light-diagnostics/full-membership-comparison/results.md)
include both Milky Way and wider fields so relocated Cloud members remain visible.

**The spokes are not introduced solely by our new Galaxy distance prior.**
They are visible in high-quality inverse-parallax positions, in unchanged native
GSP-Phot distances, and in the remaining Galaxy-prior placements. The mechanisms
are mixed: observed angular structure and angular selection survive every radial
distance choice, while uncertain/model-dependent distances stretch that structure
along lines of sight. Published Gaia analyses describe the same class of effect.

All **2,000,033,276** retained main-source rows were read. No star sampling was
used. The comparison below uses the complete stellar-probability>=0.9 selection.
Its three disjoint placed groups sum to **1,598,467,793** sources; another
34,829,117 sources in that stellar selection lack usable distance evidence.
Unknown and lower stellar classifications are not silently included as stars.

![High-quality parallax and Galaxy-inferred positions](../datasets/gaia-light-diagnostics/full-distance-evidence/parallax-vs-galaxy-model-face.png)

| Distance evidence | Sources | Within 5 kpc of Sol |
| --- | ---: | ---: |
| High-quality parallax, inverse-parallax distance | 117,717,891 | 98.11% |
| Preferred native GSP-Phot, unchanged catalogue model distance | 858,114,446 | 75.02% |
| Other usable parallaxes, our Galaxy-prior posterior draws | 622,635,456 | 22.18% |

The high-quality control requires formal parallax S/N>=10, explicitly false
`unreliable_astrometry`, and finite 0<RUWE<=1.4. Its positions use `1/parallax`
in kpc for parallaxes in mas, without our spatial distance prior. These cuts do
not remove all systematics and strongly favour nearby stars. The stricter
S/N>=20 control contains 60,018,926 sources. Native GSP-Phot distances are model
estimates and are deliberately kept separate from this geometric control.

The native-model population dominates the retained stellar membership and
remains strongly nearby. Conversely, 77.82% of the other-parallax group is already
beyond 5 kpc in the new model. A near-Sun appearance in the combined image is
therefore not evidence of a fixed 5-kpc rendering cutoff.

## The same high-quality sources retain their morphology without our prior

The [same-source control](../datasets/gaia-light-diagnostics/full-distance-evidence/strong-same-ids-no-prior-vs-prior-face.png)
compares all 117,717,891 high-quality sources using inverse parallax versus their
saved Galaxy-prior posterior draws. The broad morphology and spoke directions
persist. The correlation between log(1+count) face-on pixels is 0.98234; this is
a morphology diagnostic, not a distance-accuracy score. The nearby fraction
changes only from 98.11% to 97.96%.

The [20-kpc-wide zoom](../datasets/gaia-light-diagnostics/full-distance-evidence/parallax-vs-galaxy-model-face-local.png)
makes the radial structure in the geometric control easier to inspect.
The [observed-sky panels](../datasets/gaia-light-diagnostics/full-distance-evidence/observed-sky-directions.png)
use no distances at all and show angular extinction patterns, the Magellanic
Cloud overdensities and compact overdensities. The
[longitude-distance diagram](../datasets/gaia-light-diagnostics/full-distance-evidence/longitude-distance-spokes.png)
separately normalizes each projected-radius row to show which angular structures
persist across distances.

## The Clouds account for prominent beams, not every spoke

![Other-parallax stars before and after masking the Cloud directions](../datasets/gaia-light-diagnostics/full-distance-evidence/other-parallax-cloud-cones-face.png)

Removing an 8-degree LMC direction cone and a 5-degree SMC direction cone removes
**11,992,560** other-parallax sources (**1.9261%** of that group). Prominent blue
beams are suppressed while many other spokes remain. This is a localisation
test: it also removes foreground stars and creates angular holes. It is not a
physical reconstruction or a proposed production correction.

The native-model group contains 10,729,892 sources in the LMC cone and 2,063,666
in the SMC cone. Of these, **78.69%** and **77.50%**, respectively, have assigned
distances below 20 kpc. Our other-parallax group has corresponding fractions
**66.94%** and **70.05%**. These direction cones do not establish Cloud membership;
foreground populations, including clusters near those directions, are included.

ESA's current DR4 documentation explicitly warns that GSP-Phot often selects
nearby foreground-dwarf solutions for actual LMC/SMC stars. Our separate spatial
prior lacks a Cloud component entirely, so treating true Cloud members as generic
Milky Way stars is also a limitation of our model.
[ESA DR4 GSP-Phot limitations and priors](https://gea.esac.esa.int/archive/documentation/GDR4/Data_analysis/chap_cu8par/sec_cu8par_apsis/ssec_cu8par_apsis_gspphot.html).

## Other angular concentrations are real objects, without reliable member distances

The blind angular-peak search also finds positions consistent with known
clusters and external galaxies. Examples are the native-model peak near
(l,b)=(3.75,46.70) degrees, close to M5/NGC 5904 at (3.86,46.80), and the
other-parallax peak near (237.25,-64.90), in the direction of the extended Fornax
dwarf galaxy at approximately (237.1,-65.7). These are angular associations in
coarse equal-solid-angle bins, not cross-matched member lists.
[Published M5 coordinates](https://academic.oup.com/mnras/article/448/4/3215/960059),
[NED Local Group coordinates](https://ned.ipac.caltech.edu/level5/Mateo/table1.html).

A stellar classification does not establish Milky Way membership. Independent
radial placements of stars concentrated in a cluster or external galaxy can
stretch that angular concentration into a ray when membership/common distance
is not modelled. This is a reason to use membership-aware distances for those
populations rather than making the general Milky Way prior broader.

## Agreement with published Gaia descriptions

The Gaia Collaboration's DR3 disc-mapping paper discusses radial shadow cones
from foreground extinction in its density maps (section 4, figure 12), and
Sun-centred angular sampling effects in section 6. This is direct published
precedent for the observed class of pattern, though it is not a calibration of
our DR4 source sample. [Gaia Collaboration, A&A 674, A37](https://doi.org/10.1051/0004-6361/202243797).

ESA's DR4 documentation separately requires accounting for survey selection and
selection into astrophysical-parameter subsets, conditional on quantities such
as sky position, magnitude and colour. Our spatial prior does not include that
selection function or a fitted extinction/luminosity model. These controls do
not uniquely identify individual residual rays as dust, scanning law, crowding,
cluster structure or a particular distance error.
[ESA DR4 selection-function guidance](https://gea.esac.esa.int/archive/documentation/GDR4/Data_analysis/chap_cu8par/sec_cu8par_intro/ssec_cu8par_intro_completeness.html).

The retained main-source count also agrees exactly with ESA's published
`gaia_source` count. The 2.793-billion-row all-source tables are separate products;
the larger headline number does not demonstrate a missing main-table download.
[ESA DR4 counts per table](https://gea.esac.esa.int/archive/documentation/GDR4/Catalogue_consolidation/chap_cu9cva/sec_cu9cva_ingestion/ssec_cu9cva_ingestion_counts.html).

## Verification and reproduction

Every row's rotated equatorial direction agrees with the native Galactic
direction to within **0.024935 arcsec**. The strong-parallax-posterior, native and
other-parallax partitions reproduce **every palette pixel** of the previous full
stellar model exactly. Inside/outside camera totals and direction-cone removals
reconcile. All reused distance payloads were rehashed during the scan; the final
point/angular buffers and all 31 PNG exports passed independent readback checks.

Four unit tests cover evidence boundaries, cone masks, the inverse-parallax
control, per-view count conservation and invariance to batch boundaries.

```sh
PYTHONPATH=src NUMBA_NUM_THREADS=12 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
  .venv/bin/python -u scripts/investigate_gaia_spokes.py
PYTHONPATH=src OPENBLAS_NUM_THREADS=1 \
  .venv/bin/python scripts/verify_gaia_spokes.py
PYTHONPATH=src NUMBA_NUM_THREADS=4 \
  .venv/bin/python -m unittest discover -s tests -p test_gaia_spokes.py
```

[Generated method and complete image links](../datasets/gaia-light-diagnostics/full-distance-evidence/results.md),
[verified counts and cone findings](../datasets/gaia-light-diagnostics/full-distance-evidence/findings.md),
[readback verification](../datasets/gaia-light-diagnostics/full-distance-evidence/readback-verification.json),
[detailed literature notes](../datasets/gaia-light-diagnostics/full-distance-evidence/literature.md).
