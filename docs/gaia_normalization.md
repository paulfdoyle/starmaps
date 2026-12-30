# Gaia normalization, Rust import and catalogue selection

Implemented for the verified DR4 samples and the reviewed **190,782-source nearby 3D core**. The app still starts with its existing merged catalogue. Gaia and Hipparcos remain independent, selectable catalogue versions; acquisition and normalization do not replace either version or the active app data.

The [Gaia v2 contract](../schemas/normalized-gaia-v2.json) uses streamed, aligned records rather than extending the Hipparcos v1 in-memory importer. [Hipparcos v1](normalized_catalogue.md) remains supported unchanged. Both adapters produce versioned Arrow caches with exact identities, ICRS directions and nullable physical positions.

## Verified result

| Data preserved | Records |
| --- | ---: |
| Distinct acquired Gaia source IDs | 4,858,776 |
| Original sky sample memberships, G ≤12 | 3,052,346 |
| Original nearby sample memberships, measured parallax ≥10 mas and SNR ≥10 | 1,864,797 |
| Overlap, retained in both memberships | 58,367 |
| Sources with supplemental diagnostics | 217,866 |
| Reviewed external 3D core | **190,782** |
| Sky directions retained without approved external positions | **4,667,994** |

The cache has a sky direction and a native G measurement for every source in this acquisition. This does **not** make every source naked-eye visible: magnitude selection remains independent, and the nearby sample includes faint records. Held records keep their measured parallaxes, uncertainties, flags and photometry; they receive null physical positions rather than fake distances. More distant sky-sample records have `not_reviewed_for_3d` dispositions.

Artifacts:

- [Normalized manifest](../data/processed/candidates/gaia-normalized/gaia-dr4-v2-88a6dee42aa4/manifest.json) and [normalization checks](../data/processed/candidates/gaia-normalized/gaia-dr4-v2-88a6dee42aa4/verification.json).
- [Rust import checks](../data/processed/candidates/rust-import/gaia-dr4-v2-88a6dee42aa4/verification.json).
- [Full independent Python/Astropy comparison](../data/processed/candidates/rust-import/gaia-dr4-v2-88a6dee42aa4-python-verification.json).
- [Catalogue collection](../data/processed/catalogue_sources.json), retaining legacy, Hipparcos and Gaia separately.

## Normalize and import

Run from the repository root with the optional dependencies in `requirements-catalog.txt`. New unique candidate directories are created; existing results are not overwritten.

```bash
./.venv/bin/python scripts/normalize_catalog.py --catalog gaia-dr4 \
  --snapshot data/raw/candidates/gaia-dr4/gaia-dr4-f35366208f2e \
  --review data/processed/gaia_quality_review/gaia-dr4-f35366208f2e/analysis-v1 \
  --diagnostics data/raw/reviews/gaia-dr4/core-diagnostics-20261223

# NORMALIZED is the printed candidate. NEW_CACHE and NEW_REPORT must not exist.
cargo run --release --locked -p starmaps-catalog -- import \
  --input NORMALIZED --output NEW_CACHE

./.venv/bin/python scripts/verify_rust_import.py \
  --normalized NORMALIZED --imported NEW_CACHE --output NEW_REPORT.json
```

The original Hipparcos normalization/import commands still work. Omitting `--catalog` detects the adapter from the verified source manifest. A Gaia normalization requires its matching review and diagnostic supplement; the Hipparcos distance policy is never substituted for it.

## Preservation and verification

`records.parquet` contains one row per exact source ID, sorted numerically. Its 48 columns preserve catalogue/release/table identity, integer and decimal-text IDs, all **23 acquired fields**, all **10 additional diagnostic fields**, both sample flags, review dispositions/reason bits, distances and uncertainties. Unknown values stay typed nulls. Supplemental fields remain null for sources lacking that supplement. G, BP, RP, colour, measurement origins and winning-source identities keep their native names and units. No G-to-V conversion, flux splitting or claim of a resolved physical component is made.

`memberships.parquet` retains every original sample/partition association. The normalizer rejects duplicates within a sample and conflicting native values in the overlap, while retaining a shared source once in the union. Original acquisition/review/supplement manifests, per-partition field/table metadata, queries, source hashes and the exact reviewed core ID list accompany the data. A disk-backed union and bounded batches avoid keeping millions of Python row objects alive.

Normalization independently recomputes every nearby disposition and reason mask from the frozen native measurements and diagnostics. It checks distances, source/core membership, and both full sample counts. Parquet is compared against a separate Arrow serialization of every written batch for values, types, masks and metadata before atomic publication.

