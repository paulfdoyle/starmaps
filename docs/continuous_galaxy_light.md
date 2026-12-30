# Continuous Milky Way and readable galaxy portraits

The integrated Galaxy view renders the Milky Way as a continuous emissive 3D volume, replacing its visible point glyphs. The volume uses the existing deterministic 100,000-sample Milky Way illustration. It does not claim that every arm, thickness, brightness or bulge detail is measured. Both the Home caption and the Milky Way label explicitly identify **estimated 3D structure**. Actual radio-parallax, Cepheid and Cloud distance tracers remain separate optional scientific overlays.

The spatial worker deposits the existing model's light and colours into a 192×192×64 grid in Galactic coordinates, smooths it once, and compresses its intensity range for display. A cached 3D texture is ray-marched on the GPU with 112 samples per intersecting ray. The renderer retains the original adopted 30 kpc diameter, centre, orientation and three-dimensional thickness. Rotation changes the view through the volume, including the edge-on bulge/disc profile; it does not rotate a flat photographic billboard. The bounding rectangle limits fragment work. Camera updates change a 128-byte uniform rather than rebuilding tens of thousands of visible particle glyphs. The texture is 9 MiB on the GPU, with a matching CPU cache; temporary floating-point preparation buffers are released on the worker. Inactive managed-cache eviction releases the CPU volume. The single GPU resource remains bounded and reusable. This is display light, not calibrated galaxy photometry.

**Display → Keep galaxy images recognisable** gives small photographed galaxies a stronger portrait presentation, addressing the easier recognition of the earlier illustrated collection. The continuous boost is `1 + 7 exp(-physical_diameter_px / 40)`: at most ×8, converging towards physical size at close range. Added apparent diameter stays below 104 logical pixels. The displayed diameter increases monotonically with the physical projected diameter; it cannot invert the size ordering of two otherwise equivalent objects. Very distant subpixel objects remain unresolved and fade normally. The screen says **Galaxy portraits · small images enlarged ≤×8 · centres/distances unchanged**. Disable the option for physical image sizes. This policy changes displayed image/model extents, not catalogue coordinates, distances or grid spacing.

The image-backed galaxies retain the photographic baseline, original source colours, conservative photo-only geometry or existing constrained-disc profiles, and smooth transitions from the earlier continuity fix. The original source photograph is still available beside a selected galaxy. All prepared 503 objects, original images/catalogues, dataset isolation, reference grids, Places, Back/Home, sky/stars, spacecraft and existing Views-menu destinations remain available.

## Verification

Evidence is in `datasets/performance/continuous-galaxy-light/`:

- `home.png`, `milky-way-face-on.png`, `milky-way-edge-on.png`, `milky-way-close.png`: continuous volume and its evidence labels.
- `local-group-natural.png`, `local-group-physical-size.png`: the same native coordinate map with readable portraits enabled/disabled.
- `walkthrough.json`: sixteen actual-catalogue egui/Metal stages, including source-photo comparison, rotation, source-count preservation, slices, Home/Back and universe scale. Offscreen render/fence timings exclude native presentation.
- `native-continuity.json`: 1,800 native moving frames through Home/Local Group zoom reversals, M31 orbit/zoom and a full Milky Way orbit. The test checks volume presence as well as the existing photographic continuity checks. Native intervals include presentation, scheduling and diagnostic screenshot encoding; no timing samples are discarded.
- `verification.json`: final test, installation and data-inventory checks.

```sh
cargo test --release --locked --offline -p starmaps-app --lib
cargo test --release --locked --offline -p starmaps-app --bin starmaps-app
STARMAPS_GALAXY_HOME_EVIDENCE="$PWD/datasets/performance/continuous-galaxy-light" cargo test --release --locked --offline -p starmaps-app --bin starmaps-app integrated_home_navigation_and_slices_offscreen -- --ignored --nocapture
cargo build --release --locked --offline -p starmaps-app --bin starmaps-app
./target/release/starmaps-app --galaxy-continuity-review "$PWD/datasets/performance/continuous-galaxy-light"
```
