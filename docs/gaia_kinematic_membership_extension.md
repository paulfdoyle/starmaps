# Astrometric extension of Cloud and cluster memberships

This diagnostic extends membership coverage to faint sources and sources with
missing BP/RP, using measured proper motions, parallax and their covariance.
It preserves the published memberships and native catalogue measurements.

[Verified full-catalogue comparison](../datasets/gaia-light-diagnostics/full-kinematic-membership-comparison/results.md)
and [machine-readable alternative](../datasets/gaia-light-diagnostics/full-kinematic-membership-comparison/distance-layer.json)
are published after full rendering and independent readback.

## Data and scope

The spatial scan covers all 2,813 retained native Gaia files, representing
2,000,033,276 main-source rows. It selects 97,291,958 unique source records across
the full 15°/10° Cloud supports, foreground-control annuli, and well-populated
cluster supports. The cluster extension considers 166 hosts with at least 200
unambiguous published members inside a conservative support: the smaller of the
tidal radius, five projected half-light radii, and two degrees. Other clusters
retain their published members.

A further 42,891,376 source records complete cluster foreground controls beyond
the adopted tidal boundaries. These records are disjoint from the original
candidate set. They train and validate the foreground mixture; they do not add
another copy of any source to the rendered catalogue.

The 37 retained source columns omitted proper-motion errors and correlations.
Those exact columns are recovered from the original Gaia Parquet files using
checked HTTP byte ranges. IDs and all shared astrometric columns are compared
against the retained native projection; range checksums, stable ETags, scientific
schema and units are recorded. These receipts describe partial column recovery,
not verification of a new complete download against the original full-file MD5.

The numerical working set is under
`datasets/gaia-light-diagnostics/kinematic-membership/`, linked to a separate T5
directory. It does not replace the original distance cache. Prediction tables,
rendering buffers and final comparison images use the internal workspace.

## Model

Features are native parallax and the two native proper-motion components. All
three correlations enter the measurement covariance. Proper motion in RA is the
native cos-declination-weighted component. BP/RP is not an inference requirement.
G conditions the foreground mixture in three magnitude ranges.

Each host is compared with its own local foreground distribution, fitted as an
error-deconvolved Gaussian mixture with a broad outlier component. Host proper
motions have a fitted spatial gradient (quadratic across the Clouds); parallax
has a fitted shared astrometric centroid. The fitted centroid is not interpreted
as a new distance measurement. Cloud mixture fractions vary across two-degree
cells and magnitude bins. Cluster spatial likelihoods use truncated projected
Plummer profiles.

