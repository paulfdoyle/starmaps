# Orion: Current, Hipparcos and Gaia

**Rust update:** the [verified very-bright supplement](gaia_vbs.md) now restores the five missing primaries in Rust Sun sky, using Gaia positions and explicitly labelled Hipparcos Johnson V fallback. [Updated native rendering](../assets/images/generated/gaia-vbs/gaia-vbs-sky.png). The comparison below remains the original **main-source-only** audit, also available in Rust with `--no-vbs`; Python retains that selection.

The coordinate projection and the checked data transfers pass. The largest visible difference is a **coverage gap in the acquired Gaia main-source selection**: five of Orion's seven familiar outline stars are absent. They have positions in Gaia DR4's separate very-bright-star product. The viewer's colour and glyph-size choices also change the appearance, even where the measurements agree.

![Actual viewer crops with a common camera, pixel scale, zoom and brightness offset](../assets/images/generated/orion-comparison/orion-comparison.png)

These are cropped pixels from the real viewer, with names added for comparison. Orange crosses mark reference positions for unavailable primaries; they are annotations, not stars added to Gaia's scene. All panels use ICRS RA 84°, Dec −2°, north up, east left, a 60° field across the viewport's longer dimension and brightness offset +2. Source-specific colours remain visible.

## The seven familiar stars

| Star | HIP | Current V | Hipparcos V | Measured G in acquired Gaia scene |
| --- | ---: | ---: | ---: | --- |
| Betelgeuse | 27989 | 0.45 | 0.45 | Primary absent |
| Rigel | 24436 | 0.18 | 0.18 | Primary absent |
| Bellatrix | 25336 | 1.64 | 1.64 | Primary absent |
| Saiph | 27366 | 2.07 | 2.07 | 2.0561 |
| Alnitak | 26727 | 1.74 | 1.74 | Primary absent |
| Alnilam | 26311 | 1.69 | 1.69 | Primary absent |
| Mintaka | 25930 | 2.25 | 2.25 | 2.1882 |

All seven are retained in Current and Hipparcos Sun sky, irrespective of distance availability. Exact IDs identify Current / Hipparcos records. Gaia associations for Mintaka and Saiph are positional candidates near Hipparcos positions propagated to Gaia's epoch; this review does not install a permanent physical crossmatch.

The five absent primaries appear in ESA's [DR4 very-bright-star lookup](https://gea.esac.esa.int/archive/documentation/GDR4/Data_processing/chap_vbs/sec_vbs_stars/):

| Star | Separate VBS source ID | Solution | Lookup G estimate, not Gaia photometry |
| --- | ---: | --- | ---: |
| Betelgeuse | 3322962514118973952 | 2p | −0.59 |
| Rigel | 3206991559539037440 | 2p | 0.20 |
| Bellatrix | 3238018506364557312 | 2p | 1.66 |
| Alnilam | 3217590233155507840 | 2p | 1.71 |
| Alnitak | 3216549545399817728 | 2p | 1.85 |

Bounded live queries confirmed all five rows in `gaiadr4.bright_source_astrometry`, with `astrometric_params=3`: two position parameters and no parallax. They are outside the acquired `gaiadr4.gaia_source` samples. The lookup's G values are **computed from Hipparcos photometry**, as ESA explains; they must not be relabelled measured Gaia G or silently merged into a pure Gaia scene. The separate table also retains its links to regular astrometry where available. ESA describes the saturation and special observing/processing requirements in its [very-bright-source introduction](https://gea.esac.esa.int/archive/documentation/GDR4/Data_processing/chap_vbs/sec_vbs_intro/).

Unfiltered main-source cone queries, without our G ≤12 acquisition cut, found no main-source record within 2 arcseconds of those primary positions. Bellatrix and Alnilam also have linked position-only entries in `all_source_astrometry`; querying those two linked IDs returns zero rows in consolidated `gaia_source`. This is a distinction between Gaia products, rather than the viewer discarding their main-table rows. The closest downloaded source to Rigel is about 9.6 arcseconds away, with G=6.6285. It is a different source, not a dimmed Rigel; it also lies outside the viewer's G ≤6.5 sky cut. A nearest-neighbour replacement would produce a false identity and a false brightness comparison.

## Wider Orion membership

Counts below use the native sky-boundary membership and each source's native magnitude ≤6.5. They count catalogue records, including components, rather than distinct points resolvable by an unaided eye.

