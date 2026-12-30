# StarMap — Cosmological Mapping Plan

**Status:** Proposed architecture and research roadmap  
**Companion documents:** [Programme roadmap](STARMAP_PROGRAMME_ROADMAP.md) · [Interstellar Dust Integration Plan](STARMAP_DUST_INTEGRATION_PLAN.md) · [Solar System, Space Exploration and Education](STARMAP_SOLAR_SYSTEM_AND_EDUCATION_PLAN.md)  

**Local implementation update (2026-12-29):** HECATE/NED-LVS/GLADE+ positions,
linked SGA imagery, integrated navigation, nearby regions, dataset controls,
spatial LOD and bounded caches already exist. HECATE radial velocities and the
CF4gp reconstructed velocity field also exist; the CF4 individual-distance
catalogue is a different product. Common cosmological distances, native
controlled catalogue comparison, evidence export and validated density/group
products are not complete. The owner-selected next work is the
[galaxy science delivery plan](STARMAP_GALAXY_SCIENCE_DELIVERY_PLAN.md), grounded
in the [current app review](STARMAP_CURRENT_APP_REVIEW.md). The phases below are
long-term scope, not instructions to reimplement the existing map or immediately
download another large survey.
**Catalogue reference date:** December 2026

**Experience hierarchy:** follow the [visual exploration and learning plan](STARMAP_EXPERIENCE_DELIVERY_PLAN.md).
Lead with the scene, reveal short explanations in context, and put quantitative
source/quality/export controls behind an explicit request. The detailed domain
requirements below remain intact; they are not a default-screen control list.

## 1. Objective

Extend StarMap from a three-dimensional stellar map into a scientifically grounded, navigable atlas of the observable universe. Retain the existing stellar and interstellar-medium workstreams while introducing galaxies, groups, clusters, cosmic filaments and voids.

The system should distinguish observed objects, scientifically inferred properties, statistically generated populations and unknown regions. The ultimate ambition is seamless navigation across scales, not a claim that every galaxy or star has been observed.

## 2. Spatial hierarchy

| Scale | Representation |
|---|---|
| Planetary surface and missions | Terrain, rover traverses, landing sites and spacecraft histories |
| Planetary systems | Individual planets, stars and orbits |
| Stellar neighbourhood | Individual stars, dust volumes and nearby clouds |
| Milky Way | Stellar populations, spiral structures and interstellar medium |
| Local Group | Individual galaxies, satellites and their relationships |
| Extragalactic space | Galaxies, groups, clusters and superclusters |
| Cosmological scale | Galaxy density, filaments, voids and the cosmic web |

Each level should use the most appropriate scientific datasets and coordinate conventions. A shared navigation and rendering layer should allow transitions between these levels.

## 3. Scientific data sources

| Catalogue | Approximate size | Role |
|---|---:|---|
| Gaia DR4 | 2 billion main-catalogue sources | Stellar astrometry within the Milky Way and nearby resolved populations |
| Cosmicflows-4 individual distances | Approximately 55,900 catalogue entries; pin the exact acquired release/count | Independent-distance evidence; separate from the already integrated grouped velocity-field reconstruction |
| NED Local Volume Sample | 2 million objects | Curated positions and distances out to 1,000 Mpc |
| GLADE+ | 22.5 million galaxies | Broad composite galaxy coverage, plus approximately 750,000 quasars |
| DESI DR1 | 13 million galaxies | Spectroscopic redshifts; also around 1.55 million quasars |
| DESI Legacy Imaging photometric-redshift catalogue | 180 million sources | Wider coverage with estimated redshifts and uncertainties |
| Euclid DR1-Foundation | Over 900 million galaxies | Deep optical and near-infrared imaging, morphology and redshift products |
| IllustrisTNG | Simulation datasets | Statistical models of galaxies, gas, dark matter and cosmic structure |

The Euclid DR1-Foundation release of 12 November 2026 covers approximately 1,900 square degrees (4.6% of the entire sky; about 14% of its planned survey footprint). Its total release volume is approximately 1.7 PB, including imaging and other products. Downloading the entire release is not necessary for StarMap. Not all galaxy detections have reliable spectroscopic redshifts.

