# Verified Gaia nearby young-tracer layer

The Rust viewer now offers **Gaia · galaxy → Gaia star layer → Nearby young tracers**. It renders actual Gaia DR4 `ap_hot` candidates as individual stars, independently of the bulk preview's spatial sampling. **Current remains the startup default.**

The complete native hot catalogue and [candidate database](gaia_young_stars.md) already existed. This work reverified them, published a lossless candidate union and added its Rust importer, profile controls, measurement inspector and rendering checks. There was no repeat bulk download or active-distance replacement.

## Run

```bash
# Normal startup remains Current:
cargo run --release --locked -p starmaps-app

# Open the new layer directly:
cargo run --release --locked -p starmaps-app -- \
  --catalogue galaxy-preview --galaxy-data young --max-stars 300000
```

In the interface, choose **Gaia · galaxy**, then **Nearby young tracers** from **Gaia star layer**. The stricter **Hotter tracers** profile starts selected. Face-on/edge-on buttons, dragging, panning and wheel zoom work normally. **Fit nearby tracers · Sun focus** frames the local sample; **Reset to Galactic centre** returns to the centre guide. Camera changes preserve star positions.

Enable **Distance uncertainty intervals**, or select a star, to see native distance percentiles. The inspector also shows temperature/extinction uncertainties, model-age intervals, classifications and flags. Illustrative colours use observed Gaia BP−RP, including reddening.

## Profiles

`--young-profile` accepts these identifiers; `--young-cache DIR` pins a verified publication.

| Profile | Sources | Meaning |
| --- | ---: | --- |
| `younger_hot_candidates` | 12,842 | Default. ESP-HS temperature minus native uncertainty >15,000 K, plus base quality criteria. Native classes: **12,595 B / 247 O**. |
| `nearby_ob_candidates` | 226,807 | Broader hot selection. Its original internal name includes **67,787 A**, 158,757 B and 263 O native classifications; the interface labels it O/B/A explicitly. |
| `parallax_snr10` | 194,653 | Broader selection with bias-corrected parallax S/N ≥10. |
| `model_age_upper_200myr` | 48,793 | Broader selection with an ordered native model-age interval and upper bound ≤200 Myr. |
| `next_best_parameters` | 41,688 | Same other quality criteria, with ESP-HS flag `1`, shown separately for comparison. |

Profiles overlap. Their union has **268,495 unique DR4 IDs**, with one glyph per selected source. No sky-cell quotas or population expansion weights apply. The normal draw budget follows profile and other explicit selection criteria; 300,000 retains every source in any current profile. Selected, drawn and on-screen counts are separate.

## Native data and uncertainties

The full acquisition contains **13,045,699 `ap_hot` rows**. The enriched parent has **1,211,183** sources with hot parameters and flags `0`/`1`. All remain in the native database, including **11,618 without usable model positions**. Those records do not receive invented XYZ or enter this rendering union.