This follows the established use of error-convolved kinematic host/foreground
mixtures, rather than treating a sky cone as membership.
[Vasiliev, Gaia star-cluster methods](https://eugvas.net/docs/talk_may19_gaiastarclusters.pdf).

The likelihood explicitly adopts diagnostic systematic floors of 0.02 mas in
parallax and 0.03 mas/yr in proper motion. Measurement covariance is inflated
with RUWE and by another factor of two when the astrometry flag is not explicitly
clear; RUWE above three or unusable covariance is left unresolved. These are
conservative modelling choices, not a new calibration of Gaia uncertainties.

The previous inferred distances are not membership-classifier inputs. Training
uses deterministic bounded samples; inference evaluates every spatial candidate,
and rendering uses every retained source without catalogue thinning.

## Controls and safeguards

Known anchors and independent foreground astrometry are held out by exact-ID
hashing. Cluster controls lie beyond 1.15 times the adopted tidal boundary;
outer tidal debris can still make this a conservative comparison. Foreground
controls are tested at host-region positions to avoid an
artificially easy outside-region test. A model must recover at least half the
held-out members at its chosen score threshold, with foreground-control false
positives at most 1% and an upper-bound estimate of false discoveries at most 5%.
These are model-score checks before protection of existing catalogue labels.
Noise-degraded held-out members test faint-error sensitivity; this simulation is
not faint-source ground truth or proof of individual membership.

Assignments require a model score at least 0.95 (raised as high as 0.99999 when
validation demands),
a kinematic Bayes factor at least three, and a competing-host normalization.
Competing hosts can turn otherwise strong individual scores into unresolved
cases. The stored quantities are conditional mixture responsibilities and
diagnostic competing-host scores, not externally calibrated Gaia probabilities.

Existing published associations and their parallax vetoes remain protected. New
Cloud assignments require an unavailable published score: the extension does not
override existing Cloud classifications. Explicit galaxy/quasar classifications
are excluded. Clear astrometry with 0<RUWE≤1.4 and parallax S/N≥10 vetoes a host
assignment when the raw parallax contradicts its physical distance by more than
five combined formal-error and host-support sigmas. Sources with ambiguous host
support or unusable astrometry keep their current distance.

## Distances and rendering

New Cloud members receive host-centred draws at 49.6/62.8 kpc, with assumed
physical line-of-sight sigma 2/6 kpc. New cluster depths use the existing
conditional truncated Plummer model about the published mean distance and sizes.
These continuous source-ID-seeded draws are inferred physical placements, not
new parallaxes, and do not put every source on one exact distance shell.

The full-catalogue comparison uses the independently verified existing complete
point buffers. Every changed source is directly projected at its previous and
new distance, its previous contribution is removed, and its new contribution is
added. This is pixel-exact full-catalogue rendering without rereading unchanged
distances or thinning the catalogue. The independent verifier reconstructs the
change with a separate sparse-delta kernel and checks every output pixel.

The comparison holds native directions, source colours and stellar-selection
cuts fixed. It includes the current published-member alternative beside the new
extension, plus the original Galaxy-prior reference. Both a 60-kpc field and a
160-kpc field are exported with common exposure. No source brightness is adjusted
to hide remaining structure.

Readback checks exact IDs and every selected host score against its validated
model, foreground and publication protections, physical cluster support, and
every image pixel against an independent reconstruction of all point changes.
This verifies the computation, not the physical truth of individual inferred
memberships. Remaining selection effects, missing astrometry and population
differences can leave radial structure.

## Remaining SMC spoke decomposition

The follow-up [complete residual split](../datasets/gaia-light-diagnostics/smc-residual-components/results.md)
separates all 1,613,032 remaining SMC other-parallax model-distance sources into
190,096 with foreground/field evidence, 1,119,088 ambiguous memberships and
303,848 failing the current RUWE-based quality cuts. It retains current
distances, renders each group with common exposure and independently verifies
every point-count pixel. The field group includes possible background objects;
the quality-rejected sources still have motions and uncertainty fields.

## Reproduce

```sh
PYTHONPATH=src OPENBLAS_NUM_THREADS=1 .venv/bin/python scripts/prepare_kinematic_candidates.py
PYTHONPATH=src OPENBLAS_NUM_THREADS=1 .venv/bin/python scripts/recover_gaia_kinematic_covariances.py --candidates
PYTHONPATH=src OPENBLAS_NUM_THREADS=1 .venv/bin/python scripts/build_kinematic_memberships.py enrich
PYTHONPATH=src OPENBLAS_NUM_THREADS=1 .venv/bin/python scripts/prepare_kinematic_foreground_controls.py
PYTHONPATH=src OPENBLAS_NUM_THREADS=1 .venv/bin/python scripts/build_kinematic_memberships.py train
PYTHONPATH=src OPENBLAS_NUM_THREADS=1 .venv/bin/python scripts/refine_kinematic_membership_thresholds.py
PYTHONPATH=src OPENBLAS_NUM_THREADS=1 .venv/bin/python scripts/infer_kinematic_memberships.py
PYTHONPATH=src NUMBA_NUM_THREADS=12 OPENBLAS_NUM_THREADS=1 .venv/bin/python scripts/render_cached_kinematic_memberships.py
PYTHONPATH=src NUMBA_NUM_THREADS=8 OPENBLAS_NUM_THREADS=1 .venv/bin/python scripts/verify_kinematic_membership_render.py
PYTHONPATH=src OPENBLAS_NUM_THREADS=1 .venv/bin/python -m unittest discover -s tests -p 'test_kinematic_membership.py'
```

Receipts and previous scientific input catalogues retain their source links and
credits: ESA/Gaia/DPAC; Vasiliev & Baumgardt; Baumgardt database contributors; and
Hunt & Reffert. See each catalogue's citation and reuse terms.
