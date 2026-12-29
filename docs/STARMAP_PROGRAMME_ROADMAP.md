# StarMap — Integrated Programme Roadmap

**Status:** Native Rust desktop first; web migration and touch deployment deferred. See the [native development plan](STARMAP_NATIVE_RUST_DEVELOPMENT_PLAN.md).  
**Reviewed:** December 2026

## 1. Vision and design principles

StarMap is a multiscale scientific atlas and interactive learning platform, from planetary terrain and actual spacecraft journeys to stars, dust, galaxies and cosmology. Visualisation, education and science are equal objectives. Support schools, university education, general adult exploration and scientific investigation through shared services rather than separate applications.

- Scientific accuracy and provenance come first; visual enhancements and teaching approximations are labelled.
- Observed, inferred, synthetic and unknown data are distinguishable.
- Use authoritative data where available, and never turn missing coverage into an apparent absence of matter.
- Preserve existing work and integrate through adapters rather than rewriting the working stellar demo or Mars rover simulation.
- Scientific models, rendering, educational content and tutor behaviour are independent but interoperable.

## 2. Workstreams and current plans

| Workstream | Scope and plan |
|---|---|
| Solar System and surface exploration | [Solar System, Space Exploration and Education](STARMAP_SOLAR_SYSTEM_AND_EDUCATION_PLAN.md): ephemerides, planetary surfaces, actual rover traverses, historical mission registry |
| Stellar mapping | Existing StarMap stellar work; Gaia, stellar cross-identification, quality-filtered distances and photometry |
| Interstellar medium | [Dust Integration](STARMAP_DUST_INTEGRATION_PLAN.md): extinction, dust and gas models |
| Extragalactic and cosmological mapping | [Cosmological Mapping](STARMAP_COSMOLOGICAL_MAPPING_PLAN.md): galaxies, distance, cosmic structures and lookback time |
| Education and scientific experimentation | [Lesson library](STARMAP_LESSON_LIBRARY.md): 19 proposed activities across Junior Cycle, Leaving Certificate, Transition Year, university and general adult learners |
| Interaction design | [UX/UI design specification](STARMAP_UX_UI_DESIGN_SPECIFICATION.md): shared interface and profile-specific screen blueprints, accessibility and performance |
| Observatory exhibition / outreach | [BCO exhibition plan](STARMAP_BCO_EXHIBITION_PLAN.md): proposed Cork-based public kiosk, ambient display, presenter and school workshop profiles |

The existing Python BCO1 demo is a reference implementation, with active data under data/processed and core package under src/starmaps. Initial production development is native Rust on the team's local machine; review the team's active Rust workspace before selecting or changing framework. The Mars rover simulation is reported to be under development; its implementation and location have not been established in this review. Identify its integration interface and reuse it.

## 3. Shared system architecture

```mermaid
flowchart TD
    A[Source catalogues and mission archives] --> B[Versioned ingestion and provenance]
    B --> C[Scientific domain services]
    C --> D[Spatial frames and time]
    C --> E[Measurements and experiment sandbox]
    D --> F[Scene and multiscale rendering]
    E --> F
    F --> G[Explorer and Scientific modes]
    F --> H[Learning and Experiment modes]
    E --> H
    I[Versioned curriculum and learning modules] --> H
    J[Optional grounded AI tutor] --> H
    E --> K[Notebooks and reproducible exports]
```

Shared contracts: object/mission IDs, source versions, measurement units, coordinate frame, epoch and uncertainty, explicit observed/inferred/modelled flags, transform services, scene presets and quantitative queries. Use hierarchical local frames and explicit transformations rather than a single universal Euclidean frame. Near-Earth/planetary, stellar and cosmological time conventions are not interchangeable. Distinguish reference ephemeris, observed light cone, simulation time and hypothetical sandbox time.

Large datasets remain outside normal Git history; commit source manifests, reproducible ingestion, compact fixtures and documentation. Cache or stream data by region and resolution. Select actual storage and rendering technology after reviewing existing code and benchmarking.

## 4. Education across scientific domains

| Domain | School | University and general adult learning |
|---|---|---|
| Solar System | Seasons, eclipses, gravity, comparative planets, orbits | Celestial mechanics, planetary science, observational sky and mission histories |
| Mars rover and missions | Exploration, engineering design, distance/slope graphs, science in society | GIS/terrain, robotics, control, evidence-based mission replay and scientific instruments |
| Stars | Stellar scale, light, spectra and life cycles | Astrometry, parallax inference, photometry, HR diagrams, stellar populations |
| Dust | Why stars appear dim and why some regions are obscured | Extinction laws, uncertainty, radiative transfer and map selection effects |
| Galaxies and cosmology | Scale hierarchy, expansion, origin-of-universe models | Redshift, cosmological distance measures, survey selection, statistics and cosmic structure |

