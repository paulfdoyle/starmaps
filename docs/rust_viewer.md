# Native Rust viewer and restored catalogue colours

The first standalone Rust viewer is implemented in `crates/starmaps-app`. Loading, catalogue selection, culling, camera transforms, projection, picking and UI run in Rust. Stars use a shared glow texture and one batched mesh, painted through wgpu; the actual native captures used **Metal on Apple M5 Pro**. Python is not launched by this executable. Projection currently runs on the CPU in f64; this milestone does not claim GPU compute or multi-million-star streaming.

The existing Python/Pygame launcher remains a working reference. Current is the default catalogue in **both** applications. No source measurements, acquired catalogues, normalized tables, immutable Arrow caches or registry defaults were changed.

The [shared viewer interface](viewer_ui.md) puts catalogue and projection tabs at the top, relevant controls in a resizable sidebar, and selection/on-screen counts in the footer. **Downloads & coverage** opens the joint progress grid from any mode; clicking a star opens a measurement inspector.

## Run

The optional [Galaxy preview and Rust importer](galaxy_preview.md) now display completed verified spatial strata with model-distance intervals and sampling weights. Press F4 or start with `--catalogue galaxy-preview`; Refresh updates the pinned local sample. Current remains the default, and the original source comparisons below remain available.

From the repository root:

```bash
cargo run --release --locked -p starmaps-app
```

Start on Orion with restored Hipparcos colours:

```bash
cargo run --release --locked -p starmaps-app -- --catalogue hipparcos-1997 --view sky
```

Start Gaia Sun sky with the [very-bright supplement](gaia_vbs.md), including the five previously absent Orion primaries:

```bash
cargo run --release --locked -p starmaps-app -- --catalogue gaia-dr4 --view sky
```

The VBS checkbox or `--no-vbs` restores a main-source-only comparison. Supplement positions are Gaia; added-star brightness is explicitly labelled Hipparcos Johnson V fallback. Current remains the default.

Show the full reviewed Gaia 3D core within 100 pc:

```bash
cargo run --release --locked -p starmaps-app -- --catalogue gaia-dr4 --radius 100
```

After building, `./target/release/starmaps-app` runs the native executable directly. It still needs the repository's local data. The initial Rust build downloads its pinned Cargo dependencies; normal viewing uses local files only. The existing Python app still runs with `./.venv/bin/python scripts/run_bco1.py`.

| Control | Action |
| --- | --- |
| Current / Hipparcos / Gaia; F1 / F2 / F3 | Select catalogue; macOS may require Fn |
| External / Sun sky; N | Switch views |
| H; Centre Orion | Fixed ICRS target RA 84°, Dec −2°, north up, east left |
| Left drag; arrows | Camera-relative look around a fixed origin |
| Wheel over sky; FOV slider | Sky zoom, bounded to 20°–80° |
| Radius slider; 0–9 | External radius shortcuts, matching the Python viewer |
| 4 / 9 | 100 / 1,500 pc |
| Brightness slider | Continuous illustrative glyph-size boost |
| Click star | Exact catalogue ID, native magnitude, distance availability and colour provenance |
| Esc | Close viewer |

Changing radius does not change Sun-sky membership or move the Sun observer. Source changes retain the camera and zoom, close stale information, load in a background Rust thread, and keep the previous source if verification fails. Imported IDs stay exact 64-bit integers until converted directly to text for display. Real HIP 99998 is distinct from the separately drawn Sun marker.

Rust External defaults to a **200,000-record budget**, applied after the radius cut and ranked by native apparent magnitude with numeric IDs breaking ties. This accommodates the entire reviewed 190,782-source Gaia 3D core at 100 pc. Sun sky keeps every native-band bright record ≤6.5 without a budget. Fainter Gaia sky-only rows remain in the cache on disk; the first viewer does not instantiate the entire G ≤12 sample.

The Rust world axes are ICRS. The reference wireframe is an inspection guide, not a Galactic-plane model. The Python viewer retains its Galactic world axes. Their shared north-up Orion projections agree after the appropriate coordinate conversion.

## Colour restoration

The loss came from the imported viewer adapter assigning every imported star an unknown spectrum and the same fallback palette, despite retaining the native measurements on disk. Both viewers now use the same seven-colour display policy:

- **Current:** preserve the existing legacy palette.
- **Hipparcos:** read the checksum-verified native `SpType` by exact HIP ID, with native B−V as a colour fallback. Betelgeuse's M2Ib record renders red; Rigel's B8Ia renders blue-white. The old Arrow cache remains unchanged; the native table is a verified supplemental read.
- **Gaia:** derive BP−RP from the native BP/RP magnitudes, in float64, and select an illustrative colour bin. This does not create a spectral classification or a Johnson-V conversion.
- **VBS additions:** explicitly labelled native Hipparcos spectral colour fallback, then B−V fallback. These are separate from main-source Gaia BP−RP colours.
- **Unavailable colour:** retain an explicit neutral fallback and provenance.

