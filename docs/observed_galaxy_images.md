# Progressive real galaxy imagery

The full HECATE layer and the native **Galaxies → HECATE** catalogue now display registered survey images where available. HECATE and SGA detail in 3D is a **photo-coloured point volume**, using the same sampler as Andromeda. Depth and intrinsic shape are illustrative; photographs remain flat in sky views and information panels. Native catalogue coordinates, distances, errors, intervals, IDs and catalogue membership remain unchanged.

## Viewing

```sh
cargo build --release --locked --offline -p starmaps-app
./target/release/starmaps-app --catalogue galaxies --galaxies-catalogue hecate
# A newly added real observation, with native HECATE measurements:
./target/release/starmaps-app --catalogue galaxies --galaxies-catalogue hecate --inspect-id NGC0205
# Existing detailed collection with the growing HECATE image layer:
./target/release/starmaps-app --catalogue galaxies --galaxies-catalogue illustrated
# Browse every downloaded verified photograph, beyond the 503 prepared models:
./target/release/starmaps-app --catalogue galaxies --galaxies-catalogue hecate --galaxies-view images
```

**Current remains the normal startup default.** The new imagery is attached through exact HECATE PGC identities. It does not merge NED/GLADE positions or distances into HECATE, nor claim an unreviewed cross-catalogue match. The full NED and GLADE point catalogues remain selectable alternatives.

The illustrated atlas opens with catalogue-only markers hidden. HECATE and SGA observations with native or explicitly linked distances use fixed world-space point volumes, including catalogue maps, atlas overlays and photograph drill-downs. Click a shape, list row or photo to approach it; drag orbits the volume, wheel zooms, and Escape/scrolling out restores the saved atlas camera. **Reset model / R** fits an oblique view; **Observed angle** shows the Earth orientation. Unknown-distance records remain sky-only. The prepared 503 models keep their existing detail and navigation.

**All downloaded galaxy photographs** opens the paged browser, with native names, distances, source credits and 24 original photographs per page. Images and catalogue inventories refresh without resetting the camera. **Photo-coloured 3D shapes / sky images** controls the layer. **Enlarge unresolved galaxy shapes** provides a six-pixel visibility floor; disabling it restores physical scale. Catalogue positions, distances and stored dimensions remain unchanged.

The runtime sampler reuses Andromeda's continuous disc/bulge, spheroid and irregular-volume distributions, with source colours and masked light from the verified JPEG. Native T, PA and axis ratio guide the illustrative shape where available. Missing classification falls back to a neutral spheroid. This does not measure unseen structure or identify individual stars. The original photograph and all source terms stay in the information panel.

For large overviews, galaxies under **14 logical pixels** use cached eight-face 3D shapes on the GPU. They retain their world orientation, source colour and thickness; zooming in returns to the point volume. Selected galaxies retain dense detail. The 200,000-object CPU benchmark dropped from roughly 54 ms to 6.4 ms per frame; see the linked review for separate GPU measurements and setup costs.

Cache refreshes prepare geometry on one background worker. Source capture is spread across short frame-sized batches; the last complete 3D scene stays visible until its replacement is published. Rapid source arrivals are coalesced, and obsolete structural changes are cancelled.

Performance is bounded: 32 compact light samples (512 bytes) accompany each overview thumbnail, 1,536 samples accompany a full-resolution preview, and only the selected object requests 24,576 samples. The previous selection drops back to preview detail. A **240,000-sample frame budget** reserves a small baseline for visible objects before detail upgrades. At populations larger than that budget, existing catalogue markers remain available. No high-detail model is built per catalogue row. Four existing image workers prepare overview models; the existing detail worker prepares full-resolution samples. The 96-image / 256 MiB detail cache now accounts for model memory too. Original JPEGs, catalogue rows and disk datasets are unchanged.

Sky views retain registered image planes and the existing 32-pixel padded texture pages. The image browser retains up to 24 unmasked page thumbnails. Neither path rotates a photograph as a 3D galaxy surface.

See [the 3D rendering review and performance checks](galaxy_3d_shape_review.md) for scope, limits and verification commands.

## Source data and truthful limits

The image queue retains all **204,733 native HECATE identities**, once each. Of these, **503** already have prepared models and **4,837** lack a usable supplied angular size; the latter stay catalogued without an invented image footprint. The remaining **199,393** entries form the new image-acquisition queue. This is not a statement that all have usable survey coverage. Thirteen native rows without usable distances remain sky-only even if an image exists.

The initial reuse pass independently checked and reused **489 existing original survey observations**, without new network transfers. Images needing separate outreach registration or failing the new conservative coverage check retain their original prepared assets but are not silently assigned a new survey-plane registration. Downloaded images are counted separately from reused observations and catalogue rows. Consult `datasets/galaxy-images/status.json` for current counts.

