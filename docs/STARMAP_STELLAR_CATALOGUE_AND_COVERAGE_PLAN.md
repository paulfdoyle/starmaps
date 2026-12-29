# StarMap — Stellar catalogue, positional accuracy and Milky Way coverage

**Status:** Supplementary scientific design and source verification, 29 December 2026. This document fills the standalone catalogue/coverage gap identified during the preservation audit. It does not replace the earlier dust, cosmological, Solar System, educational, UX or native Rust plans and is not a verbatim reconstruction of an unavailable earlier chat answer.

## 1. Which star catalogue should StarMap use?

Use the ESA Gaia Data Release 4 (DR4) consolidated catalogue as the primary stellar astrometry source, with complementary catalogues and a local subset appropriate to the team's native Rust renderer. DR4 was released on 2 December 2026 and uses 66 months of Gaia observations. ESA reports about 2.8 billion processed objects and about two billion high-quality entries; the full release is over 400 TB, including many data products that a visual atlas does not initially need.

| Product | Approximate size / scope | Role in StarMap |
|---|---:|---|
| Gaia DR4 gaia_source | 2 billion consolidated sources with selected high-quality astrometry and photometry | Default visual and scientific catalogue |
| DR4 all_source_astrometry | 2.8 billion entries, including low-quality or unreliable results | Optional wider research/coverage layer; never silently mix into default high-quality view |
| DR4 full astrometry, high-confidence subset | 1.835 billion, within 1.855 billion full-astrometry solutions | Candidate starting pool for 3D positioning, requiring distance/quality checks |
| DR4 position-only astrometry | 865 million additional sources; about 147 million high-confidence positions | Angular sky view only where distances or motion are unknown |
| DR4 valid radial velocities in consolidated table | About 85 million | Candidate for complete velocity work where other parameters and uncertainties are valid |

Numbers refer to different tables, subsets and selection definitions; they must not be added as independent star populations. Catalogue entries include nonstellar sources. A full astrometric solution measures sky position, parallax and proper motion (plus pseudocolour in some solutions); it does not ensure a reliable physical distance or radial velocity. Do not promise six-dimensional phase-space coordinates for every entry.

Gaia DR4 documentation and the astrometric solution paper give epoch J2017.5. Preserve source-specific epoch and coordinate frame, do not mix numerical values across releases without transforms. If supporting DR3 as a regression fixture, retain its own epoch and provenance. Per-source positional precision varies with magnitude, crowding, solution type, observing geometry and fit; surface uncertainties rather than claiming one accuracy for all sources.