Check product availability against the pinned release rather than the survey
name alone. ESA's [Foundation explanatory supplement](https://euclid.esac.esa.int/dr/dr1/expsup/)
separates released images/catalogues/redshifts from later precision shape,
selection-function and cluster products. The existing app's retained Gaia
projection is likewise not interchangeable with every native product or a
blanket quality selection from the full release.

These catalogues overlap: their object counts must not be added together as if all sources were unique. Sky coverage, distance completeness, classification quality and selection bias differ between surveys.

### Data access and scientific references

- [ESA Gaia Archive](https://gea.esac.esa.int/archive/)
- [Cosmicflows-4 / Extragalactic Distance Database](https://edd.ifa.hawaii.edu/)
- [Cosmicflows-4 research paper](https://doi.org/10.3847/1538-4357/ac94d8)
- [NASA/IPAC Extragalactic Database](https://ned.ipac.caltech.edu/)
- [NED Local Volume Sample](https://vo.ned.ipac.caltech.edu/NED%3A%3ALVS/)
- [GLADE+ download and documentation](https://glade.elte.hu/)
- [DESI DR1 data and statistics](https://data.desi.lbl.gov/doc/releases/dr1/)
- [DESI Legacy Imaging photometric-redshift catalogue paper](https://arxiv.org/abs/2412.02390)
- [ESA Euclid DR1-Foundation release](https://www.esa.int/articles/about-us/directorates/science/euclid/euclid-lays-the-foundation-for-its-best-ever-3d-map-of-the-universe)
- [Euclid DR1-Foundation technical documentation](https://euclid.esac.esa.int/dr/dr1/expsup/)
- [IllustrisTNG public simulation data](https://www.tng-project.org/data/)
- [Astropy cosmology distance conversions](https://docs.astropy.org/en/stable/api/astropy.cosmology.units.redshift_distance.html)

## 4. Scientific data architecture

Maintain separate but interoperable layers:

- Observed stars and planetary systems.
- Interstellar dust and gas.
- Observed galaxies, quasars and galaxy groups.
- Galaxy clusters, superclusters and large-scale density fields.
- Inferred intergalactic gas and dark matter distributions.
- Statistically generated stellar and galaxy populations.

Preserve the source measurements independently of derived coordinates and rendering assets. Store catalogue name, release version, source identifier, selection criteria, quality flags, units and licensing information. Cross-match duplicate sources across catalogues and retain the original identifiers and measurement provenance. Do not equate missing data with empty space.

## 5. Galaxy data model

Each galaxy record should support the following where available:

| Field | Purpose |
|---|---|
| Canonical identifier and aliases | Cross-catalogue identification |
| Right ascension and declination | Observed angular position |
| Redshift and uncertainty | Spectroscopic or photometric measurement |
| Redshift reference frame | Consistent interpretation of velocities and distances |
| Redshift-independent distance | Preferred for reliable nearby measurements |
| Comoving distance | Cosmological spatial mapping |
| Luminosity distance | Flux and luminosity calculations |
| Angular diameter distance | Apparent size and morphology |
| Lookback time | Epoch of observed emission |
| Morphology and orientation | Galaxy rendering and classification |
| Stellar mass and luminosity | Estimated physical properties |
| Group or cluster identifier | Large-scale relationships |
| Measurement uncertainties | Scientific quality and confidence |
| Provenance and classification | Observed, inferred, synthetic or unknown |

Use Astropy to transform sky coordinates and compute cosmological distances. Version the chosen cosmology and its parameters so all derived quantities can be reproduced. Retain uncertainty distributions where available.

Use redshift-independent distances where appropriate for nearby galaxies because peculiar velocities can dominate the local redshift. For distant galaxies, calculate distances using a consistent cosmological model rather than treating redshift as a simple linear distance.

## 6. Space and time

The observed universe is a past-light-cone view: distant galaxies are observed at earlier cosmic epochs. Their measured properties do not describe a single simultaneous snapshot of the universe.

StarMap should ultimately support two distinct modes:

1. **Observed universe:** Positions and properties derived from observations of our past light cone, with lookback time available for each object.
2. **Modelled universe:** A reconstructed or simulated representation at a chosen cosmological epoch, explicitly labelled as model-dependent.

Comoving, luminosity and angular diameter distances must not be used interchangeably. Arbitrary observer navigation within a reconstructed volume should not be presented as a directly measured view from that location. Galaxy evolution and inaccessible regions must remain explicitly uncertain.

## 7. Rendering and spatial storage

Develop a hierarchical level-of-detail system:

| Viewing scale | Rendered representation |
|---|---|
| Planetary system | Individual bodies and stars |
| Stellar neighbourhood | Stellar point clouds and dust volumes |
| Within a galaxy | Resolved stars where available; modelled stellar density elsewhere |
| Galaxy group | Individual galaxy models or sprites |
| Supercluster | Galaxy point clouds and cluster aggregates |
| Observable universe | Multiresolution density fields and cosmic web |

Use spatial partitioning, view-frustum culling, asynchronous streaming and GPU rendering. Investigate HEALPix for angular data, Parquet for tabular data and octrees or tiled volumetric structures for three-dimensional navigation. Use coordinate rebasing, hierarchical local origins and sufficient numeric precision to prevent rendering errors across astronomical scales.

Galaxies can be rendered progressively using measured morphology, size, orientation and photometry when available. Modelled internal stars and dust must remain distinguishable from measured structures. Do not interpret projected cosmic web density or simulated dark matter as directly observed matter.

### Illustrative storage estimates

Assuming a compact fixed-width record of 64 bytes per galaxy:

| Galaxy count | Raw storage |
|---:|---:|
| 10 million | 0.64 GB |
| 100 million | 6.4 GB |
| 1 billion | 64 GB |
| 10 billion | 640 GB |

These are decimal GB estimates, not measured dataset sizes. Indexes, uncertainties, metadata, images, multiple catalogue measurements, residency in GPU memory and processed assets will add overhead. Real storage and rendering performance should be benchmarked.

Keep large scientific datasets and generated assets outside normal Git history; commit ingestion code, schemas, documentation, source manifests and small test fixtures instead.

## 8. Development roadmap

### Phase 1 — Local galaxy proof of concept

- Ingest Cosmicflows-4.
- Implement galaxy coordinates and distance provenance.
- Display nearby galaxies, the Local Group and larger local structures.
- Demonstrate a continuous transition from the existing Milky Way view to extragalactic space.

### Phase 2 — Catalogue expansion

- Add NED-LVS and GLADE+.
- Cross-match identifiers and positions.
- Preserve distance uncertainty and implement quality-based filtering.
- Validate coverage and catalogue overlap.

### Phase 3 — Spectroscopic universe

- Integrate DESI DR1 spectroscopic redshifts.
- Implement versioned cosmological distances and lookback times.
- Visualise the cosmic web using observed galaxy positions.
- Preserve survey footprints and selection effects.

### Phase 4 — Deep galaxy surveys

- Evaluate the Legacy Imaging photometric-redshift catalogue and Euclid DR1-Foundation.
- Import selected galaxy catalogue columns rather than bulk imaging data.
- Integrate morphology, photometric redshift uncertainties and progressive streaming.
- Compare spectroscopic and photometric-based structures.

### Phase 5 — Large-scale structure

- Add galaxy groups, clusters, superclusters, voids and density fields.
- Evaluate IllustrisTNG for model-based structures and physics.
- Introduce inferred gas and dark matter layers where scientific data supports them.

### Phase 6 — Cosmological time navigation

- Implement explicit observed-light-cone and modelled-epoch viewing modes.
- Add lookback-time filtering and model-dependent evolutionary representations.
- Record assumptions and avoid presenting simulated evolution as measured history.

### Phase 7 — Unified multiscale StarMap

- Integrate the Solar System/mission, stellar, interstellar-medium and cosmological workstreams via shared scene and scientific services.
- Support navigation between planetary, stellar, Galactic and cosmological scales.
- Add modelled populations to incomplete regions where appropriate.
- Benchmark memory, storage, rendering and streaming performance.

## 9. Scientific validation

- Compare positions and distances against independent catalogues.
- Validate redshift-distance transformations against Astropy.
- Check nearby galaxy distances, coordinate alignment and unit conversions.
- Quantify catalogue overlaps and duplicate rates.
- Preserve survey masks and distinguish unobserved areas from real cosmic voids.
- Represent uncertainty in galaxy positions, particularly along the line of sight.
- Compare density maps with published large-scale structure results.
- Review data licensing and attribution before redistribution.

## 10. Initial acceptance criteria

A first demonstrator should:

- Import the Cosmicflows-4 catalogue with retained source identifiers and distance uncertainties.
- Display known nearby galaxies in the same navigable environment as the existing Milky Way.
- Allow users to select a galaxy and inspect its identity, position, distance and provenance.
- Demonstrate stable cross-scale camera navigation and coordinate precision.
- Clearly label inferred or synthetic representations.
- Document catalogue coverage, coordinate conventions and repeatable ingestion steps.
- Record measured performance on the development hardware.

## 11. Relationship to existing StarMap work

Maintain four scientific domains: Solar System and spacecraft exploration, stellar mapping, interstellar medium, and extragalactic/cosmological mapping. A shared education and scientific experimentation layer spans all domains. Share scientific provenance, navigation and rendering infrastructure while allowing scale-specific mathematical conventions. The dust and Solar System integration plans remain separate companion documents.

This is a proposed roadmap, not a commitment to particular storage or rendering technologies. Evaluate it against the current StarMap implementation before implementation.

## 12. Education and cosmological experiments

Use the shared lesson and experiment architecture described in the [Solar System and Education plan](STARMAP_SOLAR_SYSTEM_AND_EDUCATION_PLAN.md).

| Audience | Learning modules |
|---|---|
| Junior Cycle Science | Celestial hierarchy, scale and evidence-based models of the universe's origin (Earth and Space outcomes 1–2) |
| Leaving Certificate and Transition Year | Spectra, light travel, scientific notation, distance scales, evidence and uncertainty in astronomy |
| General adult education | Guided tours of the Local Group, galaxies, the cosmic web, expansion, dark matter and dark energy with optional mathematical depth |
| Undergraduate astronomy and physics | Real galaxy redshift-distance analysis, expansion, lookback time, cosmological distance measures and observational selection |
| Advanced university and scientific investigation | Catalogue cross-matching, survey masks, distance uncertainty, statistical inference, simulations, comparisons of cosmological models |

Proposed labs: compare redshift-independent nearby distances with redshift-derived distances; fit a simple local Hubble relation and discuss peculiar velocities and uncertainty; compare comoving, luminosity and angular-diameter distance versus redshift under a versioned cosmology; visualise the past light cone; investigate how survey footprint changes apparent cosmic structures. Use real measurements and label all model-dependent transformations. Never imply that the Big Bang occurred at a point within pre-existing space, or that a simulated cosmic web is an exact map of the real universe.

Export versioned input subsets, model parameters, equations, data and plots for reproducible university work. Offer conceptual, quantitative and advanced explanation levels. Maintain scientific accessibility and teacher review where aligned to school outcomes; the cosmological layer is not intended only for school learners.

## 13. Detailed learning and exhibition links

The [lesson library](STARMAP_LESSON_LIBRARY.md) includes JC-01 (Our address in the universe), JC-05 (How do we know the universe is expanding?), U-04 (Map galaxies and estimate expansion) and AD-02 (From Cork to the cosmic web). The [BCO exhibition plan](STARMAP_BCO_EXHIBITION_PLAN.md) proposes a whole-universe journey and cue for its existing guided-show format. Use cached, scientifically validated galaxy samples or an explicitly labelled illustrative model; do not make a public demonstration contingent on full survey ingestion. The [UX/UI design](STARMAP_UX_UI_DESIGN_SPECIFICATION.md) defines multiscale navigation, reference time/scale, uncertainty, source status and accessible alternatives.
