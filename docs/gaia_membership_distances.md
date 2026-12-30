# Membership-aware Gaia distance comparison

For faint and missing-BP/RP sources beyond the published member lists, see the
[validated astrometric extension](gaia_kinematic_membership_extension.md) and its
[full-catalogue comparison](../datasets/gaia-light-diagnostics/full-kinematic-membership-comparison/results.md).

The follow-up [residual Cloud-beam audit](gaia_residual_cloud_beams.md) identifies
which sources remain in the apparent spokes, separates their distance origins,
and checks magnitude, photometry and foreground-cluster membership coverage.

This adds a separate distance alternative for published Magellanic-Cloud and
cluster members. It reads the full retained Gaia dataset and renders the current
Galaxy model beside the alternative. The current native measurements and base
distance cache are preserved.

[Full comparison and verified counts](../datasets/gaia-light-diagnostics/full-membership-comparison/results.md)
and [machine-readable distance layer](../datasets/gaia-light-diagnostics/full-membership-comparison/membership-distance-layer.json)
are generated after full-catalogue projection and independent sparse-change
readback. Both the original 60-kpc field and a 160-kpc field are included: stars
moved to the Clouds must remain visible in the wider comparison.

## Cloud identities and distances

Identities and probabilities come from the published DR4
`gaiadr4.lmc_smc_members` table. Cloud selection follows the paper's published
clean-sample score cut, **finite S>0.01**, within the corresponding classifier's
native LMC/SMC footprint. These are separate classifier scores, not a joint
two-class probability. Native coordinates enforce the footprints, with a
0.05-degree boundary tolerance for rounded published centres. Unavailable scores
are explicitly rejected even if the archive query returned the row. No source
becomes a member merely by lying inside a sky cone. Remaining ambiguous-host
and Cloud/cluster conflicts are withheld.
[ESA table definition](https://gea.esac.esa.int/archive/documentation/GDR4/Gaia_archive/chap_datamodel/sec_dm_performance_verification/ssec_dm_lmc_smc_members.html).

The dedicated Cloud GSP-Phot medians are used where the published intervals are
finite and ordered and the median lies within broad host support (0.5–1.5 times
the adopted host-centre distance). The paper describes these fits as using
Cloud-specific priors rather than the ordinary Milky Way GSP-Phot treatment.
[Gaia Collaboration, From the Magellanic Clouds to M31 and M33](https://arxiv.org/abs/2612.04025).

Members without such a usable fit receive a host-distance draw centred at
49.6 kpc for the LMC or 62.8 kpc for the SMC. Physical line-of-sight depth sigmas
of **2 and 6 kpc**, respectively, are explicit diagnostic assumptions. They are
not measured individual distances or uncertainties on the mean Cloud distance.
Source-ID-seeded draws are deterministic and continuous, avoiding placement of
all members on one common heliocentric shell. The published bounds are retained
in the input tables, without claiming their formal precision is calibrated.

## Cluster identities and distances

Globular memberships come from the full
[Vasiliev & Baumgardt EDR3 v2 catalogue](https://zenodo.org/records/4891252),
using probability >=0.9. Cluster mean distances, uncertainties and sizes come
from the pinned [Baumgardt parameter table](https://people.smp.uq.edu.au/HolgerBaumgardt/globular/newdata/parameter.html),
whose distances are mostly from Baumgardt & Vasiliev (2021). Unresolved catalogue
names/centres are recorded and not turned into invented host identifications.

The existing Hunt & Reffert 2024 catalogue supplies open-cluster members and
distance percentiles. Selection uses native type `o`, CST>=3, at least ten
members, positive ordered distance percentiles, fractional half-width
`(dist84-dist16)/(2*dist50)<=0.2`, and positive physical radii. Individual members
require probability >=0.9 and native tidal-radius membership. The original
distance percentiles remain group measurements.
[Hunt & Reffert catalogue](https://cdsarc.cds.unistra.fr/viz-bin/cat/J/A+A/686/A42).

E/DR3 identities are associated with DR4 through the official
`gaiadr4.dr3_neighbourhood` table. Only native probable matches with unique
counterparts at both endpoints are accepted. Queries include *all* probable
DR3 counterparts of the selected DR4 objects, including counterparts outside the
member list, so uniqueness is not falsely established by a restricted subset.
Angular/magnitude checks and exact int64 IDs are retained. Multi-host sources
are withheld. [Gaia cross-release association definition](https://gaia.aip.de/metadata/gaiadr4/dr3_neighbourhood/).

Cluster depths are conditional Plummer realisations about the published group
distance, truncated by the physical tidal sphere and preserving the measured
sky directions. The scale comes from the published projected half-light radius.
Mean-distance uncertainty is shared by the cluster and is **not** independently
sampled for each member. Identified outer members beyond that physical model use
the published group point distance with internal line-of-sight depth explicitly
unresolved. These are membership-model placements, not new measured parallaxes.

## Conservative contradictions and unchanged sources

An explicitly clear astrometry flag, 0<RUWE<=1.4 and parallax S/N>=10 identify the
formal-parallax control. Such a source retains its current distance if its raw
parallax contradicts the host parallax by more than five combined formal-error
and host-support sigmas. The host support includes adopted Cloud depth or the
cluster's shared distance uncertainty and tidal scale. This is a conservative
formal consistency rule; it does not invent a parallax zero-point calibration.

Every other source retains its previous distance or explicit unplaced state.
Accepted membership information can place an existing downloaded source that
previously lacked usable individual distance evidence; that is counted separately
from replacing an existing placement. Neither stellar classifications nor native
directions/colours change. The stellar-only comparison holds the native
probability>=0.9 classification selection fixed.

## Files, verification and reproduction

Native query results, original cluster inputs, complete source counts, job URLs,
release associations and hashes are under
[membership inputs](../datasets/gaia-light-diagnostics/membership-inputs/).
Long requests that exceeded the public archive's 60-second allowance were split
into resumable pages. Successful parts are preserved and the Cloud total must
match an independent native count.

The original paged query overfetches unavailable scores but misses 155 finite
low-score LMC members. Its preserved result is supplemented by
`cloud-clean-supplement.parquet` before selection. The resulting local union
contains 23,801,425 rows; applying the published finite-score and footprint
criteria gives exactly 14,013,185 LMC and 2,356,728 SMC members before conflicts.
The builder checks those totals and refuses an incomplete selection. The native
supplement query and hash receipts are preserved beside the input files.

The new distance layer is sparse: per-file exact DR4 IDs carry the old, proposed
and applied distances, group, membership probability, method and veto status.
No second 2-billion-row float64 cache is required. Baseline 60-kpc projections
must match the preceding full model pixel-for-pixel. Independent readback then
rebuilds every sparse point removal/addition and requires it to reproduce every
pixel in both final cameras, both views and both source classifications.

```sh
PYTHONPATH=src .venv/bin/python scripts/prepare_gaia_cluster_members.py
PYTHONPATH=src .venv/bin/python scripts/acquire_gaia_membership_tables.py cloud-pages
PYTHONPATH=src .venv/bin/python scripts/acquire_gaia_membership_tables.py cluster-pages
# Use the completed cloud-data.parquet union, including the preserved 155-row
# cloud-clean-supplement.parquet, rather than the historical primary export.
PYTHONPATH=src .venv/bin/python scripts/extract_gaia_cloud_coordinates.py
PYTHONPATH=src .venv/bin/python scripts/build_gaia_membership_overrides.py
PYTHONPATH=src NUMBA_NUM_THREADS=12 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
  .venv/bin/python -u scripts/render_gaia_membership_comparison.py
PYTHONPATH=src NUMBA_NUM_THREADS=8 OPENBLAS_NUM_THREADS=1 \
  .venv/bin/python scripts/verify_gaia_membership_comparison.py
PYTHONPATH=src NUMBA_NUM_THREADS=8 \
  .venv/bin/python -m unittest discover -s tests -p 'test_membership*.py'
```

Membership coverage and contamination remain source-dependent. This corrects
identified members; it does not remove extinction/selection shadows, resolve
every cluster or external galaxy, or produce a complete physical Milky Way map.
Credits: ESA/Gaia/DPAC; Vasiliev & Baumgardt; Baumgardt database contributors;
Hunt & Reffert. See each linked catalogue's citation and reuse terms.
