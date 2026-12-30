# Why the Galaxy preview looked spherical and centred on the Sun

The screenshot identifies a real sampling/display problem. The original acquisition grid is **192 directions × nine distances from the Sun**, with roughly equal retained counts per pair. Its unweighted point density is not the selected catalogue's population density. Moving the orbit centre to the Galactic-centre guide does not change that distribution.

Equal point counts in the 0–0.3 kpc and 50–100 kpc shells imply approximately **32 million times** as many plotted points per unit volume in the inner shell in the audited snapshot. That produces a central pile-up around the Sun even when coordinates and the camera are correct. A larger field of view only shrinks it.

## Measured effects

The read-only audit pinned **403,872 native model-distance records**. It checked pc/degree metadata and source/AP identity joins. Its plots independently transform ICRS coordinates with Astropy and retain the original catalogue l/b values. Their largest sampled angular difference was 0.025 arcsec, far below the 0.25-kpc diagnostic pixels. No coordinates were shifted to fit a Galaxy shape.

| Statistic | Equal-quota points | N/k-expanded selected survey |
| --- | ---: | ---: |
| Vertical / in-plane RMS spread | 1.02 | 0.39 |
| Population within 1 kpc of the Galactic plane | 36% | 82% |
| Sources more than 25 kpc from the Sun | 22% | 2.5% |
| Median Sun distance | 7.4 kpc | 2.7 kpc |

N/k expands each retained sample to its verified parent count. It corrects this acquisition thinning, not Gaia's observation probability, the availability of model distances, extinction or errors in those distances. Even the expanded observed survey remains concentrated toward our neighbourhood; it is not the entire Milky Way. ESA describes the [separate observational/AP selection functions](https://gea.esac.esa.int/archive/documentation/GDR4/Data_analysis/chap_cu8par/sec_cu8par_intro/ssec_cu8par_intro_completeness.html) and [GSP-Phot modelling and uncertainty limitations](https://gea.esac.esa.int/archive/documentation/GDR4/Data_analysis/chap_cu8par/sec_cu8par_apsis/ssec_cu8par_apsis_gspphot.html).

## Implemented correction

The native viewer now separates **Coverage sample** from **Survey population**. The first retains equal quotas to expose coverage. The second merges a provably recovered global random-index prefix inside verified strata. It removes the equal-bin display allocation using actual retained stars, with no copied stars, coordinate translation, invented spiral arms, plane flattening or changes to photometry/uncertainty data. Available detail is bounded by the least-complete retained prefix and reported. Invalid-distance records stay held; the Gaia nearby core stays separate.

Gaia documents `random_index` as a [random permutation intended for representative subsets and visualisation](https://gea.esac.esa.int/archive/documentation/GDR4/Gaia_archive/chap_datamodel/sec_dm_main_source_catalogue/ssec_dm_gaia_source.html). Capacity-limited recovered prefixes are not a guarantee of fixed-size sampling precision or a volume-complete physical Galaxy. [UI and algorithm details](viewer_ui.md#coverage-sample-versus-survey-population).

```bash
./target/release/starmaps-app --catalogue galaxy-preview --galaxy-distribution population
```

Current remains the startup default. Stars remain individual glyphs; density is optional. More retained records help the population view as native prefixes are extended. Repeating an equal-quota point view with larger quotas would retain the same structural bias.

## Galactocentric coverage and next data strategy

The audit also bins unchanged positions by **Galactic radius, azimuth and height**, separately from the observer-centred acquisition grid. It records source counts and N/k-expanded survey estimates for each voxel. A voxel without retained stars is labelled as having no sample evidence, not as physically empty.

Maintain two objectives: broad coverage for distant regions, and population-representative rendering for density structure. Equal quotas in a Galactocentric grid can help the first objective but also distort density if drawn without accounting for sampling. Merely changing the grid origin will not solve both.

The nearly completed all-sky bulk scan is reusable; a new download of the same files is not needed to obtain a population prefix. The next complementary data work is to review the already acquired **StarHorse/APOGEE** measurements and distance uncertainties, with release-aware identity matching and separate labels. Infrared-selected information and reliable structure tracers can help validate regions poorly represented in Gaia's optical/model-distance sample. They must not be used to manufacture a complete unseen far side or silently mix distance scales.

## Download speed

Profiling found that each 4 MiB transfer block rescanned the entire retained directory, taking about **0.105 seconds**. This alone imposed a theoretical ceiling near **38 MiB/s**, before network and processing. The downloader now reserves each complete request with a full scan, counts received bytes conservatively, and checks current filesystem free space for every block. It retains metadata headroom, range/checksum validation, the writer reserve and the 10 GiB common floor.

The measured guard overhead fell to microseconds per block. A subsequent one-minute observation transferred **2.07 GiB at 35.2 MiB/s**, compared with roughly 18–20 MiB/s observed before the fix. Network/file/processing conditions vary; the guard microbenchmark is not an end-to-end speedup claim. Increasing free disk space alone does not remove a synchronous bookkeeping bottleneck.

## Reproduce the read-only structure audit

```bash
./.venv/bin/python -m pip install -r requirements-analysis.txt
./.venv/bin/python scripts/review_galaxy_structure.py --output data/processed/galaxy_structure_audit
```

Outputs include native snapshot metadata, measurements of the sampling effect, Galactocentric voxel counts and an unsmoothed diagnostic figure. They do not modify acquisition files or enable density rendering in the app.
