# Gaia faint sky and all-source distance diagnostics

For the full-catalogue comparison that treats identified Magellanic-Cloud and
cluster members with host-specific distances, see
[membership-distance methods](gaia_membership_distances.md) and
[the paired full-catalogue images](../datasets/gaia-light-diagnostics/full-membership-comparison/results.md).
The alternative is a separate sparse distance layer over the current Galaxy
model, with its depth assumptions and retained parallax contradictions recorded.

For the full-catalogue separation of high-quality inverse-parallax positions,
native GSP-Phot distances and Galaxy-prior estimates, see the
[radial-spoke investigation](gaia_spokes_investigation.md). It includes observed
sky-direction maps, stricter parallax controls, Magellanic-Cloud direction masks
and a check against published Gaia descriptions.

The Galaxy model has now been applied to **all 2,000,033,276 retained Gaia
main-source rows**, with no catalogue thinning. See the [full-catalogue results
and actual star-coloured comparisons](../datasets/gaia-light-diagnostics/full-galaxy-prior-render/results.md).
There are 1,856,279,490 individual placements and 143,753,786 explicitly unplaced
rows without usable distance evidence. Comparisons show the original selection
beside all positioned sources, and the previous fixed-prior hybrid beside the
Galaxy model using identical full stellar membership. The latter largely removes
the artificial ring but retains the pronounced Sol-centred concentration and
radial structure. These diagnostic exports do not change the ordinary viewer's
scientific catalogue distances.

For the earlier **individual-star sample** comparison that replaces the fixed 5 kpc
prior with a direction-dependent thin/thick-disc, bulge and stellar-halo prior,
see [Galaxy-prior point renders](../datasets/gaia-light-diagnostics/galaxy-prior/README.md).
It uses the same 200,000 source IDs and separates prior changes from posterior
sampling. The sharp 10 kpc shell disappears, but the nearby concentration
persists. This bounded comparison does not replace the historical all-source
density products documented below.

The sky light and base comparison images are derived in one read-only pass over
every retained row of the acquired Gaia DR4 main-source table. A separate bounded
correction pass constructs the hybrid. They do not download data, alter catalogues,
or promote inferred distances into the scientific database.

## Observed faint-star light

Earth sky defaults to a faint Gaia radiance background. Every source with valid
direction, finite native G>6.5 photometry and no explicit unreliable-G flag
contributes flux proportional to `10^(-0.4*(G-15))`. Unknown flags remain unknown
and do not silently become quality certifications. Explicitly flagged G values
are excluded; missing G and bright exclusions have separate counters. This is
independent of parallax, AP membership, stellar-probability and distance-quality
cuts. The full acquired main-source footprint contributes, including directions
that the 3D map cannot place.

The 2048×1024 Galactic longitude / sin(latitude) texture has equal solid-angle
pixels. Flux is divided by pixel solid angle, so the buffer stores relative
observed G radiance per steradian. Native BP−RP supplies a gentle illustrative
colour; absent colour is neutral. G controls luminance. These colours are not
calibrated visual-band sRGB. Foreground dust's observed attenuation remains;
there is no extinction correction, painted photograph or generated star field.

The native viewer samples that radiance through the inverse of its camera and
Earth-observer transforms, including continuous Earth rotation, precession,
aberration and solar deflection. The ground mask applies before drawing. Bilinear
longitude sampling wraps at the seam and clamps latitude at the poles. A bounded
512-pixel screen texture is regenerated after camera/exposure changes or
quarter-second time steps, keeping full-source catalogue work outside the render
loop. Background-only radiance is then tone-mapped with an exposure slider.

The original star mesh, catalogue membership, magnitudes, glyph colours, hit
testing and information cards remain above the background. G≤6.5 is excluded
from the radiance sum, preventing Gaia bright stars being counted in both Gaia
components. The V-selected legacy/Hipparcos lists are not identical to G-selected
Gaia; no unreviewed cross-release identity match is invented for that small
boundary difference. No individual faint source is claimed to be selectable.

## Separate best-effort diagnostic image view

Open **Views → Gaia · all-source diagnostics**, or the toolbar button
**Gaia distance diagnostics**. Closing this window returns to the underlying
ordinary view. Face-on and edge-on images support pan, zoom, hover pixel values,
contrast, a central 60-kpc crop and the full 120-kpc square. Full-frame outside
counts are shown; no projection silently clamps distant records into its edge.
Every raster uses 800×800, 150-pc pixels. Pixel values are source-equivalents,
not flux, stellar mass, or a completeness-corrected census.

Choose among:

| Method | What contributes |
| --- | --- |
| Best-effort hybrid (default) | Keep the parallax posterior where S/N≥10, the unreliable-astrometry flag is explicitly clear and 0<RUWE≤1.4. At other sources, prefer an available positive native GSP-Phot distance. Otherwise use the explicitly labelled parallax/prior fallback. |
| Native GSP-Phot | Every finite positive main-source model distance, without the old AP join or stellar classification cut |
| Positive parallax S/N≥5 | Inverse positive parallax; formal evidence comparison, without claiming the S/N threshold removes systematics |
| All sources, L=1.35 kpc | Parallax posterior mode under the explicitly stated EDSD prior; native fallback, then angular prior-only expansion |
| All sources, L=5 kpc | The same method with a deliberately broader prior; parallax-only sensitivity comparison |
| Supported parallax | The L=5 solutions with S/N≥5, explicit clear unreliable-astrometry flag, and 0<RUWE≤1.4 |
| Other parallax solutions | Remaining usable-parallax L=5 solutions, including low S/N and flagged measurements |
| Fallback | No usable parallax: native positive distance where present; otherwise the prior-only contribution |
| Stellar probability≥0.9 | The same L=5 reconstruction restricted to that native classification threshold; unknown/lower probability is excluded only here |

