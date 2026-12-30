# Galaxy sampling review

The angular/distance grid is suitable for a coarse map of the selected catalogue once coverage is complete and population weights are used. The current incomplete point sample cannot yet establish the Galaxy's shape or spiral arms.

Generator: [`scripts/review_galaxy_sampling.py`](../scripts/review_galaxy_sampling.py). Evidence: [`report.json`](../data/processed/galaxy_sampling_review/report.json). It reads native Gaia partitions and the complete published StarHorse thin index without changing either source.

## Why two regions looked detailed

The initial audit pinned **8,320 verified Gaia model-distance records** across **172/1,728 cell/range pairs**, **161/192 sky cells**, and all nine distance ranges. Those marginal counts do not imply complete three-dimensional coverage: only **9.95% of pairs** were represented.

**7,168 records (86.2%)** came from 28 contiguous ICRS HEALPix cells, numbered 112–139, all in the **10–16 kpc heliocentric shell**. Their detailed patches reflect the acquisition order. The old display cap of eight reduced 8,320 acquired records to **1,376 selected points**; both slow acquisition and display thinning contributed to the sparse view.

The separately downloaded **9,979 StarHorse/APOGEE records** are candidate measurements awaiting distance-quality review and release-aware crossmatching. They do not yet enter the Galaxy preview. The named Gaia view's 190,782 nearby-core stars remain a separate opt-in overlay.

## Controlled reconstruction check

The complete StarHorse index provides a finite reference population with known model positions. The control retains **554,400 records** with a positive native EDR3 identity and `0 < distance < 100.001 kpc`, then applies the same 192 HEALPix × nine distance-shell grid. It selects a deterministic pseudorandom prefix per pair and compares its face-on histogram with the full reference, in 2 kpc pixels inside ±30 kpc and `|z| ≤ 3 kpc`.

| Target per populated pair | Selected records | Weighted histogram discrepancy | Unweighted discrepancy |
| --- | ---: | ---: | ---: |
| 8 | 9,885 | 3.42% | 16.15% |
| 64 | 59,844 | 0.93% | 12.60% |
| 256 | 173,626 | 0.57% | 9.27% |
| 1,024 | 396,933 | 0.22% | 5.23% |

Discrepancy is total variation: half the absolute difference between normalized pixel populations. This is one reproducible sampling realization against another survey's published model positions. It tests internal reconstruction, rather than Gaia distance accuracy or the true Milky Way density. The result supports larger batches and N/k weighting; it does not certify 0.57% physical accuracy.

## Acquisition and display changes

- First complete every pair to `min(N, 256)`, then extend to 1,024 and 4,096. The final upper bound is **7,077,888 unique model-sample records**, subject to available populations, service availability and disk guards.
- Prioritize missing sky cells and distance bands; retain population counts for genuinely empty pairs. Unknown pairs remain unknown.
- Preserve each old prefix, native measurements, units, uncertainties, flags and provenance. Increasing the final target saves the old checkpoint and original legacy quota. Complete an outstanding old-target UWS job before changing passes.
- Display up to **256 drawable records per pair** from the saved profile. This exposes all currently acquired model records. Future denser passes remain balanced; the UI and CLI can raise the limit. Acquisition weights and display weights retain separate meanings.
- Keep **at least 10 GiB free**, plus additional writer reservations. The persisted acquisition allocation measures available space when explicitly configured; preview snapshots have a separate **2 GiB** cumulative cap. Live refresh creates no snapshot copies. Current remains the startup default.

The point view does not apply population weights to brightness. The [implemented density view](galaxy_density.md) aggregates N/k, shows coverage explicitly, and illustrates native distance intervals without smoothing across gaps.

## What limits physical interpretation

The initial Gaia sample's median formal distance half-interval, `(p84 − p16)/2`, is **1.034 kpc**; its median relative value is **8.64%**. These are sample summaries, dominated by the early shell, rather than all-Gaia accuracy statistics.

DR4 GSP-Phot uses a distance prior derived from a mock catalogue and selected by sky pixel; ESA documents model mismatch and underestimated confidence intervals. More sampled estimates can retain those effects. [ESA GSP-Phot methodology and limitations](https://gea.esac.esa.int/archive/documentation/GDR4/Data_analysis/chap_cu8par/sec_cu8par_apsis/ssec_cu8par_apsis_gspphot.html).

N/k corrects our sampling within the selected parent. It does not correct Gaia's observational selection, the availability of astrophysical parameters, or extinction. Those require separate selection modelling. [ESA astrophysical-parameter completeness](https://gea.esac.esa.int/archive/documentation/GDR4/Data_analysis/chap_cu8par/sec_cu8par_intro/ssec_cu8par_intro_completeness.html).

The practical path is to complete the denser coverage pass, add an uncertainty-aware weighted survey map, and validate structure with reviewed spectrophotometric distances and complementary tracers before interpreting fine features as spiral arms.

## Verified expanded run

The [expansion check](../data/processed/galaxy_sampling_review/expansion-report.json) pinned **8,864 verified records**, all selected by the 256-per-pair display cap: **167/192 sky cells**, all nine distance ranges, **178/1,728 pairs with samples**, and **30 pairs at the new coverage target**. The first new 256-record batch completed in **167.3 seconds**; an earlier eight-record example took **185.1 seconds**. These are observed service timings, not a guaranteed rate.

The saved UWS URL and RUNID were resumed unchanged. All 176 partition versions present at restart and their native file hashes survived. Live preview growth from 8,608 to 8,864 was observed. Independent native verification checked all 8,864 records; the unobscured GPU check compared 64 rendered glyphs with Astropy, with maximum coordinate error below **0.000046 logical pixel**. Native interval fidelity does not establish physical distance accuracy.

The full suite passed **202 Python tests and 31 Rust tests**; two viewer integration tests also passed after the partial-progress fix. Normal startup still selects Current, and its protected source hashes are unchanged. Roughly **194.5 GiB** remained free at the check; the persisted acquisition cap is **180 GiB total** (179 Gaia + 1 StarHorse), with the independent 2 GiB preview allowance and guarded 10 GiB common floor. These disk figures are a dated observation, not a promise that other applications will leave the same space available.

[Expanded preview capture](../data/processed/galaxy_sampling_review/expanded-face-on.png) · [Independent rendering check](../data/processed/galaxy_sampling_review/face-on-render-check.json).

## Reproduce

```bash
./.venv/bin/python scripts/review_galaxy_sampling.py
./.venv/bin/python scripts/verify_gaia_structure_progress.py
# Inspect the configured plan; does not start another worker:
./.venv/bin/python scripts/download_gaia_structure.py --plan-only
# Open the live sample view; normal startup still opens Current:
./target/release/starmaps-app --catalogue galaxy-preview --download-progress
```