The Irish curriculum mapping is an initial, versioned alignment to official outcomes, not full curriculum coverage or endorsement. Teacher review and university programme-specific outcomes are required. Adult learning is self-paced, accessible and not examination-oriented. Use simulations and official datasets for inquiry, scientific measurement and data export; do not represent secondary data as primary measurements or simulations as substitutes for required practical work.

## 5. Review of the prior scientific plans

| Finding | Resolution |
|---|---|
| Separate domain plans lacked a shared programme vision | This roadmap is the integration point; companion plans now cross-reference it |
| Solar System surface and mission histories were not a first-class domain | New plan incorporates existing Mars rover simulation and historical spacecraft registry |
| Education was implicit in dust and cosmology | Each plan now includes education/experimentation modules and shared learning-service requirements |
| Coordinate and time conventions differed by scale | Define explicit transforms, epoch and units; never treat cosmological distances as ordinary stellar distances |
| All-sky coverage could be mistaken for completeness | Document footprint, distance masks, selection and uncertainty; never infer empty space from missing data |
| Science and synthetic rendering required separation | Preserve classification throughout the UI, data pipeline and experiment sandbox |
| Counts and route playback could imply false precision | Use explicit counting definitions, historical evidence, measured endpoints and flagged interpolation |

## 6. Proposed delivery priorities

1. **Foundation:** inventory existing code, including the rover project, and define small interoperable contracts, source manifests, validation fixtures and coordinate conventions.
2. **Flagship demonstrator:** accurate Sun–Earth–Moon/planet view, transition to Mars and replay of the actual rover route, plus a small historical mission catalogue and one original learning module.
3. **Parallel scientific prototypes:** integrate a reduced local Edenhofer dust volume and Cosmicflows-4 galaxy sample; demonstrate transitions into the existing stellar map.
4. **Education expansion:** teacher-reviewed Irish curriculum content, independent practice, university data exercises, adult tours. Add optional AI only after deterministic scene and scientific services exist.
5. **Scale:** expand mission archives, Gaia, dust surveys, DESI and Euclid incrementally, benchmark streaming, validate provenance and coverage, and build out quantitative and advanced learning content.

In steps 1–3 prioritise native desktop development with keyboard and mouse; the HTML kiosk/presenter designs remain references. After the native scientific shell is stable, consider a staff-operated local flat-screen BCO demonstration; public touch kiosks and web migration are separate later decisions. A first installation requires a venue discovery/site survey and approval; flat-screen operation should precede any dome integration. The lesson library assigns P0/P1/P2 priorities; the UX/UI and BCO plans define pilot targets and operational gates.

Rust and local native desktop are the committed initial direction. No dates, staffing, UI toolkit or later deployment technology commitments have been assumed. Treat these phases as proposed sequencing, not a reason to interrupt the current rover development.

## 7. Programme-level quality gates

- Coordinate/time and unit regression tests with independent source fixtures.
- Scientific source licensing, attribution and provenance visible at point of use.
- Explicit uncertainty, selection masks, interpolation and synthetic labels.
- Reproducible historical mission counts and accurate source-aligned rover route samples.
- Curriculum traceability, teacher review, age-appropriate and accessible learning content.
- Real measured interaction latency, loading time, memory and storage targets on agreed devices.
- Safe, constrained optional AI controls; no dependency on AI for core navigation, measurements or learning activities.
- No changes to existing application code or datasets are part of this documentation review.

## 8. Education and BCO delivery detail

- [Lesson library](STARMAP_LESSON_LIBRARY.md): detailed timed teaching/lab plans, audience, proposed Irish curriculum links, original questions, expected evidence, source requirements and public adaptations.
- [UX/UI design specification](STARMAP_UX_UI_DESIGN_SPECIFICATION.md): original visual direction, seven screen wireframes, interaction and accessible fallback contracts, and proposed UX/performance metrics.
- [BCO exhibition plan](STARMAP_BCO_EXHIBITION_PLAN.md): venue-specific public kiosk, ambient and presenter modes, flagship real-route Mars experience, 20-minute show plus Q&A cue plan, school integration and installation/operations/acceptance roadmap.

These are design-stage companion documents, not implemented screens, reviewed lesson releases or an approved exhibition. Prioritise a small end-to-end experience using validated scientific fixtures, reusable existing components and appropriate teacher/BCO review before expanding the catalogue.

## High-fidelity prototype milestone

The [UI design study](ui-prototype/README.md) now provides nine standalone interface views, local artwork, deterministic sample interactions and a QA harness. Scientific adapters, live browser/venue validation, actual route data and the BCO deployment remain future milestones. The existing Python BCO1 application is unchanged.