| Catalogue | Bright records in Orion |
| --- | ---: |
| Current, V | 196 |
| Hipparcos, V | 203 |
| Gaia acquired selections, G | 238 |

Current and Hipparcos share **193 exact HIP IDs**, with identical V magnitudes to numerical precision. Hipparcos adds ten records absent from Current: HIP 22607 (6.30), 22938 (6.42), 24960 (6.43), 25368 (6.44), 25505 (6.36), 25732 (6.49), 25976 (6.15), 26104 (6.45), 26149 (6.25) and 29509 (6.45). Current additionally retains three recovered BSC records without HIP IDs: HR 1704, HR 1880 and HR 1949. These are sky only in Current. A missing separate Hipparcos record does not establish that the light is absent from an unresolved system measurement.

For all 196 Current records, diagnostic matching at a two-arcsecond radius gives 178 positional candidates present in Gaia's bright scene, twelve candidates with G >6.5, and six with no association. The six comprise the five bright primaries plus HR 1949, Alnitak's nearby component. All associations and candidate separations are retained in [analysis.json](../data/processed/orion_comparison/analysis.json). These are not verified one-to-one physical identities: crowded fields, unresolved systems and variability need individual review. Large V–G differences among these candidates must not automatically be interpreted as stellar variability or band effects.

## Positions and epochs

Hipparcos stores ICRS positions at J1991.25 TT; Gaia uses J2017.5 TCB; Current's rounded positions are treated as approximately ICRS J2000. These are different epochs, not different coordinate-axis orientations. The [Hipparcos field definitions](https://heasarc.gsfc.nasa.gov/W3Browse/star-catalog/hipparcos.html) specify the coordinate epoch and proper-motion units.

For the seven outline stars, Current versus native Hipparcos separations are only **0.21–0.81 arcseconds**, corresponding to less than **0.005 pixel** at the captured camera setting. The records occupy essentially the same rendered positions. Rounded legacy coordinates, different epochs and differing catalogue solutions prevent a claim that the coordinates are mathematically identical or absolutely certified.

Tabit illustrates a real epoch effect. Its Hipparcos proper motion is about 463 mas/year along RA. Its Current / Hipparcos separation is 3.931 arcseconds; Current / Gaia is 8.289 arcseconds. After diagnostic Hipparcos propagation, the residual to Current at J2000 is 0.437 arcseconds and to Gaia at J2017.5 is 0.023 arcseconds. The latter is agreement between solutions, not proof of that absolute accuracy. On this display, the native Current / Gaia offset is just 0.044 pixel.

| Candidate | Hipparcos propagated to J2017.5 versus Gaia |
| --- | ---: |
| Saiph | 0.0128 arcsec |
| Mintaka | 0.0608 arcsec |
| Meissa primary | 0.0514 arcsec |
| Hatysa | 0.0403 arcsec |
| Tabit | 0.0234 arcsec |
| Eta Orionis | 0.0338 arcsec |
| Sigma Orionis | 0.0762 arcsec |

This diagnostic uses angular proper motion without inventing distance or radial velocity. It is not a full dynamical propagation and does not change the app's native-epoch data. Unresolved binaries and uncertain astrometry limit its physical interpretation. In particular, the Mintaka and Sigma Orionis Gaia records carry `unreliable_astrometry=true`; neither enters the approved 3D core.

The comparison found a navigation issue: H previously used seven bright HIP stars for Current / Hipparcos but all surviving boundary members for Gaia. Pressing H again therefore moved the camera. **Orion now has the same fixed centre (84°, −2°) in every catalogue**, including sparse external scenes. Other constellation centres still depend on loaded members.

## Brightness and colour