New 512-pixel cutouts use [Legacy Surveys](https://www.legacysurvey.org/dr8/description/) where usable, with [CDS HiPS2FITS DSS2](https://aladin.cds.unistra.fr/hips/) fallback. Reused original survey JPEGs may have 1024 pixels. The framing uses the supplied HECATE **R1 semi-major axis in arcminutes**, a 40% framing margin and a minimum cutout field; the field is display framing, not a new size measurement. No blank area is painted in. Missing, partial, unresolved or rejected observations leave markers available.

JPEG bytes and RGB pixels are preserved unchanged. Rendering adds alpha for measured sky-background suppression and a conservative native D25 aperture. When position angle/minor axis is unknown, the aperture uses the known enclosing semi-major radius rather than inventing an ellipse orientation. This is an image display mask, not a new morphology measurement. Foreground stars/companions may remain; automatic signal/coverage checks are not expert object identification. Inspector links expose the original cutout and per-image provenance/terms. No AI image enhancement, super-resolution or synthesis is used.

Images are registered using the requested TAN projection, north/east orientation and source-service pixel conventions. Real FITS headers from **both providers** are retained in `datasets/galaxy-images/verification/`: Legacy specifies TAN pixel scale with half-integer reference pixels; HiPS2FITS uses angular field of view and integer reference pixels. These differences are accounted for, including image dimensions and JPEG/FITS vertical orientation. A flat tangent plane is a display of the measured projection; it does not supply a three-dimensional reconstruction. Native catalogue-distance coordinates remain explicitly distinct from comoving separations.

## Unattended acquisition and disk policy

`scripts/download_galaxy_images.py` stores a resumable SQLite queue under `datasets/galaxy-images/`. A serial worker promotes visible requested PGCs, then advances through larger native angular sizes. It is an ordinary downloader with no model calls. At most one request starts every two seconds; transient failures use delayed retries, and HTTP 429/503 `Retry-After` is respected. Failed image data never becomes a valid receipt. Completed image proofs recover without another request after an interrupted queue commit. A changed sealed proof creates a scientific-review blocker rather than a replacement guess.

```sh
./.venv/bin/python scripts/run_catalogue_acquisition.py status --control datasets/galaxy-images
# Start only if its supervisor/worker is not already active:
./.venv/bin/python scripts/run_catalogue_acquisition.py start --control datasets/galaxy-images
# A bounded standalone pilot (requires the same worker lock):
./.venv/bin/python scripts/download_galaxy_images.py --limit 12
```

Actual JPEGs and immutable content-addressed image files/receipts are on `/Volumes/Samsung_T5/starmaps/galaxy-images/v1/`. Original model images remain unchanged in their existing location. The queue/control metadata stays under `datasets/`. Both volumes enforce **20 GiB writer reserves**, protecting at least **10 GiB physical free** alongside the other catalogue writers. No arbitrary image-count cap limits the queue. `STOP` prevents further work; the normal supervisor also honors `CONTINUOUS_STOP` and scientific blockers. The first generation can take days at respectful service rates, and some entries will have no usable image. Viewing verified data continues independently.

`continuous-status.json` reports the supervisor/worker; `status.json`/`index.json` report new/reused images and queue outcomes. Sealed receipts retain the entire native HECATE row, native units via explicit field labels, original image URL/hash, band, field, QA statistics, credits and source terms. SHA-256 values are local integrity checks, not publisher-supplied checksums.

## Verification

```sh
PYTHONPATH=src ./.venv/bin/python -m unittest discover -s tests -p test_galaxy_images.py -v
cargo test --locked --offline -p starmaps-app --bin starmaps-app
cargo test --locked --offline -p starmaps-app --bin starmaps-app observed_pixels -- --ignored
./.venv/bin/python scripts/verify_galaxy_images.py
```

Tests cover full native queue identity/count completeness, unknown angular-size retention, unchanged image bytes/native measurements, resumed proofs without a network call, failed/corrupt observation rollback, exact decoded RGB preservation, rejected coordinate mismatches, unchanged catalogue centres, continuous illustrative model depth, edge-on orbit visibility, bounded model detail and reversible duplicate-dot suppression. Temporary test data stays under `datasets/galaxy-images/` and is removed after tests.

Additional native tests cover 257 actual verified observations beyond the former display cutoff, arrival of another sealed observation without changing existing centres, picking away from an image's centre, source-preserving approach/return (including reversal during approach), and framing an actual unknown-distance record without assigning it a 3D radius:

```sh
cargo test --locked --offline -p starmaps-app --bin starmaps-app full_atlas_draws_beyond_96 -- --ignored --nocapture
./target/release/starmaps-app --catalogue galaxies --galaxies-catalogue illustrated --inspect-id Photo:2429
./.venv/bin/python scripts/verify_galaxy_volumes.py
```

The volume verifier checks captured native values, original image hashes and source colours, then independently projects 3D light samples into the GPU capture. Reports and captures are under `datasets/galaxy-images/volume-review/`. Historical plane-only captures remain under `atlas-verification/`; their old plane verifiers apply to those historical captures and sky observations.

The independent verifier compares every sealed observation with the authoritative native row and image hash/dimensions. Captured image corners are checked against **Astropy WCS** and an independent camera projection; display-only enlargement is kept separate. Reports are in `datasets/galaxy-images/verification.json`; native GPU captures are in `assets/images/generated/galaxy-images/`.

![NGC 205 observed image at its native HECATE position](../assets/images/generated/galaxy-images/hecate-ngc205.png)