Source: [DR4 documentation](https://gea.esac.esa.int/archive/documentation/GDR4/), [data products](https://gea.esac.esa.int/archive/documentation/GDR4/Data_processing/chap_cu3ast/sec_cu3ast_intro/ssec_cu3ast_intro_overview_products.html), [astrometric solution](https://arxiv.org/abs/2612.03167), [ESA release](https://www.esa.int/articles/about-us/directorates/science/gaia/gaia-unveils-two-billion-star-map-of-our-galaxy-and-beyond), [Gaia@AIP](https://gaia.aip.de/files/cms/data/gdr4/).

### Complementary catalogues

- SIMBAD (CDS) for object identity, names and aliases, bibliography and heterogeneous supplementary properties. Resolve crossmatches with epochs, uncertainties and ambiguity handling; do not treat SIMBAD as a uniform observation survey.
- Hipparcos/Tycho for bright-star coverage and legacy astrometric comparisons, subject to quality and duplicate resolution. ESA quotes 118,218 Hipparcos catalogue stars and 1,058,332 Tycho stars; the numbers are historical catalogue counts, not additional unique Gaia stars.
- Existing StarMap merged star/exoplanet datasets should remain available through source-specific adapters; do not overwrite or lose IDs during ingestion.
- NASA Exoplanet Archive, dust surveys, and detailed galaxy surveys supply linked domain-specific evidence; their coverage and measurement meaning differ from Gaia.

Sources: [SIMBAD](https://simbad.cds.unistra.fr/simbad/), [Hipparcos](https://www.esa.int/cs/missions/about-us/directorates/science/hipparcos-overview), [NASA Exoplanet Archive](https://exoplanetarchive.ipac.caltech.edu/).

## 2. Milky Way coverage — what those billions mean

NASA estimates the Milky Way contains roughly 100–400 billion stars. Comparing the rounded two-billion Gaia catalogue scale with that uncertain population gives a rough order-of-magnitude ratio:

| Assumed galaxy population | 2 billion / population | 2.8 billion / population |
|---|---:|---:|
| 100 billion | 2.0% | 2.8% |
| 200 billion (illustrative midpoint assumption) | 1.0% | 1.4% |
| 400 billion | 0.5% | 0.7% |

These ratios are illustrative, not measured completeness. Gaia's all-source count includes nonstars and unreliable entries; not all catalogue stars are in the Milky Way. The denominator is an estimated total population, not a counted catalogue. Counts do not tell us the fraction of a specific distance shell, direction, spectral class or luminosity class which is observed. ESA's older mission descriptions cite coverage of the order of one percent, consistent with the scale of these rough ratios but not an exact DR4 completeness result.

Gaia covers the sky, but coverage in three-dimensional Galactic volume is highly nonuniform. The local solar neighbourhood is much better sampled than the distant disk or obscured Galactic centre; faint low-mass stars and stars behind high extinction are harder to detect. Crowding, magnitude limits, colour, scan sampling and data quality complicate selection. A blank pixel/voxel must never imply that no star exists there. A catalogue observed from near Earth is not a complete global census and cannot directly produce a photographic view from outside the Milky Way.

Sources: [NASA galaxy size and population](https://science.nasa.gov/universe/stories/quick-reads/how-big-is-our-galaxy-the-milky-way/), [ESA DR4 stellar density image](https://www.esa.int/media/about-us/directorates/science/gaia/gaia-data-release-4-stars-per-pixel-of-milky-way), [ESA DR4 source documentation](https://gea.esac.esa.int/archive/documentation/GDR4/).

### Coverage UX

Provide independent, labelled views of observed sources, usable 3D distances, reliable motion, radial velocity, photometry, estimated dust/extinction and synthetic population models. Display counts by region, release, quality criterion and search radius. A density legend must state whether its denominator is a solid angle, physical volume or selected catalogue count; it must not claim completeness without a model and uncertainty. Unknown coverage is a hatched/masked region, not a dark void. Use an on-demand query inspector explaining why objects are excluded.

## 3. Position and motion model

Keep separate data layers:

1. Raw astrometric observables: right ascension, declination, parallax, proper motions, errors/covariance and solution type; preserve units, frame, epoch and provenance.
2. Inferred distance and its uncertainty/posterior. Positive high-S/N parallax may be used for a documented reciprocal estimate; low-S/N or negative parallaxes require an appropriate distance inference method or a missing radial coordinate. Do not discard negative parallaxes as defective observations or fabricate distances.
3. Render coordinates: for distance d and right ascension α, declination δ, heliocentric equatorial x=d cosδ cosα, y=d cosδ sinα, z=d sinδ. Explicitly apply coordinate transforms for Galactic and Galactocentric frames, chosen Sun location and axis conventions. Render-relative positions are display values, not the original measurement.
4. Motions and radial velocity: propagate only on a documented model, retaining source epoch and uncertainty; perspective acceleration, binary motion and long timescales can invalidate simple linear propagation. A source with no radial velocity is not assigned zero velocity.
5. Derived/synthetic modelled stars: segregate generated populations, use independent IDs and a persistent modelled flag; never merge synthetic records into observed-catalogue statistics.

### Proposed record contract (not a confirmed DR4 database schema)

| Group | Fields to preserve |
|---|---|
| Key | catalogue, release, source_id stored losslessly (64-bit or string in interfaces), crossmatch IDs and method |
| Observed | RA/Dec, parallax, proper motion components, radial velocity when valid, photometry, solution flags, epoch/frame, measurement uncertainty and correlations |
| Inferred | distance estimator, value, bounds/posterior summary, prior/version, coordinate transform |
| Class/quality | stellar/nonstellar or unknown classification, crowding and quality metrics, selection flags, duplicate/multiple-source context |
| Provenance | source archive/table, query/version/checksum, timestamps, licences/credits, processing/software version |
| Render | spatial partition/LOD, apparent display brightness, model flag and render origin; no loss of raw values |

Confirm exact DR4 field names, types and units from archive metadata and documentation rather than assuming DR3 columns are identical. Avoid converting Gaia source IDs to floating-point or JavaScript number during any future web migration.

## 4. Local Rust ingestion and scalable data organisation

The production workflow is native Rust on the local workstation. Do not download the full 400+ TB release for a first implementation. Start with a science-verifiable catalogue fixture and a spatially/photometrically selected pilot, then scale deliberately.

1. Query the official Gaia archive or mirror using documented TAP/ADQL and bulk access workflows. Specify release, projection, spatial footprint, quality selection and units; save the exact query and metadata.
2. Store canonical selected columns in immutable partitioned local files, with version/index metadata and source/checksum manifest. Preserve raw and derived fields separately. Use an efficient typed, columnar or binary representation after measuring ingestion and I/O in the existing Rust workflow.
3. Partition angular sky products with an appropriate hierarchical sky index and 3D reliable-distance objects into spatial cells or octree-like chunks. Position-only objects remain in a separate angular index. Never assign them an arbitrary spherical shell as a scientific distance.
4. Use magnitude/distance/quality filters, per-cell counts, LOD and streaming; GPU buffers only hold required draw subsets, with double-precision scientific values and local render-relative coordinates.
5. Keep original high-precision data available to research mode; any compressed or quantised renderer is validated against tolerances. Include source lookup, not just draw positions.
6. Crossmatch complementary catalogues by verified identifiers or documented positional/probabilistic method. Preserve alternatives and provenance. Do not force unique matches.
7. Benchmark on the actual local machine: load latency, I/O, RAM, VRAM, frame time, picking, cache and numerical error. Expand data only after benchmarks.

### Storage scale — planning illustration, not measured release size

For a compact selected local representation of 48 or 96 bytes per source (exclusive of indices, covariance extensions, metadata, compression, file overhead, temporary processing and GPU duplication):

| Sources | 48 bytes/source | 96 bytes/source |
|---:|---:|---:|
| 1 million | 48 MB | 96 MB |
| 10 million | 480 MB | 960 MB |
| 100 million | 4.8 GB | 9.6 GB |
| 2 billion | 96 GB | 192 GB |

All figures use decimal units. These are arithmetic estimates; actual required scientific columns, reliable distance distributions, chunk compression and storage overhead must be measured. A complete raw or epoch-observation archive cannot be equated to an atlas-optimised subset.

## 5. Integrating interstellar dust

Implement the [full dust integration plan](STARMAP_DUST_INTEGRATION_PLAN.md) as a separate domain layer sharing spatial transforms, provenance and coverage masks. The earlier project discussion proposed Edenhofer local 3D, DECaPS deep Galactic-plane, Bayestar19, Wang all-sky and Planck integrated dust. Use the original scientific plan for detailed descriptions and source references. Distinguish total line-of-sight 2D reddening, 3D differential/extinction volume, uncertain inference and a photometric correction. A 2D integrated dust map is not a 3D distribution. Render forward extinction along the ray only using the appropriate calibrated quantity and wavelength; no double correction. Use dust-aware selection in comparisons of observed and synthetic stars. Keep cross-survey calibration, distance range, extinction convention, missing regions and uncertainty explicit.

## 6. Integration across scales and learning

Follow the [cosmological mapping plan](STARMAP_COSMOLOGICAL_MAPPING_PLAN.md) and [solar system plan](STARMAP_SOLAR_SYSTEM_AND_EDUCATION_PLAN.md) for appropriate coordinate/time distinctions. Separate the solar system ephemeris, stellar catalogue epoch and extragalactic lookback time; not one continuous physical Cartesian time slider. The BCO show can transition between them with scale and data status labels.

Link existing lesson plans: Junior Cycle scale/solar neighbourhood, Leaving Certificate parallax and light, university Gaia astrometry and dust attenuation, adult Cork-to-cosmos journey. Use real quality-filtered fixtures for evidence tasks and separately labelled simplified models for inquiry. Show uncertainty, incompleteness and the difference between observation and visualisation.

## 7. Validated scientific imagery and concept assets

- [Gaia DR4 stellar density map](https://www.esa.int/media/about-us/directorates/science/gaia/gaia-data-release-4-stars-per-pixel-of-milky-way): all-sky observed source-density illustration. ESA reports 2,000,033,276 stars in the published map. Credit ESA/Gaia/DPAC; acknowledgements Sandro Moreira, Andre Moitinho; CC BY-SA 3.0 IGO or ESA Standard Licence as stated on source page.
- [Gaia DR4 full-colour Hammer projection](https://www.esa.int/media/about-us/directorates/science/gaia/the-milky-way-in-full-colour-from-gaia-s-data-release-4-hammer-projection): composite all-sky observed light, including obscuration. The page lists credit ESA/Gaia/DPAC and acknowledgements Sandro Moreira, Andre Moitinho, GAVS. Same licence options.
- [ESA DR4 face-on galaxy visualisation](https://photolibrary.esa.int/asset/?uuid=41f2b17c-5299-521d-965e-0b609bb50000): reconstruction/visual model informed by data, not direct external photograph; see original page for licence and full credits.
- [Prototype artwork](ui-prototype/assets/README.md): AI-generated illustration, not calibrated observational data. Preserve it for UX reference separately from real science products.

Scientific image references are links; no external scientific image files were copied during this audit. Consult original source page for download, permitted use, processing and attribution before bundling.

## 8. Acceptance criteria

- The local native application can identify its catalogue release, selection, frame, epoch and source for each inspectable object.
- A validated reference sample reproduces coordinate conversions, distance choices, and epoch transformations within stated error tolerances.
- Objects without credible distances stay in an angular view; no missing data rendered as known distances.
- Coverage and density labels distinguish observed samples, incompleteness, dust and synthetic population models.
- Counts and storage benchmarks are reproducible from the exact selected dataset manifest; no false all-Milky-Way census claim.
- Scientific data remain accessible and traceable independently of the GPU display.
- All existing detailed project documents remain unchanged; this plan is an additive technical companion.

See also the [preservation and source index](archive/STARMAP_PRESERVATION_INDEX.md), [native Rust direction](STARMAP_NATIVE_RUST_DEVELOPMENT_PLAN.md), [education lesson library](STARMAP_LESSON_LIBRARY.md), and [UX specification](STARMAP_UX_UI_DESIGN_SPECIFICATION.md).
