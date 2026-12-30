# Catalogue comparison in the viewer

Run from the repository root:

```bash
./.venv/bin/python scripts/run_bco1.py
```

Current stays the startup default. The panel buttons and F1 / F2 / F3 select Current, Hipparcos 1997 and Gaia DR4. N switches External / Sun sky; H centers the selected constellation (Orion initially). For a stable comparison, center once and then switch sources. Drag and wheel navigation in Sun sky retain the fixed observer at the Sun. Fn may be needed for function keys on macOS.

```bash
# Open Sun sky with Gaia selected after its verified cache finishes loading.
./.venv/bin/python scripts/run_bco1.py --catalogue gaia-dr4 --view sky

# Increase only the imported External-view sprite budget.
./.venv/bin/python scripts/run_bco1.py --catalogue hipparcos-1997 --max-stars 50000

# Inspect launcher options or use an alternate local collection.
./.venv/bin/python scripts/run_bco1.py --help
./.venv/bin/python scripts/run_bco1.py --collection /absolute/path/catalogue_sources.json
```

Install `requirements-catalog.txt` in a new environment to supply PyArrow. The original viewer dependencies suffice for Current. The collection must reference the already verified manifests, independent Python verification reports and Rust Arrow caches; opening imports checks all three checksums. Missing files, missing PyArrow, changed checksums, wrong units/frame/epoch/policy and incomplete cache counts produce a terminal error and leave the previous scene visible. The viewer performs no network requests and saves no default preference.

## Selection and units

| Catalogue | Total source records | External eligible | Native bright sky ≤6.5 | Bright sky records withheld from 3D |
| --- | ---: | ---: | ---: | ---: |
| Current | 9,079 loaded stars | 9,028 | 8,390 V | 51 |
| Hipparcos 1997 | 118,218 | 20,870 | 8,870 V | 4,180 |
| Gaia DR4 bounded selections | 4,858,776 distinct IDs | 190,782 | 11,848 G | 9,867 |

Sun sky retains **every** cache row marked sky eligible with a finite native apparent magnitude ≤6.5. Radius and the external sprite budget do not change this membership. A held distance remains unknown, even when a raw parallax measurement exists. The full acquired sky-only and fainter records remain in the immutable caches; the naked-eye-style viewer does not instantiate millions of faint sprites.

External admits only approved finite positive distances, first selecting the radius in pc, then applying the imported-scene sprite budget. The default 20,000 limit ranks by native apparent magnitude, with exact source ID as the tie-breaker. For example, at 100 pc, Hipparcos has 16,806 eligible stars and Gaia has 190,782; Gaia displays 20,000 and explicitly reports the cap. Current keeps its original scene without this new cap. At the initial 2 pc radius, very few stars appear; press 4 for 100 pc. This is a bounded Pygame viewer, not a demonstration of rendering all 4.9 million Gaia rows.

Hipparcos uses Johnson V, its SNR10 inverse-parallax distance policy and J1991.25 TT. Gaia uses native G, the [reviewed static 3D policy](gaia_quality_review.md) and J2017.5 TCB. Current uses its original V measurements / recovery and assumed J2000 directions. The loader rotates imported ICRS directions **and** approved positions into the viewer's Galactic world axes using the same orthonormal transform. Distances stay in pc, directions stay dimensionless, and native magnitudes are unchanged. No epoch propagation occurs. Preserving orientation across switches therefore compares the same coordinate direction, with native epoch differences still present.

These are different selections, bands and distance policies. Gaia G ≤6.5 is not equivalent to naked-eye V ≤6.5, and more displayed sources does not establish a more complete naked-eye catalogue. Very bright-source coverage, multiple-system treatment, variability and measurements differ. An external omission may be a distance-quality hold rather than a missing sky source. Matching physical identities and propagating them to a common epoch are future comparison features.

Imported information cards show exact HIP / Gaia source references, native magnitude provenance, epoch, colour provenance and distance availability. Gaia IDs remain integers throughout and are never represented as floating point or labelled HIP. Hipparcos now reads native spectra from its verified normalized table, restoring its colours and M/G filters. Gaia uses native BP−RP for illustrative colours; its spectra filters remain disabled. Imported planet filters remain disabled. No legacy descriptions, classifications or planet counts are copied across sources. The synthetic Sun has its own explicit reference flag, so the real HIP 99998 renders as a star. The [standalone Rust viewer](rust_viewer.md) shares this colour policy but has a smaller initial UI feature set.

Switching retains orientation, field of view, external radius and brightness, and closes old information cards and pointer drags. All Stars is selected on source changes. The selected constellation stays selected; Gaia highlights its sky-boundary members, while the existing seven-HIP Orion override applies to Current / Hipparcos. H uses the fixed ICRS centre (84°, −2°) for Orion in every source; other constellations use members in the loaded scene. Entering Sun sky retains the existing behavior of selecting apparent brightness and its preset. Restarting always returns to Current unless an explicit launch option selects another source. The [Orion comparison](orion_comparison.md) explains missing bright stars, native epochs, brightness / colour differences and independent projection checks.

## Verification

```bash
PYTHONPATH=src SDL_VIDEODRIVER=dummy ./.venv/bin/python -m unittest discover -s tests -q
./.venv/bin/python scripts/render_catalogue_validation.py
```

The fixture tests check bright-sky completeness across batches, unknown/held distances, radius-before-budget selection, empty scenes, native bands/epochs, exact large IDs, missing raw Hipparcos parallax, unit/integrity/count rejection and failed-load retention. An independent equatorial gnomonic calculation checks the ICRS-to-viewer transformation. The actual main loop switches all three sources through both projections using a selector click and function keys, preserving orientation, zoom and Sun position, and restoring all 8,390 current sky entries.

The real-cache rendering script independently reads sky membership and external eligibility from Arrow, compares those IDs with actual sprite groups, saves all six combinations and a return to Current, and verifies that the active JSON, pinned BSC source and collection file stay byte-identical. Images and [the generated report](../assets/images/generated/catalogues/report.json) are under `assets/images/generated/catalogues/`. Screenshots validate geometry and catalogue routing; human visual comfort on the target display still needs interactive use.

Earlier acquisition / normalization reports retain their original code-baseline hashes as historical evidence. This viewer change intentionally evolves launcher and renderer code; it does not rewrite those reports or any catalogue. Rerunning older acquisition checks that require their original runtime hashes needs an explicitly reviewed new code baseline, rather than treating historical code identity as a new data failure.