[Gaia's photometry](https://gea.esac.esa.int/archive/documentation/GDR4/Data_processing/chap_cu5pho/sec_cu5pho_intro/) is mean flux photometry in its G/BP/RP passbands. It is not Johnson V. Hipparcos's V field is a supplied Johnson-V estimate, distinct from its measured Hp band; neither catalogue gives an instantaneous view of a variable star. Direct V–G subtraction cannot establish real brightening or fading.

| Additional target | Current / Hipparcos V | Native Gaia G candidate |
| --- | ---: | ---: |
| Meissa | 3.39 | 3.5179 |
| Hatysa | 2.75 | 2.6902 |
| Tabit | 3.19 | 3.0817 |
| Eta Orionis | 3.35 | 3.6234 |
| Sigma Orionis | 3.77 | 3.6651 |

Multiple-system scope matters. Hipparcos flags Meissa's V as combined. Gaia's nearby components have G=3.5179 and 5.5044, separated by about 4.37 arcseconds; summing their fluxes gives a diagnostic combined G≈3.3563. That sum remains G, not V. Treating the primary's component measurement as the old combined measurement would create a misleading comparison. Current and Hipparcos may also contain both combined photometry and separate component records in some systems; their glows are not a calibrated measurement of unresolved total flux.

The renderer adds two visible effects:

- **Half-magnitude glyph buckets.** At brightness +2, Mintaka's V=2.25 maps to a 10-pixel glyph, while G=2.1882 maps to a 12-pixel glyph at 1600×1000. A small band-dependent difference crosses a bucket boundary. Saiph remains 12 pixels in all three views. These widths are chart symbols, not measured stellar diameters or calibrated flux ratios.
- **Colour palettes, now restored.** The original imported adapter used a single fallback colour. Both viewers now read native Hipparcos `SpType` (with B−V fallback) and Gaia BP−RP for illustrative colours. Betelgeuse is red again in Hipparcos. The updated figure shows those restored colours. Gaia colour bins are not spectral classifications; see the [colour policy and native Rust viewer](rust_viewer.md#colour-restoration).

No source magnitudes, spectral measurements or catalogue records were changed. The display now uses colour information already preserved in those sources.

## External-view omissions

Current retains legacy distances for all seven outline stars, though this review does not certify their accuracy. At 100 pc it shows only Bellatrix; a larger radius is needed for the others. Hipparcos approves Bellatrix at 74.52 pc (parallax SNR 13.69), while the other six have SNR between 2.67 and 5.87, below the SNR10 policy, and stay sky only.

None of the seven belongs to the reviewed Gaia nearby 3D core. Five primaries are absent from our acquired main selection. Saiph is a sky-sample source outside the nearby review, while Mintaka's astrometry is flagged unreliable. Increasing the radius or display budget cannot turn these into approved 3D positions. Their omissions follow data availability / quality policy, not projection or a placeholder distance.

## Verification and reproduction

```bash
./.venv/bin/python scripts/review_orion.py
# Data comparison without Pygame captures:
./.venv/bin/python scripts/review_orion.py --skip-render
PYTHONPATH=src SDL_VIDEODRIVER=dummy ./.venv/bin/python -m unittest discover -s tests -q
```

The review checks registered cache checksums, normalized Hipparcos file checksums and the original pipe-delimited Hipparcos rows for all twelve named targets. It compared 18 overlapping live Gaia records across 16 native fields, verified ten measurement-unit scales, and confirmed the five separate VBS position-only records. The unfiltered cone responses contain 157 records; most faint neighbours do not meet the acquired selections. Original queries, responses, retrieval metadata and checksums are pinned in [`data/raw/reviews/orion/`](../data/raw/reviews/orion/). Rerunning uses that evidence offline; it does not silently refresh the reference snapshot.

The real main-loop audit checks every bright Orion record in each source at the fixed centre, after a 15° head turn, and after wheel-equivalent zoom from 60° to 54°. Independent equatorial trigonometry computes expected screen positions without using the renderer's Galactic matrix or quaternion. Across **1,911 source/pose checks**, the maximum floating-point projection difference is **1.4×10⁻¹² pixel**. Integer raster-centre rounding stays below **0.698 pixel**. Visible glyph centres have non-background pixels, and native apparent magnitudes select the expected glyph buckets even when distance is held.

The audit also checks the fixed Sun observer, source membership and unchanged active JSON / collection hashes. Seven new fixture tests cover angular propagation, RA wrapping, candidate identity limits, projection orientation, exact large IDs, reference overflow and corruption. The full suite passes **132 tests**, including the existing Hipparcos Rust rejection fixture. [Measurement report](../data/processed/orion_comparison/analysis.json) · [rendering report](../data/processed/orion_comparison/rendering.json) · [full captures](../assets/images/generated/orion-comparison/).

Separately sourced VBS ingestion with explicit photometry provenance is now implemented for Rust; its checkbox preserves the pure-catalogue comparison. Further fidelity work includes handling combined versus component flux across neighbours and a continuous brightness mapping. The verified projection does not, by itself, make the stylized chart a complete or photometrically calibrated naked-eye simulation.
