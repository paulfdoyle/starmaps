# StarMap — Solar System, Space Exploration and Education Plan

**Local implementation update (2026-12-29):** see the
[current application review](STARMAP_CURRENT_APP_REVIEW.md). Native planet/moon
inspection, orbital diagrams, Earth-sky time controls, spacecraft/site browsing
and the local Mars driver exist. Complete mission-history/count semantics,
native full-journey parity and the reusable lesson/experiment runtime remain
partial or missing. These stay in the programme, but the owner's next milestone
is [galaxy science and exploration](STARMAP_GALAXY_SCIENCE_DELIVERY_PLAN.md).

**Status:** Proposed architecture and roadmap; builds on the Mars rover simulation already being developed.  
**Reviewed:** December 2026  
**Related:** [Programme roadmap](STARMAP_PROGRAMME_ROADMAP.md) · [Dust integration](STARMAP_DUST_INTEGRATION_PLAN.md) · [Cosmological mapping](STARMAP_COSMOLOGICAL_MAPPING_PLAN.md) · [Lesson library](STARMAP_LESSON_LIBRARY.md) · [UX/UI](STARMAP_UX_UI_DESIGN_SPECIFICATION.md) · [BCO exhibition](STARMAP_BCO_EXHIBITION_PLAN.md)

**Experience hierarchy:** follow the [visual exploration and learning plan](STARMAP_EXPERIENCE_DELIVERY_PLAN.md).
Lead with the scene, reveal short explanations in context, and put quantitative
source/quality/export controls behind an explicit request. The detailed domain
requirements below remain intact; they are not a default-screen control list.

## 1. Purpose

StarMap has three equal goals: scientific visualisation, education and scientific investigation. The Solar System is the natural bridge between daily experience and the wider universe. It should connect to existing stellar, dust and cosmological datasets through a common navigation and scientific interface, while offering a meaningful learning experience from Junior Cycle to university and general adult education.

Use an accurate physical model as the default. Offer clearly labelled educational scale exaggerations, simplified models and hypothetical experiments without modifying the reference scientific scene.

## 2. Solar System environment

- Sun, eight planets, dwarf planets, moons, asteroids, comets, belts and selected spacecraft.
- Accurate time-dependent orbital positions, velocities, rotation and axial orientation.
- Planetary surfaces and elevation, rings, atmospheres, geological features and mission locations.
- Time controls, historical dates, future ephemerides within valid intervals and observer-based sky views.
- Navigation from an Earth or Mars surface location through planetary, stellar and cosmological scales.
- Object inspection: physical properties, images, measurements, sources, units and uncertainties.
- Multiple scales: physical distances and sizes, separate comparison views, and explicit not-to-scale teaching diagrams.

### Authoritative sources