The base policy checks best ESP-HS parameters; temperature, gravity, luminosity and stellar classification; native spectral/photometry/astrometry flags; RUWE, goodness of fit and visibility periods; corrected parallax S/N ≥5; ordered distance intervals, width and parallax consistency; extinction measurements and fit diagnostics. The exact unchanged policy is pinned in `selection.json`; see [selection details](gaia_young_stars.md#selection-and-uncertainty). It was not retuned to produce an arm-shaped map.

The intrinsic volume is **native model distance ≤5 kpc from the Sun and |z|<300 pc**. Its circular outer boundary and sharp vertical limits are selection boundaries. The edge-on plot therefore cannot measure the Galaxy's scale height.

ESP-HS flag `0` is the preferred result and `1` is next best. Other flags can include cool sources mistaken for hot stars; they remain in the full native product. [ESA ESP-HS guidance](https://gea.esac.esa.int/archive/documentation/GDR4/Data_analysis/chap_cu8par/sec_cu8par_apsis/ssec_cu8par_apsis_esphs.html).

The publication retains **all 110 selected native/derived columns**, original numeric types, nulls, units and field descriptions, including acquired uncertainty fields, percentiles and processing modes. The original source products and unselected parent remain intact. Viewer distances are native GSP-Phot posterior medians in **pc**, with native 16th/84th percentiles. Native parallax and tentative bias remain separate; the viewer makes no inverse-parallax substitution. Epoch is **J2017.5 TCB**.

Verification establishes data fidelity and reproducible selection. Temperature is a population proxy, not a confirmed individual age. Model ages remain uncertain, and formal GSP-Phot intervals omit some systematics. [ESA limitations](https://gea.esac.esa.int/archive/documentation/GDR4/Data_analysis/chap_cu8par/sec_cu8par_apsis/ssec_cu8par_apsis_gspphot.html).

## Comparison with published maps

![Actual individual stars across candidate profiles](../data/processed/gaia-young-verification/layer-20261225/profile-comparison.png)

These maps use **Sun at (0,0), x toward the Galactic centre and y toward longitude 90°**, in kpc. The viewer's centre-guide coordinates differ by an explicit −8.2-kpc x translation.

The reference is [Gaia Collaboration, Drimmel et al., Figures 12–13](https://arxiv.org/html/2206.06207v3). Figure 12 uses selected OB stars and a 200-pc Epanechnikov density estimator. Figure 13 compares local/background overdensity estimates with young clusters. Nearby arm segments are clearest within roughly 3 kpc; extinction increasingly affects distant radial features. Our release, cuts and distance inference differ, so this is a **qualitative comparison, not an exact reproduction or numerical arm-match test**.

Our measured results:

- The broad O/B/A selection retains strong radial gaps and a sharp five-kpc selection boundary. Raising parallax S/N alone leaves much of that pattern.
- The hotter O/B subset isolates localized concentrations and removes the broad A-class contribution. **7,126 of its 12,842 stars lie within 3 kpc.** This review does not certify or name those concentrations as spiral-arm segments.
- For the same hotter stars, corrected high-S/N inverse-parallax positions differ from native model positions by a median **27.5 pc**, with 90% below **115.4 pc**. This sensitivity check shares Gaia inputs and is not independent validation.
- The model-age profile changes membership substantially and remains a separate comparison.

Confirming named arm features requires numerical comparison with independently selected young-cluster/Cepheid tracers and selection-function analysis. No fitted arm curves, interpolated missing stars or synthetic star positions were added.

[Face-on/edge-on comparison](../data/processed/gaia-young-verification/layer-20261225/face-edge-individual.png) · [Rust face-on capture](../data/processed/gaia-young-verification/layer-20261225/hotter-face.png) · [Rust edge-on capture](../data/processed/gaia-young-verification/layer-20261225/hotter-edge.png).

## Verification

The [verification report](../data/processed/gaia-young-verification/layer-20261225/layer-verification.json) records:

- Complete pipeline reverification, including **7,200 file hashes**, exact parent IDs and every retained native measurement.
- Exact union membership, no duplicate IDs, all 110 columns/types/units/nulls identical to the native parent and independent Astropy coordinates.
- Rust membership equality for **all five profiles**, with no hidden sky quota or draw loss at a 300,000 budget.
- **12,842 individual glyphs** in each hotter face/edge capture and **226,807** in the broader face-on capture, all on screen.
- **192 sampled glyph positions** checked independently, with maximum error below **0.00005 logical pixels**, and visible star pixels checked in the actual GPU PNGs at those locations. Overlapping glyphs may share pixels.
- Actual normal startup on Current, unchanged protected catalogue hashes and roughly **145 GiB free**, above the **10-GiB** floor.

**12 Python tests and 44 Rust library tests passed.** The Rust run excluded the unrelated, slow whole-extragalactic-image inventory test. The complete young-star native-data and rendering checks above ran on the real datasets.

The publication adds about **107 MiB**, with a 1-GiB publication cap and 20-GiB working reserve. The full parent remains queryable through the existing `young-stars.duckdb`; this is a new view of Gaia identities, not another astronomical catalogue. Rust reads/validates the rendering publication; Python prepares and independently verifies it offline.

```bash
OUT=data/processed/gaia-young-verification/layer-20261225
./.venv/bin/python scripts/verify_gaia_young.py --output "$OUT"
./.venv/bin/python scripts/publish_gaia_young_layer.py --verification "$OUT/report.json"
cargo build --release --locked -p starmaps-app
./.venv/bin/python scripts/review_gaia_young_layer.py --capture
PYTHONPATH=src:tests ./.venv/bin/python -m unittest test_gaia_young test_gaia_young_layer -v
cargo test --locked -p starmaps-app --lib -- \
  --skip prepared_galaxies_are_not_stars_and_images_are_verified
```

Publication: `data/processed/candidates/gaia-young-layer/v1/`. Native verification evidence and selection policy are pinned by hash. Corrupt files, wrong units, duplicate IDs, unknown distances or conflicting coordinates cause loading to fail while the previous view is retained. The young layer is pinned: **Refresh now** reloads it after a verified rebuild. Existing bulk-preview automatic refresh is unchanged.