With distance `r` in kpc and measured parallax `p` and formal error `s` in mas,
the experimental posterior is proportional to

`r² exp(-r/L) exp(-(p-1/r)²/(2s²))`, for `r>0`.

For every finite parallax with positive finite formal error, its global positive
mode is selected by solving the stationary cubic and comparing positive roots.
Non-positive parallaxes are retained in the inference. High-precision positive
measurements use a numerically stable refinement near inverse parallax. No
parallax zero-point correction or extra covariance is invented. Formal errors
are not calibrated accuracy bounds, especially for flagged solutions.

The [EDSD method](https://bailer-jones.www3.mpia.de/parallax.html) is established,
but **neither fixed scale used here is a fitted selection-function model for this
DR4 sample**. L=5 is a sensitivity experiment, not evidence that uncertain stars
belong farther away. Comparing both priors tests whether inferred structure is
measurement-supported or assumption-sensitive. The build counts sources whose
two inferred distances differ by more than 25%.

The hybrid combines available evidence rather than replacing every native
photometric model with a weak parallax. It is still an experimental point
estimate, with selection and model limitations. A separate bounded correction
pass independently rehashes the same source generation and replaces the broad
parallax locations only where the hybrid prefers the native model; source
weights and the total population remain exactly conserved.

Sources with no usable parallax and no positive native model distance do not
receive invented observed 3D positions. Their actual angular counts are retained
on a 720×360 equal-area grid and spread along those directions over 128
equal-probability EDSD-prior distance nodes. This fractional **prior-only**
contribution is explicitly counted and separately inspectable. It is conditional
on a stellar prior even though some source classifications are unknown or
nonstellar; compare the stellar-probability image before interpreting features.

Weak parallax likelihoods can put posterior modes near the prior's mode `2L`.
Consequently, a ring near ten kpc in the L=5 modes is not evidence of a physical
Galactic ring. The finite angular/radial quadrature for prior-only sources can
also produce fine grid, spoke or shell patterns, particularly in the low-count
outer image. These are numerical/inference artifacts, explicitly labelled in
the view and export, rather than observed stellar structures. The native and
supported-parallax images provide comparisons without that prior-only expansion.

The all-source images account for the complete valid-direction main-source
population. They include sources formerly excluded from the AP/classification
rendering parent. Their stronger resemblance to an extended galaxy would not by
itself validate their inferred distances. Dust, optical survey completeness,
crowding, parallax systematics, unresolved binaries and extragalactic contaminants
remain. No assumed spiral arms, geometric stretching, artificial de-biasing
weights or brightness-based distance guesses are applied. Other acquired
DR3/EDR3 distance products are not joined to DR4 IDs without a reviewed
cross-release association.

## Build and verification

```sh
PYTHONPATH=src OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 .venv/bin/python -u \
  scripts/build_gaia_light.py --output datasets/gaia-light-diagnostics/v1
PYTHONPATH=src OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 .venv/bin/python -u \
  scripts/build_gaia_hybrid.py
PYTHONPATH=src .venv/bin/python scripts/build_gaia_hybrid.py --publish
PYTHONPATH=src .venv/bin/python scripts/build_gaia_light.py \
  --output datasets/gaia-light-diagnostics/v1 --plot-only
PYTHONPATH=src .venv/bin/python scripts/verify_gaia_light.py

PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -p test_gaia_light.py -v
cargo test --release --locked --offline -p starmaps-app --lib background_inverse
cargo test --release --locked --offline -p starmaps-app --lib angular_sampling
cargo build --release --locked --offline -p starmaps-app --bin starmaps-app

target/release/starmaps-app --view sky
target/release/starmaps-app --view sky --no-milky-way
target/release/starmaps-app --gaia-diagnostics --diagnostic-method hybrid --diagnostic-axis face
python3 scripts/capture_gaia_light.py
PYTHONPATH=src .venv/bin/python scripts/verify_gaia_light.py \
  --captures datasets/gaia-light-diagnostics/verification
```

The output directory must be new. The builder pins a complete importer
generation, enumerates its source receipts, checks disjoint ID ranges, hashes
every source file and validates native row counts/units and strict integer IDs.
It streams bounded batches; only compact rasters and provenance are written.
Source rows, angular counts, distance-route outcomes, each image's in/out-frame
weight, and original protected catalogue hashes must reconcile. A 20-GiB free
space guard applies throughout. AP records are not added as extra sources.

`progress.json` reports the ongoing scan. `manifest.json` is written only on
completion. Test subsets are explicitly marked and rejected by the native
viewer. The native loader checks file hashes, dimensions, finite/nonnegative
pixels, source accounting and image sums. Independent tests compare distance
modes against polynomial roots and exercise negative parallaxes, equal-area
pixel seams/poles, fractional count conservation and the prior quadrature.
Observer inversion is tested against the existing independent Astropy fixture
over multiple directions and Earth-rotation intervals.

`capture_gaia_light.py --diagnostics-only` repeats just the six image-view GPU
checks. A diagnostic capture waits for its own completed image and does not wait
for unrelated sky/photo overlays loading underneath the window.

The [completed run and measured findings](../datasets/gaia-light-diagnostics/v1/assessment.md)
include the source accounting, distance-method comparison, native captures,
pixel verification and rendering costs.

`faint-sky.png` and `distance-comparison.png` are exported scientific previews.
They are generated from the same raw flux/count buffers used by the viewer.
`count-and-flux.npz` preserves the full integer angular counts and accumulated
faint flux. Individual-star measurements and scientific database bytes stay
unchanged.