Rust validates file hashes/sizes, catalogue identity, field units/provenance, native epoch, source ordering, every original partition membership, disposition/reason bits, quality predicates and distance mathematics. It independently checks the positional correlation matrix and hashes the accepted ID set against the reviewed list. Input columns are retained in `stars.arrow`; derived ICRS directions, nullable Cartesian positions, native-band absolute G and view eligibility are appended in batches. Positions require the approved core independently of photometric brightness. Absolute G is withheld when the G-photometry flag is missing or raised.

The Python verifier compares **every normalized column for every cached row**, including original masks/types/field metadata. It independently recomputes policy membership and uses Astropy for directions, distances, positions and distance moduli. Source/core counts, exact membership hashes and original app input checksums must agree.

### Derived uncertainty precision

The earlier quality review computed an intermediate uncertainty product in float32 because Gaia's parallax-error field is float32. The cross-language check caught the small rounding difference. Native data, selected IDs and distances were unaffected. The final normalizer retains the original estimate as `review_linearized_error_pc` and computes `linearized_error_pc` in float64. Both carry pc units and survive Rust import unchanged. An earlier normalization prototype was retained for provenance but was not imported or registered; use the verified artifacts linked above.

The distance method remains the reviewed tentative-DR4-bias-corrected inverse parallax. Formal uncertainties omit uncertainty in that tentative bias, residual calibration and source modelling. The policy targets ≤1% quoted random radial precision, not certified absolute spatial accuracy. Coordinates remain **ICRS at J2017.5 TCB**; no propagation or covariance evolution occurs.

## Select and compare catalogue versions

```bash
./.venv/bin/python scripts/catalogue_sources.py list
./.venv/bin/python scripts/catalogue_sources.py inspect --catalogue gaia-dr4
./.venv/bin/python scripts/catalogue_sources.py inspect --catalogue hipparcos-1997

# Register another verified version under a NEW name; earlier entries stay intact.
./.venv/bin/python scripts/catalogue_sources.py register --catalogue NEW_VERSION_ID \
  --normalized NORMALIZED --cache NEW_CACHE --verification NEW_REPORT.json
```

Selection is explicit per call. `starmaps.catalogue_sources.iter_star_batches(name)` streams the chosen verified cache through one data-source API. Registration requires a successful independent verification report bound to that normalized manifest and cache. Duplicate names are rejected, and opening a selected cache checks its integrity. Descriptors identify the default native band and actual magnitude columns available in each cache, so a consumer can switch without treating G as V. `active_app_default` remains `legacy`. The [Pygame catalogue selector](viewer_catalogues.md) now uses this collection while retaining the legacy startup default.

| Version | Source records | Approved external records | Native epoch | Native bands |
| --- | ---: | ---: | --- | --- |
| Hipparcos ESA1997 | 118,218 | 20,870 under its SNR10 policy | J1991.25 TT | V, Hp, BT, VT |
| Gaia DR4 selections | 4,858,776 | 190,782 under the reviewed Gaia policy | J2017.5 TCB | G, BP, RP |

This supports the objective of showing how catalogues evolved without destroying earlier measurements. Counts reflect different selections and quality policies, so they are not a controlled completeness comparison. Future comparison views must expose the chosen catalogue, band, epoch and policy. Matching the same physical stars across catalogues and propagating them to a common comparison epoch remain explicit future operations; source IDs and fluxes are not silently merged.

In-app switching is implemented for both projections, with uncapped native bright-sky scenes and bounded external scenes. The Python/Pygame renderer remains the reference. The [standalone Rust viewer](rust_viewer.md) now reads the caches directly, projects in Rust and submits batched GPU stars through wgpu/Metal. See the [Python viewer guide](viewer_catalogues.md) and [native runtime verification](../data/processed/rust_viewer_verification/report.json). Neither viewer claims to render the full multi-million-row faint sky yet.

## Tests and performance

```bash
cargo test --locked --workspace
PYTHONPATH=src SDL_VIDEODRIVER=dummy ./.venv/bin/python -m unittest discover -s tests -q
```

**116 Python tests and five Rust tests passed**, alongside the full-data comparison linked above.

Small complete fixtures exercise sample overlap, sky-only records, masks, large IDs, native bands, metadata and original-versus-float64 uncertainties. Rust rejection cases rewrite valid Parquet/checksums and require rejection of changed units, distances, eligibility and source membership, without publishing an output. Source-selection tests verify explicit switching and integrity checks while the legacy default stays unchanged. Existing Hipparcos rejection tests and app/rendering tests remain enabled.

The [single local optimized import measurement](../data/processed/planning/gaia_dr4_rust_import_benchmark.json) processed all 4,858,776 records in **13.49 seconds**, including validation/checksums and Arrow writing, with **54,214,656 bytes (51.7 MiB) maximum resident memory**. It excludes compilation, Python normalization and independent verification; it is not a controlled Python comparison or a renderer benchmark.
