# StarMap — Galactic Dust and Stellar Mapping

**Related:** [Programme roadmap](STARMAP_PROGRAMME_ROADMAP.md) · [Solar System, Space Exploration and Education](STARMAP_SOLAR_SYSTEM_AND_EDUCATION_PLAN.md) · [Cosmological mapping](STARMAP_COSMOLOGICAL_MAPPING_PLAN.md)

**Current implementation / sequencing (2026-12-29):** a registered scientific
3D interstellar extinction volume and calibrated attenuation are not present in
the reviewed native pipeline. Observed sky dust lanes and simulated Mars dust
are different capabilities. Reuse the current Rust renderer/cache publication
patterns for a later bounded pilot; do not begin a new frontend or bulk survey
download. The owner has prioritised
[galaxy science and exploration](STARMAP_GALAXY_SCIENCE_DELIVERY_PLAN.md) first;
see the [current app review](STARMAP_CURRENT_APP_REVIEW.md).

**Experience hierarchy:** follow the [visual exploration and learning plan](STARMAP_EXPERIENCE_DELIVERY_PLAN.md).
Lead with the scene, reveal short explanations in context, and put quantitative
source/quality/export controls behind an explicit request. The detailed domain
requirements below remain intact; they are not a default-screen control list.

## 1. Objective

Extend StarMap to incorporate scientifically derived three-dimensional maps of interstellar dust alongside its existing stellar database.

The objective is to create an accurate, navigable representation of the Milky Way, including stellar populations, dust clouds, molecular complexes, cavities and Galactic structures.

The system should distinguish between directly observed, scientifically inferred and procedurally generated information.

## 2. Scientific Data Sources

| Dataset | Purpose | Coverage |
|---|---|---|
| Gaia DR4 | Stellar positions, motion and properties | Pin the retained release/products and quality selection from verified manifests; a source-row total does not imply uniformly high quality or usable 3D distance |
| Edenhofer 3D Dust Map | High-resolution local dust structures | Main map extends from about 69 pc (225 light-years) to 1.25 kpc (4,077 light-years); an extended version reaches 2 kpc (6,523 light-years). |
| DECaPS 3D Dust Map | Deep Galactic dust structures | Up to 32,600 light-years in surveyed regions |
| Bayestar19 | Complementary dust coverage | Approximately 75% of the sky |
| Wang 2025 | General 3D extinction coverage | All-sky angular coverage; distance limits and reliability must be evaluated |
| Planck | Integrated dust emission | Entire sky; no individual dust distances |
| Galaxia / Besançon | Statistical stellar populations | Galactic-scale modelling |

### Data access

