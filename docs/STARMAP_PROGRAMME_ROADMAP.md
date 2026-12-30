# StarMap — Integrated Programme Roadmap

**Status:** Native Rust desktop first; web migration and touch deployment deferred. See the [native development plan](STARMAP_NATIVE_RUST_DEVELOPMENT_PLAN.md).  
**Reviewed:** December 2026

**Current local baseline and next milestone (2026-12-29):** the native app already
exists. See [implemented/partial/missing review](STARMAP_CURRENT_APP_REVIEW.md).
The owner has selected complete galaxy science and exploration next, with
[visualisation first, learning in context and scientific depth on request](STARMAP_EXPERIENCE_DELIVERY_PLAN.md).
The [scientific capability backlog](STARMAP_GALAXY_SCIENCE_DELIVERY_PLAN.md)
remains part of that workflow. The programme below is the long-term vision;
it is not a request to restart the app or show every workstream's tools at once.

**Execution sequence:** the [comprehensive staged update plan](STARMAP_STAGED_PROJECT_UPDATE_PLAN.md)
is the main project delivery plan. It defines Stages 0–12, four release
milestones, dependencies, small implementation packages, data/performance
contracts and completion evidence. This roadmap retains the wider vision;
the experience and domain documents retain their detailed requirements.

**Storage direction:** MoveSpeed becomes the authoritative data/raw-store home;
local storage prioritises bounded application working data. The
[storage and acquisition plan](STARMAP_DATA_STORAGE_AND_ACQUISITION_PLAN.md)
defines migration, new-source preflights and retrieval/performance qualification.
This workstream precedes new bulk downloads and does not change the visual-first UI.

## 1. Vision and design principles

StarMap is a multiscale scientific atlas and interactive learning platform, from planetary terrain and actual spacecraft journeys to stars, dust, galaxies and cosmology. Visualisation, education and science are equal objectives. Support schools, university education, general adult exploration and scientific investigation through shared services rather than separate applications.

- Lead the interface with an inviting visual experience; add explanations in context and detailed scientific tools on request. Scientific accuracy and provenance underpin every depth; visual enhancements and teaching approximations are labelled.
- Observed, inferred, synthetic and unknown data are distinguishable.
- Use authoritative data where available, and never turn missing coverage into an apparent absence of matter.
- Preserve existing work and integrate through adapters rather than rewriting the working stellar demo or Mars rover simulation.
- Scientific models, rendering, educational content and tutor behaviour are independent but interoperable.

## 2. Workstreams and current plans

| Workstream | Scope and plan |
|---|---|
| Solar System and surface exploration | [Solar System, Space Exploration and Education](STARMAP_SOLAR_SYSTEM_AND_EDUCATION_PLAN.md): ephemerides, planetary surfaces, actual rover traverses, historical mission registry |
| Stellar mapping | [Stellar catalogue and coverage plan](STARMAP_STELLAR_CATALOGUE_AND_COVERAGE_PLAN.md): existing Gaia/stellar work, cross-identification, quality-filtered distances, photometry and incomplete coverage |
| Interstellar medium | [Dust Integration](STARMAP_DUST_INTEGRATION_PLAN.md): extinction, dust and gas models |
| Extragalactic and cosmological mapping | [Cosmological Mapping](STARMAP_COSMOLOGICAL_MAPPING_PLAN.md): galaxies, distance, cosmic structures and lookback time |
| Education and scientific experimentation | [Lesson library](STARMAP_LESSON_LIBRARY.md): 19 proposed activities across Junior Cycle, Leaving Certificate, Transition Year, university and general adult learners |
| Interaction design | [UX/UI design specification](STARMAP_UX_UI_DESIGN_SPECIFICATION.md): shared interface and profile-specific screen blueprints, accessibility and performance |
| Observatory exhibition / outreach | [BCO exhibition plan](STARMAP_BCO_EXHIBITION_PLAN.md): proposed Cork-based public kiosk, ambient display, presenter and school workshop profiles |

The Python BCO1 demo remains a reference/validation implementation. Production development uses the existing root Rust workspace and its eframe/egui + wgpu renderer. Native stellar, Earth-sky, integrated-galaxy, Solar System and local Mars terrain/driving paths already exist. Full Mars journey playback currently has a WKWebView/Python-service host on macOS, so native journey parity is partial. Reuse its recorded routes/terrain/media and the native local driver rather than starting a competing rover engine. The active local Rust sources still need a reviewed source-only Git checkpoint.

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

1. **Visual experience and coherent exploration:** review four galaxy states (Home, M31 close-up, Great Attractor and optional Data), then finish the plain find → approach → orbit/read → return journey. Keep the canvas dominant, basic facts first and primary controls few. Reuse the working renderer and history. See E0/E1 in the [experience plan](STARMAP_EXPERIENCE_DELIVERY_PLAN.md).
2. **Readable scale and optional learning:** refine wide markers and approach-only 3D detail; make named regions and closest 1,000 useful; explain optional slices/coverage. Add a short size/distance discovery using the current Guide and validated geometry. Learning does not wait for scientific export or a general lesson platform. See E2/E3.
3. **Optional scientific investigation:** fixed-position/appearance catalogue comparison with visible dataset toggles in its workspace; wider indexed search; multi-source evidence; explicit cohorts; save/reopen and streaming export. Preserve the quiet default. See E4/E5 and the detailed [scientific backlog](STARMAP_GALAXY_SCIENCE_DELIVERY_PLAN.md).
4. **Next domain integration:** review native full-Mars-journey parity using the existing driver and recorded assets, Sun–Earth–Moon learning, or a bounded dust pilot. The CF4 individual-distance sample is another separately scoped extension; the existing CF4gp reconstructed velocity field is already implemented and is a different product.
5. **Education, mission and science expansion:** reviewed school/adult/university lessons, mission-history/count semantics, selected DESI/Euclid products and documented common cosmology. Optional AI follows deterministic controls/content; it is not required for exploration or learning.

Alongside early visual work, prepare a source-only checkpoint/portable fixtures
and stable native record references. Keep this engineering foundation out of
the ordinary interface. The active renderer/rover inventory is established;
there is no need to choose a new toolkit or restart the application.

In steps 1–3 continue native desktop development with keyboard and mouse; the
HTML kiosk/presenter designs remain references. Review usability and scene
appeal before expanding tool coverage. A staff-operated local flat-screen BCO
demonstration can follow native experience/content readiness. Public touch,
web and dome work remain separately scoped later decisions with venue review.
Lesson P0/P1/P2 labels are content proposals, not implemented lessons. No dates,
staffing or deployment commitments are assumed; preserve ongoing rover work.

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
