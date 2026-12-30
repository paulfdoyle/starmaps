# Gaia archive face-on and edge-on review

Checked 25 December 2026 using one pinned generation of the native Rust preview. All scientific positions, sampling policy, colours and app defaults were left unchanged. Both Gaia downloaders and the native importer remain running. This review concerns **Milky Way (Gaia) / galaxy-preview**, including the question about Andromeda in that same view.

## Result

The preview still looks spherical. It is not yet a faithful reconstruction of the Milky Way's full shape. The retained centre-detail points and the observed parent population have different spatial distributions. Changing the camera's orbit centre did not change the observations or make those distributions equivalent.

The snapshot contains **216,159 retained native stars**, representing **415,091,646 eligible matched model-distance candidates** inside **874 / 1,788 processed native regions**. Source rows processed total **919,838,368**; source/AP products overlap and must not be added as stars. Only 147 of the original 192 level-2 source cells have any processed source rows, with partial coverage possible within an occupied cell.

| Diagnostic | Retained centre-detail points | N/k estimate of the observed matched parent |
| --- | ---: | ---: |
| Within 1 kpc of Galactic plane | 22.0% | 79.8% |
| Within 5 kpc of Sun | 2.6% | 75.6% |
| Beyond 25 kpc from Sun | 30.8% | 2.7% |
| Within 2 kpc of centre guide | 20.0% | 4.4% |
| Vertical / in-plane RMS ratio | 1.075 | 0.488 |

The raw points strongly overrepresent sparse distant volumes. The weighted estimate has a flattened concentration along the Galactic plane, but remains strongly local. Its estimated centroid is (-4.99,-0.53,-0.37) kpc relative to the adopted centre guide; the Sun is (-8.2,0,0) kpc. These statistics describe the processed, classified, model-distance parent, not the complete physical Galaxy. Sparse prefixes, partial angular coverage and model systematics limit inference. Radial wedges are not evidence of spiral arms.

[Unsmoothed independent four-panel diagnostic](../data/processed/galaxy_preview_verification/archive-structure-20261225T132214Z/face-edge-comparison.png). The app's native Structure analysis histogram sums match the independent Astropy calculation. Individual-star mode remains unchanged; no density overlay was enabled.

## Apparent circular clipping

The native renderer was checked at the same camera target, using all retained points without a draw-budget loss:

| Native GPU capture | Stars on screen | Stars rendered outside the viewport's inscribed ellipse |
| --- | ---: | ---: |
| [Face-on, 30 kpc scale](../data/processed/galaxy_preview_verification/archive-structure-20261225T132214Z/face-on.png) | 191,304 | 2,286 |
| [Edge-on, 30 kpc scale](../data/processed/galaxy_preview_verification/archive-structure-20261225T132214Z/edge-on.png) | 187,352 | 2,086 |
| [Face-on, 100 kpc scale](../data/processed/galaxy_preview_verification/archive-structure-20261225T132214Z/wide-face-on.png) | **216,159 / 216,159** | 0; entire cloud fits within that wider field |

Independent projections predict every on-screen count exactly. Sixty-four glyphs in each capture agree within **0.000031 logical pixels**. Actual GPU pixels were checked at up to 16 native star positions outside the inscribed ellipse. The adopted Galactic-centre camera target is correct. There is no circular viewport mask in these captures.