- [Official Gaia Archive](https://gea.esac.esa.int/archive/)
- [Gaia DR4 documentation](https://gea.esac.esa.int/archive/documentation/GDR4/)
- [Edenhofer dataset](https://zenodo.org/records/10658339)
- [DECaPS 3D dust dataset](https://doi.org/10.7910/DVN/J9JCKO)
- [DECaPS research paper](https://arxiv.org/abs/2503.02657)
- [Dustmaps Python library](https://github.com/gregreen/dustmaps)
- [Wang 2025 data and Python package](https://github.com/Grapeknight/dustmaps3d)

## 3. Proposed Architecture

Establish independent but interoperable data layers:

- **Stellar layer:** Individual observed stars and associated properties.
- **Dust layer:** Three-dimensional extinction distribution.
- **Gas layer:** Future integration of atomic, molecular and ionised gas.
- **Galactic structure layer:** Spiral arms, stellar clusters and Galactic morphology.
- **Synthetic population layer:** Statistically generated stars in regions without sufficient observational data.

All layers should declare their native coordinate reference system and use validated transformations into shared scene frames. Support independent updates and preserve units, epochs and uncertainty.

## 4. Data Processing

Develop an ingestion and transformation pipeline to:

1. Download and catalogue the original scientific datasets.
2. Convert source coordinates to the StarMap spatial reference system.
3. Standardise distance and extinction units.
4. Convert cumulative extinction measurements into differential extinction where appropriate.
5. Preserve measurement uncertainties and data provenance.
6. Reconcile overlapping datasets without double-counting dust.
7. Generate spatially partitioned, multiresolution data structures for efficient access.

The original scientific datasets should remain unchanged, with processed data stored separately.

## 5. Spatial Storage

Investigate the suitability of:

- Sparse voxel octrees.
- Multiresolution volumetric grids.
- Compressed 3D textures.
- Zarr or OpenVDB for volumetric data storage.
- HEALPix for angular data partitioning.

Each spatial cell should ideally contain:

- Spatial coordinates.
- Differential extinction.
- Measurement uncertainty.
- Source dataset reference.
- Effective spatial resolution.
- Data quality classification.

Unknown regions must not automatically be interpreted as containing no dust.

## 6. Rendering and Physical Modelling

Implement a GPU-based volumetric rendering system capable of:

- Visualising dust clouds from arbitrary observer positions.
- Calculating stellar extinction along a viewing path.
- Adjusting apparent stellar brightness and colour.
- Rendering large-scale clouds and smaller local structures.
- Switching between scientific and enhanced visualisation modes.
- Dynamically adjusting resolution based on observer distance.

Initial development should focus on physically consistent extinction. Scattering, illumination, infrared emission and nebula colour modelling can be introduced subsequently.

Extinction maps primarily describe attenuation of light rather than physical dust mass density. Any conversion to mass density, scattering or emission requires additional assumptions and should be documented.

## 7. Development Roadmap

### Phase 1 — Proof of Concept

- Integrate the Edenhofer dataset.
- Generate a reduced-resolution 3D dust volume.
- Align it with existing StarMap stellar coordinates.
- Demonstrate navigation through nearby interstellar structures.
- Implement dust visibility controls.

### Phase 2 — Physical Extinction

- Implement optical-depth calculations.
- Apply dust extinction to stellar rendering.
- Compare simulated views from Earth with astronomical observations.
- Ensure extinction is not applied twice to stars with already-reddened photometry.

### Phase 3 — Galactic Expansion

- Integrate DECaPS and Bayestar19.
- Develop dataset overlap and priority rules.
- Introduce multiresolution streaming.
- Expand coverage towards the Galactic centre and spiral arms.

### Phase 4 — Scientific Validation

- Compare reconstructed structures with published scientific maps.
- Validate extinction against independent stellar observations.
- Implement uncertainty visualisation.
- Document dataset limitations and coordinate transformations.

### Phase 5 — Full Galactic Environment

- Integrate molecular and atomic gas surveys.
- Represent known nebulae and star-forming regions.
- Introduce statistically modelled stellar populations.
- Develop physically informed lighting and scattering.
- Support navigation throughout the Galaxy, while distinguishing observed and modelled regions.

## 8. Scientific Integrity

Every data element should be classified as:

- **Observed:** Directly derived from measurements.
- **Inferred:** Reconstructed through scientific analysis.
- **Synthetic:** Generated using statistical or physical models.
- **Unknown:** Insufficient information to determine a reliable value.

This distinction should be maintained at the data level and optionally exposed through the user interface.

## 9. Initial Project Deliverable

A navigable three-dimensional representation of the solar neighbourhood, combining existing StarMap stellar data with observationally constrained interstellar dust structures.

The prototype should demonstrate accurate coordinate alignment, volumetric rendering, basic stellar extinction, acceptable interactive performance and a scalable architecture for subsequent Galactic expansion.

The longer-term ambition is to develop StarMap from a stellar mapping platform into a scientifically informed, navigable model of the Milky Way.

## 10. Recommended Starting Point

Use the Edenhofer Cartesian XYZ dataset (approximately 15.7 GB before processing) as the initial test dataset. It provides detailed local structures without requiring the complexity of whole-Galaxy coverage immediately.

Evaluate the proposed architecture and storage technologies against the existing StarMap implementation before committing to them. Review data licensing and attribution requirements before redistributing any scientific datasets.


## 11. Education and scientific investigation

The dust workstream contributes to StarMap's shared education and experiment architecture rather than implementing a separate teaching interface.

| Audience | Module |
|---|---|
| Junior Cycle and general adult | Why stars appear dimmer, why dark clouds obscure the sky, and how infrared observations reveal otherwise hidden regions |
| Leaving Certificate | Light intensity, wavelength-dependent absorption, inverse-square behaviour versus attenuation, graphing and uncertainty |
| University | Extinction laws, optical depth, distance-dependent extinction, map resolution and selection effects, comparison to surveyed stellar photometry |
| Advanced scientific | Quantify survey biases, compare competing extinction models and propagate distance/measurement uncertainty |

A quantitative lab should compare apparent flux before and after integrated extinction along a defined line of sight. For extinction A in magnitudes, F_observed/F_intrinsic = 10^(-0.4 A). Use consistent bandpasses and distinguish intrinsic luminosity, geometric dilution, observed photometry and extinction. If A is already included in observed photometry, do not apply it again. Map gaps or radial limits, including the Edenhofer inner boundary, must not be interpreted as physical dust-free volumes.

For Gaia DR4, preserve the J2017.5 astrometric reference epoch, standard errors and relevant quality information. Avoid blindly inverting low-significance or negative parallaxes. Use justified distance estimates and uncertainty propagation; not all catalogue entries permit accurate 3D positioning.

Provide data exports, model assumptions and source citations for each experiment; make the scientific model usable independently of the optional AI tutor. See the [programme roadmap](STARMAP_PROGRAMME_ROADMAP.md) for shared contracts.

## 12. Detailed learning and exhibition links

The [lesson library](STARMAP_LESSON_LIBRARY.md) includes U-03 (Dust and radiative attenuation), LC-03 (Light, spectra and invisible worlds), and AD-02 (From Cork to the cosmic web). The [BCO exhibition plan](STARMAP_BCO_EXHIBITION_PLAN.md) uses a dust scene in the guided scale journey with persistent observed/inferred/modelled labels; start with validated local snapshots or a cached reduced-resolution volume. The [UX/UI design](STARMAP_UX_UI_DESIGN_SPECIFICATION.md) specifies uncertainty, provenance, accessible legends and no-data masks. These are proposed delivery requirements rather than implemented or reviewed exhibits.