| Source | Application |
|---|---|
| [JPL Horizons](https://ssd.jpl.nasa.gov/horizons/) and [API](https://ssd-api.jpl.nasa.gov/doc/horizons.html) | Planetary, lunar, small-body and selected spacecraft ephemerides |
| [NAIF SPICE](https://naif.jpl.nasa.gov/) and [archived kernels](https://naif.jpl.nasa.gov/naif/data_pds_archived.html) | Reproducible positions, orientations, time and spacecraft geometry |
| [NASA planetary fact sheets](https://nssdc.gsfc.nasa.gov/planetary/factsheet/) | Comparative physical and orbital parameters |
| [NASA Planetary Data System](https://pds.nasa.gov/) | Scientific observations, calibrated products, documentation |
| [USGS Astrogeology](https://astrogeology.usgs.gov/) and [Mars Trek](https://trek.nasa.gov/mars/) | Cartography, planetary imagery and terrain |
| [NASA 3D resources](https://science.nasa.gov/3d-resources/) | Spacecraft models; check individual asset terms and attribution |

Cache versioned source data for offline classroom use. Record units, reference frames, time scales (UTC, TDB, etc.), kernel coverage and accuracy. Validate positions and orientations against authoritative sources. Use a separate experimental integrator for simplified or modified Newtonian scenarios; never silently replace the ephemeris with a hypothetical simulation.

## 3. Mars surface and rover simulation

The existing rover work is a flagship capability, not a feature to rebuild from scratch. The native local driver is in `crates/starmaps-app/src/mars_drive_ui.rs`, with terrain rendering in `mars_gpu.rs` and contact/mobility/soil modules alongside it. Full route/site playback is hosted by `mars_journeys_ui.rs`, currently using WKWebView and a local Python service on macOS. Its recorded route/terrain/media work must be reused, but the host is not native-Rust journey parity. Plan a typed route/evidence adapter and incremental integration with the existing native renderer, retaining the working experience until parity is tested. See [Mars implementation and limits](mars_rover_simulation.md).

### Historical replay and evidence

- Fly from an Earth-centred or Solar System view to Mars, then to the relevant landing site and rover-scale terrain.
- Import the real traverses of Sojourner, Spirit, Opportunity, Curiosity, Perseverance and Zhurong where authoritative location data are available.
- Prioritise the rover and route already implemented, then expand coverage incrementally.
- Play, pause, scrub and step by Martian sol or individual drive; identify the source date, site/drive, waypoint and known route segment.
- Show a 2D overview and a synchronised 3D rover view, with actual terrain elevation and reconstructed rover pose when available.
- Link location/time to mission imagery, targets, geological observations, instruments and sampling events. Add Ingenuity flight paths when data permit.
- Plot cumulative distance, elevation, slope and speed only from sufficient recorded information. Mark inferred travel between waypoints, missing intervals and uncertain pose; do not imply continuous measured telemetry where only endpoints exist.
- Provide camera-position comparisons with original mission images and indicate image footprint, acquisition time and resolution where known.

### Sources and practical ingestion

- [NASA Curiosity location map](https://science.nasa.gov/mission/msl-curiosity/location-map/) — Gale Crater routes and sol-labelled drive endpoints.
- [NASA Perseverance location map](https://science.nasa.gov/mission/mars-2020-perseverance/location-map/) — Jezero Crater traverse.
- [NASA PDS Geosciences Node](https://pds-geosciences.wustl.edu/) — mission archives and product metadata.
- [NASA/JPL Perseverance 3D model](https://science.nasa.gov/3d-resources/mars-2020-perseverance-rover/).
- CTX and HiRISE image and elevation products from Mars Reconnaissance Orbiter; select calibrated products appropriate to each landing site.
- For other international missions, use agency or published scientific archives and verify access/licensing; if route data are unavailable, display only verified sites and clearly marked reconstructions.

Preserve original route records, longitude convention, latitude type, coordinate frame/datum, epoch, sol definition and positional resolution. Convert to a common Mars-fixed frame, then a local tangent or projected terrain frame for rover rendering. Verify route/terrain alignment at independent control points. Keep original route geometry immutable, with a separate derived animation path.

### Engineering and education lab

Offer a distinct sandbox in which students can plan a hypothetical route alongside the real one: compare distance, slope, energy use, traction, obstacle avoidance, communication delays and scientific target value. Use explicit models and assumptions; this is not operational rover control or a validated mission-planning tool. Save student predictions and compare against archived routes. University extensions may include localisation, SLAM, path planning, uncertainty propagation, sensor fusion and rover dynamics. Historical and student-planned tracks must never be confused.

## 4. Historical spacecraft and mission atlas

Build a versioned international spacecraft registry, starting with Mars, then the Moon, Venus, outer planets, solar observatories, Voyager/Pioneer and other significant missions. Include successful, partially successful, failed and planned missions; planned missions are not counted as launched.

The Mars view should answer questions such as:

- How many missions have attempted to reach Mars, and how many individual probes were launched?
- How many reached Mars, entered orbit, landed, drove or flew on the surface, and how many failed or remain en route?
- Which countries and agencies participated, when did they launch and what did they discover?
- Where did they land, where did the rovers travel and how did exploration change over time?

### Registry model

Use linked entities for programme, mission, launch, spacecraft, instrument and event. Each spacecraft has a stable catalogue identifier, parent/child relationship (e.g. orbiter, lander, rover), agency/country, target, type, launch and arrival/landing dates, status and evidence links. Track status history and the date of last verification. Multi-spacecraft launches and shared payloads must not be double counted.

Provide distinct, filterable counts for unique launch attempts, missions, physical spacecraft launched, successful arrivals, orbiters, landed spacecraft, rovers, aircraft, failures and planned missions. Define inclusion rules (e.g. Mars-targeted attempts including launch failures; exclude incidental flybys unless selected), show the as-of date and source and allow drill-down to underlying records. Do not hard-code a headline count without a reconciled dataset. For example, ESCAPADE launched in November 2025 with two Mars-bound spacecraft on one launch: it illustrates why these counts differ.

### Historical mission playback

- Time line with launch, cruise, gravity assists, arrival, orbital insertion, landing, traverse and end-of-mission events where documented.
- Reconstruct selected historical spacecraft trajectories using archived SPICE kernels or available ephemerides.
- Provide dated launch/arrival/mission summaries even when trajectory data are unavailable. Display any pedagogical transfer-orbit approximation as a model, not the historical flown path.
- Link mission-specific observations, science discoveries and instrument capabilities to their locations and dates.
- Compare mission duration, engineering challenges and scientific returns; support exploration of mission failures as lessons in engineering, without implying unknown causes.

Sources: [NASA Mars exploration chronology](https://nssdc.gsfc.nasa.gov/planetary/chronology_mars.html), [JPL historical Mars missions](https://www.jpl.nasa.gov/news/press_kits/insight/landing/appendix/history/), [NASA ESCAPADE](https://science.nasa.gov/mission/escapade/), [NASA mission database](https://science.nasa.gov/missions/) and archived NAIF SPICE kernels. Reconcile agency records (ESA, JAXA, ISRO and others) and verify current outcomes before publication.

## 5. Irish Junior Cycle Science (Junior Cert)

Initial alignment to NCCA Earth and Space outcomes. Use the official specification, not a textbook sequence, and have Irish teachers validate the content.

| Outcome | StarMap module |
|---|---|
| ES1 — Relationships of celestial objects | Hierarchy from planets to galaxies |
| ES2 — Models of the universe's origin | Expansion and cosmic timeline |
| ES3 — Planetary comparison | Size, mass, gravity, composition and density |
| ES4 — Earth–Sun–Moon | Day/night, tilt, seasons, lunar phases and eclipses |
| ES5 — Cycling of matter (supporting context) | Water and carbon on Earth; compare planetary environments |
| ES6 — Energy sources (supporting context) | Solar illumination, solar power and spacecraft energy trade-offs |
| ES7 — Climate (supporting context) | Earth processes, solar geometry, atmosphere and human factors; avoid implying seasons explain modern climate change |
| ES8 — Space exploration | Mission history, hazards, benefits, ethics and rover investigation |
| Nature of Science | Hypothesis, evidence, data analysis, communication and reflection |

Example: a student predicts daylight duration at their school, changes date and latitude in the simulation, compares against actual observations and explains the role of axial tilt. For assessment-related activities, distinguish primary measurements from secondary catalogue or simulated data; support, not replace, teacher-led practical work and current assessment requirements.

## 6. Leaving Certificate and Transition Year

The revised Physics specification introduced for fifth year in September 2025 is especially aligned with Solar System modelling. Use cohort-specific curriculum versions, level and learning outcomes. Physics explicitly calls for using secondary data to verify Kepler's third law and modelling planetary and satellite orbits.

| Subject/topic | Module |
|---|---|
| Physics — mechanics and gravitation | Newton's laws, force vectors, circular motion, orbital periods and satellite dynamics |
| Physics — energy and momentum | Kinetic/potential energy, escape speed, spacecraft propulsion |
| Physics — optics, waves and atomic physics | Telescopes, spectra, absorption/emission and light travel |
| Physics — nuclear physics | Stellar energy and fusion as scientific context |
| Mathematics | Scale, scientific notation, ratios, functions, trigonometry, vectors, statistics and appropriate calculus |
| Applied Mathematics | Model formulation, 2D motion, trajectories, differential modelling where appropriate, compare prediction with observations |
| Geography | Latitude, longitude, solar elevation, observation of Ireland, atmospheric and climate processes |
| Transition Year | Mission design, Mars exploration, coding, mapping, evidence and science communication projects |

A worked example of a quantitative lab: use observed planetary semimajor axes and orbital periods, calculate a^3 and T^2, fit a slope with uncertainties, and estimate the Sun's mass using T^2 = 4*pi^2*a^3/(G*M) in the two-body approximation (planet mass small relative to the Sun). Use real, cited data rather than generating the points from the same equation that students are asked to test.

Curriculum references:

- [Junior Cycle Science learning outcomes](https://curriculumonline.ie/junior-cycle/junior-cycle-subjects/science/expectations-for-students-learning-outcomes/)
- [Junior Cycle Science assessment](https://curriculumonline.ie/junior-cycle/junior-cycle-subjects/science/assessment-and-reporting/)
- [Leaving Certificate Physics](https://curriculumonline.ie/senior-cycle/senior-cycle-subjects/physics/) and [2025 specification](https://www.curriculumonline.ie/getmedia/aec702a9-4818-45f1-917e-497c3a9a2466/SC-PHYSICS-Spec-EN.pdf)
- [Leaving Certificate Mathematics](https://curriculumonline.ie/senior-cycle/senior-cycle-subjects/mathematics/)
- [Leaving Certificate Applied Mathematics](https://curriculumonline.ie/senior-cycle/senior-cycle-subjects/applied-mathematics/)

The mapping is not a claim of full syllabus coverage, official endorsement or assessment equivalence. Track changes to curriculum and assessment guidance and obtain teacher review.

## 7. University and lifelong learning

Use the same scientific scenes and data at greater mathematical and technical depth.

| Audience | Learning pathways |
|---|---|
| General adult / public | Guided universe tours, night sky, planetary exploration, history of astronomy, scale and time, black holes, cosmology and scientific evidence |
| University introductory astronomy | Celestial coordinate frames, observational astronomy, stellar distances, photometry, spectroscopy, HR diagrams, planetary systems, galaxies and redshift |
| Undergraduate physics and mathematics | Classical mechanics, orbit integration, N-body systems, radiative transfer, uncertainty, numerical methods, cosmological distance measures and expansion |
| Engineering, computing and robotics | Real rover route reconstruction, GIS/terrain, sensing, localisation, path planning, control, mission design and software/data engineering |
| Advanced or postgraduate exploration | Survey selection functions, stellar populations, extinction inference, large-scale structure, reproducible catalogue queries and statistical inference |

Create reusable notebook-based labs using Python, Astropy, NumPy/SciPy and real data subsets; expose versioned datasets, experiment parameters, calculations and CSV/Parquet/FITS exports as appropriate. University modules should support independent investigation and reproducibility, not merely demonstrations. Establish institution-specific outcomes and rubrics before claiming alignment with a degree programme.

Adult learning should not require examination preparation: offer self-paced guides, optional mathematics depth, narrative mission histories, accessible explanations, observational challenges, optional quizzes and a glossary. Offer Irish astronomy context including Newgrange winter solstice, Dunsink Observatory and Birr Castle; distinguish historical evidence from interpretation.

## 8. Shared learning and experiment architecture

The educational layer is cross-cutting and applies equally to dust, stellar, rover and cosmological scenes. Provide four modes: Explorer (free navigation), Education (guided curriculum/learning journeys), Experiment (hypotheses and adjustable variables), Scientific (data, equations, uncertainties, provenance and export).

Each module should have a stable ID, version, audience, subject, curriculum version and outcome IDs (if applicable), prerequisites, estimated duration, scene preset, scientific sources, explanation, variables, procedure, expected learning outcomes, original practice questions, optional rubrics, accessibility alternatives, teacher notes and review status. Support learner language, optional Irish-language content after expert review, and progressive conceptual/mathematical depth. Design for keyboard/touch, screen reader text equivalents, reduced motion, colour-independent legends and lower-power school devices.

Teacher tools: lesson presets, classroom presentation, worksheets, structured CSV export, independent practice and formative feedback, with accessible offline/cached content where possible. Do not complete assessed work for learners. Keep learner data minimal and private; default to no account for open exploration and assess child-data safeguards before introducing accounts or analytics.

### AI learning assistant

An optional grounded tutor can select objects, set time, focus the camera, load lesson presets, show equations, propose experiments, explain misconceptions, give hints and check student calculations. Use a constrained command interface and a deterministic science/measurement service. The tutor must distinguish observed data from inference, cite sources, acknowledge uncertainty, and avoid fabricating catalogue values, mission outcomes or assessment answers. It must not silently change the reference scientific model. Provide age-appropriate modes, teacher oversight where used, and a non-AI learning experience.

## 9. Development sequence and demonstrators

| Phase | Deliverable |
|---|---|
| 1 | Solar System ephemerides, time controls, planetary comparisons and reusable scene API |
| 2 | Integrate the existing Mars rover simulation, validate terrain/route registration and enable sol-based replay |
| 3 | Mars historical mission registry, reproducible count queries, mission timeline and selected spacecraft playback |
| 4 | Earth–Sun–Moon labs and Junior Cycle Science pilot |
| 5 | Leaving Certificate physics, mathematics and engineering experiments |
| 6 | Adult learning paths, university notebook labs and historical missions beyond Mars |
| 7 | Shared tutor, education authoring tools, validation and pilot deployment |

These are proposed milestones; the existing rover effort can proceed in parallel. Do not delay it pending the whole-universe architecture.

### Initial acceptance criteria

- Ephemeris-based positions agree with source test cases at declared tolerances.
- A real rover route and its sol sequence match authoritative reference waypoints, align to terrain with documented tolerances, and remain distinct from planned routes.
- Mission statistics are generated from fixture records and correctly distinguish a single launch with multiple spacecraft. Show date, filters and record drill-down.
- An Earth–Sun–Moon lesson and an original gravity/orbit lab run without an AI service, include a data source and can export results.
- At least one teacher-reviewed Junior Cycle module and one Leaving Certificate module; one university or adult pathway prototype.
- Maintain measurable performance, accessibility checks, data attribution and reproducibility. No large raw scientific assets in normal Git history.

See the [programme roadmap](STARMAP_PROGRAMME_ROADMAP.md) for shared priorities and the [cosmological plan](STARMAP_COSMOLOGICAL_MAPPING_PLAN.md) and [dust plan](STARMAP_DUST_INTEGRATION_PLAN.md) for their domain-specific science.

## 10. Detailed education and observatory delivery

The [lesson library](STARMAP_LESSON_LIBRARY.md) adds nineteen proposed lessons, including Cork seasonal daylight, Moon phases, planetary gravity, real Mars rover replay, mission-count definitions, Kepler's law, satellite orbits, exoplanets and university rover geospatial engineering. Each has a timed learning sequence and expected evidence. See [UX/UI design](STARMAP_UX_UI_DESIGN_SPECIFICATION.md) for user workflows, and [BCO exhibition](STARMAP_BCO_EXHIBITION_PLAN.md) for unattended kiosk, ambient display, astronomer-led show and school workshop profiles.

The BCO pilot should reuse the existing rover simulation and validated local data. Start with flat-screen output and approved cached content; confirm physical installation, accessibility, projection compatibility and staff approval before any deployment. Public profiles do not operate real observatory equipment or require an AI tutor.
