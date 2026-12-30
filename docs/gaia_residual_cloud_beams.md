# Why Cloud spokes survive the membership correction

The follow-up [astrometric membership extension](gaia_kinematic_membership_extension.md)
adds 5,826,369 inferred members using proper motions, parallax and their covariance.
See the [verified full-catalogue comparison](../datasets/gaia-light-diagnostics/full-kinematic-membership-comparison/results.md).

The remaining beams are dominated by sources outside the accepted membership
lists that still receive our generic Milky Way distance posterior. The observed
angular overdensities are real catalogue structure; their long radial extent is
largely a model placement. The membership correction does not change those
unassigned sources.

[Full census, figures and tables](../datasets/gaia-light-diagnostics/residual-cloud-beams/results.md)
and [independent verification](../datasets/gaia-light-diagnostics/residual-cloud-beams/readback-verification.json)
cover 38,450,380 exact source IDs in the Cloud regions and adjacent control
annuli. Conservative RA/Dec row-group bounds were checked for all 2,813 native
files. Exact native directions then select the sources; there is no sampling or
HEALPix-ID approximation.

The apparent inner beam is defined as assigned distance 2–39.68 kpc in the LMC's
8-degree cone, and 2–50.24 kpc in the SMC's 5-degree cone. These are diagnostic
regions, not true foreground membership selections.

| Actual distance origin in the inner beam | LMC direction | SMC direction |
| --- | ---: | ---: |
| Our posterior, weak/other parallax | 9,999,473 | 1,819,220 |
| Our posterior, strong-quality parallax | 68,019 | 18,413 |
| Native Gaia GSP-Phot model distance | 593,999 | 159,029 |
| Applied membership distance | 0 | 121,707 |
| Total | 10,661,491 | 2,118,369 |

Our weak/other-parallax branch supplies 93.79% and 85.88%, respectively.
Including the strong-parallax posterior branch gives 94.43% and 86.75%.
The saved strong-parallax positions are posterior draws; they must not be
confused with the separate inverse-parallax control from the earlier spoke
investigation. Native GSP-Phot is also a model-based distance, although generated
by Gaia rather than by our code.

Most unassigned sources fall outside classifier coverage. Of the 9,595,882 LMC
inner-beam sources absent from the membership input, 8,344,410 have G>20.5 and
1,248,835 are brighter but lack BP/RP photometry. For the SMC, the corresponding
counts are 1,722,482 absent, 1,471,490 faint, and 250,308 brighter with missing
BP/RP. Together these explain 99.97% and 99.96% of the absent populations. The
published classifier base sample imposes G<20.5 and uses BP/RP and astrometric
inputs. [Gaia DR4 Cloud paper, section 2](https://arxiv.org/abs/2612.04025).

A separate native archive count and low-score query establish that the full
24,019,393-row membership table is covered by the original input plus a checked
supplement. The original export omitted 217,968 low-score rows, but those add
zero missing IDs in the inner-beam regions. These are therefore actual membership
coverage gaps, rather than eligible members missed by that export.

The central 2-degree unassigned populations have proper-motion medians close to
the corrected Cloud populations. Their median parallax errors are about 1.07 and
0.89 mas, compared with host parallaxes of 0.020 and 0.016 mas. This supports an
unresolved Cloud population statistically; it does not validate each individual
membership. The 1,156 LMC and 153 SMC known-member parallax vetoes are a very
small contribution to the remaining beam.

There are also foreground cluster rays. The SMC cone contains 106,004 corrected
47 Tuc members and 13,442 corrected NGC 362 members in the inner-beam interval.
Within 0.3 degrees of 47 Tuc, another 87,938 weak-posterior sources are assigned
beyond twice its 4.52-kpc distance; their median assigned distance is 19.35 kpc.
Within 0.15 degrees of NGC 362, the analogous figures are 3,773 sources and
27.93 kpc, versus its adopted 8.83 kpc. Their proper-motion medians are close to
the corrected cluster populations, supporting additional unresolved membership.
These are direction/population diagnostics, not new individual assignments.

The next modelling requirement is broader probabilistic Cloud and cluster
membership coverage, including faint sources and sources with incomplete
photometry, while retaining foreground populations. This investigation changes
no distances or viewer defaults.

## Follow-up after extended membership correction

The [remaining SMC component renders](../datasets/gaia-light-diagnostics/smc-residual-components/results.md)
show the complete residual population after the faint-source kinematic
extension. They distinguish affirmative foreground/field evidence from
unresolved memberships and current joint-astrometry quality rejections. The
decomposition keeps existing distances and accounts separately for native
distance estimates, strong-parallax placements and already assigned hosts.

## Reproduce and inspect

Native and derived per-source fields are saved in
`datasets/gaia-light-diagnostics/residual-cloud-beams/sources/`. Exact decimal
int64 IDs and example rows are available in
[the source example CSV](../datasets/gaia-light-diagnostics/residual-cloud-beams/example-residual-source-ids.csv).
The extraction generator is frozen and hash-pinned beside its manifest.

```sh
PYTHONPATH=src OPENBLAS_NUM_THREADS=1 .venv/bin/python scripts/audit_residual_cloud_beams.py --report-existing
PYTHONPATH=src OPENBLAS_NUM_THREADS=1 .venv/bin/python scripts/verify_residual_cloud_beams.py
PYTHONPATH=src OPENBLAS_NUM_THREADS=1 .venv/bin/python -m unittest discover -s tests -p 'test_cloud_beams.py'
```

The readback checks every retained native field, exact IDs, saved baseline and
membership distance replay, independent SQL counts and branch decisions, and
image hashes. Its proof describes reproducibility of the audit, not the physical
accuracy of the inferred distances.