There is a real **distance-product boundary**: the snapshot reaches 99.978 kpc from the Sun. ESA documents a prior restricting `distance_gspphot` to **1 pc–100 kpc**. This creates a spherical outer support boundary around the observer even though the renderer and importer impose no 100-kpc radial selection on archive points. It is not the measured edge of the Milky Way. Native model percentiles remain attached and do not account for all systematic errors. [ESA distance-field definition](https://gea.esac.esa.int/archive/documentation/GDR4/Gaia_archive/chap_datamodel/sec_dm_main_source_catalogue/ssec_dm_gaia_source.html), [GSP-Phot methods and limitations](https://gea.esac.esa.int/archive/documentation/GDR4/Data_analysis/chap_cu8par/sec_cu8par_apsis/ssec_cu8par_apsis_gspphot.html).

## Andromeda in this galactic star view

Andromeda is **not represented at its actual position** in the Gaia galactic preview. The retained model-distance field cannot place a source at Andromeda's distance. A source in the same sky direction with a model distance below 100 kpc is not thereby a verified Andromeda member. Increasing the camera's zoom-out limit alone cannot supply its physical distances.

The already downloaded, checksum-pinned **HECATE v1.1** row PGC 2557 / NGC0224 / MESSIER 031 gives:

- RA **10.684684°**, Dec **+41.268978°** (native J2000 coordinates).
- Distance **772.2 kpc**, native 68% interval **736.6–815.0 kpc**; method `N`, 169 contributing measurements.
- Independently transformed direction **l=121.1743°, b=-21.5731°**.
- In this viewer's adopted centre convention, approximately **(-379.9,+614.4,-283.9) kpc**. These transformed coordinates are a reference, not new Gaia measurements.

[Andromeda's actual reference location versus the current distance volume](../data/processed/galaxy_preview_verification/archive-structure-20261225T132214Z/andromeda-location.png). The hollow marker and dashed model-bound outline are reference geometry; no Andromeda stars or images were generated or inserted into Gaia. Native input is `datasets/galaxy_atlas/raw/HECATE_v1.1.csv`, SHA-256 `5fdac28e04939c815ce3ddca2307ab26546255dd7526ec34a902908e9556fa7f`. [HECATE units and methods](https://hecate.ia.forth.gr/catalog.php).

Separately, the existing **Galaxies / F5** image-selected export also omits M31: its Legacy Surveys request returned a uniform-grey image and was rejected. Its valid HECATE row remains in the raw catalogue. That image-selection issue does not explain the Gaia galactic view's 100-kpc boundary. Future work should retain catalogue geometry independently of image availability, with an explicit missing-image state.

## Recommendation

Continue the existing full-row acquisition and complete the source/AP footprint. For the next stellar display change, retain a separate population-representative native-star sample alongside centre-detail sampling, so distant sparse volumes do not dominate the apparent shape. Review distance quality and systematic limitations before interpreting a distant clump or radial spoke as Galactic structure. Keep coverage diagnostics separate and optional; preserve individual-star rendering and Gaia-only membership.

Displaying Andromeda in the same spatial scene would require an explicitly labelled catalogue reference or release-aware verified member-star distances. HECATE's galaxy-level distance should never silently replace each Gaia source's stellar measurement.

## Downloader recovery and reproducibility

Worker 1 had stopped on HTTP 416. Its saved `.part` file already had the complete official byte length; requesting a range starting at EOF was invalid. The transport now checks the official MD5 and promotes that complete file locally before any range request. Corrupt complete files still fail verification. Both workers were restarted one at a time with unchanged ownership, allocations and 20 GiB writer reserves above the **10 GiB physical minimum**. All **14 bulk transport/science tests** passed. At the final review checkpoint, **186.8 GiB** remained free. Current's registry checksum and normal startup default remained unchanged.

The native captures and immutable hard-linked cache are under `data/processed/galaxy_preview_verification/archive-structure-20261225T132214Z/`. `structure-report.json` records geometry, exact projection checks, raster witnesses and Andromeda provenance; `live-status.json` separately records growing live counts and actual worker locks. Hard-linked source bytes must never be edited.

```bash
PYTHONPATH=src ./.venv/bin/python -m unittest discover -s tests -p test_gaia_bulk.py
./.venv/bin/python scripts/review_archive_structure.py \
  --snapshot data/processed/galaxy_preview_verification/archive-structure-20261225T132214Z/pinned-cache \
  --captures data/processed/galaxy_preview_verification/archive-structure-20261225T132214Z \
  --output data/processed/galaxy_preview_verification/archive-structure-20261225T132214Z
```