The Python adapter also restores Hipparcos M/G filters from actual native classifications; Gaia spectral filters and imported planet filters remain unavailable. RGB values and bin boundaries are explicit in `src/starmaps/star_colours.py` and `starmaps-core`, with cross-language checks. These are chart colours, not calibrated human-eye colour, temperatures or extinction corrections. Photometric quality, particularly for very bright and blended sources, limits physical interpretation.

## Gaia's separate very-bright product

This is a product-selection gap, not stars disappearing from Gaia as a mission. Our acquired samples come from consolidated `gaiadr4.gaia_source`. Gaia processes highly saturated bright objects separately; [ESA's very-bright-source documentation](https://gea.esac.esa.int/archive/documentation/GDR4/Data_processing/chap_vbs/sec_vbs_intro/) explains the special observing mode. The [bright-source table](https://gea.esac.esa.int/archive/documentation/GDR4/Gaia_archive/chap_datamodel/sec_dm_bright_stars/ssec_dm_bright_source_astrometry.html) is a different product.

The [Orion audit](orion_comparison.md) found Betelgeuse, Rigel, Bellatrix, Alnilam and Alnitak in that separate product, all with position-only solutions. Rust now restores them through the [verified VBS sky supplement](gaia_vbs.md). All 49 native rows / 62 fields are retained: 38 sky-only additions, ten main-source matches kept and one documented Acrux alias suppressed. The lookup's G values are Hipparcos-derived estimates, so added stars use unchanged, explicitly labelled Hipparcos Johnson V instead. No supplement distance is approved; the external core stays at 190,782. Alpha Centauri A/B are absent from the source product. The Python viewer retains its original Gaia main-source selection.

## Verification

```bash
cargo test --locked --workspace
PYTHONPATH=src SDL_VIDEODRIVER=dummy ./.venv/bin/python -m unittest discover -s tests -q
./.venv/bin/python scripts/verify_rust_viewer.py
./.venv/bin/python scripts/capture_rust_viewer.py
./.venv/bin/python scripts/verify_gaia_vbs.py
./.venv/bin/python scripts/capture_gaia_vbs.py
```

The native runtime audit compares all bright forward-hemisphere IDs, directions, native magnitudes, colour bins and missing-distance states with independent Python/Astropy references. It checks 14,574 projected sky records, with maximum coordinate difference below 6.3×10⁻⁹ pixel, plus approved external samples and 100 pc membership. Counts agree: Current 8,390 sky / 9,028 external; Hipparcos 8,870 / 20,870; Gaia 11,848 / 190,782. The native legacy reader independently performs all 51 BSC recoveries and matches the Python membership.

The original runtime/capture scripts explicitly use `--no-vbs` to preserve pure-source comparisons. The VBS verifier separately checks the 11,886-record combined sky, all 38 additions against original measurements, per-star fallback bands/colours, five restored Orion stars and zero additions to External even at infinite radius. The capture scripts open real native windows and check counts and populated colour bins; all 190,782 core records are submitted at 100 pc. Overlapping glyphs are not necessarily visually distinguishable. Captures use separate invocations and do not automate every interactive gesture.

[Runtime comparison report](../data/processed/rust_viewer_verification/report.json) · [GPU capture report](../assets/images/generated/rust-viewer/report.json) · [Hipparcos Sun sky](../assets/images/generated/rust-viewer/hipparcos-1997-sky.png) · [Gaia external](../assets/images/generated/rust-viewer/gaia-dr4-external.png).

Local load/audit timings include checksums, IO and JSON output; the displayed frame time is an interactive observation. Neither is a controlled Python-versus-Rust benchmark.

## Remaining work

This is the first native renderer, not complete feature parity with Pygame. Exoplanet / spectral filtering, the other constellation controls and highlights, absolute-magnitude mode, richer labels and metadata inspection still need porting. Faint-sky streaming, spatial indices, observer relocation and GPU projection/compute are later scaling milestones. Catalogue acquisition and normalization remain Python tools; the normalized cache importer and the running viewer are Rust.

## Named-catalogue zoom

Current, Hipparcos and Gaia external views have one visible-radius value shared by camera zoom and the selected distance range. Wheel/slider/presets all change that value; no second selection control is needed. The Sun-centred guide sphere retains its screen size during centred zoom, with native star positions unchanged. Sun sky keeps its fixed-observer FOV controls; Galaxy volume selection stays independent. The `--view-scale` option is an alias for the named external visible radius. Regression checks: 54 Rust library tests pass, and real GPU captures in `assets/images/generated/named-zoom/` show Current 54→3,441 and Hipparcos 164→16,806 stars at 10→100 pc, with the same guide footprint.
