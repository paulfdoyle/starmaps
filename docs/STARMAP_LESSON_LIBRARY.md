# StarMap — Lesson Library and Learning Design

**Status:** Proposed lesson specifications for educator review, not implemented lessons  
**Reference date:** December 2026  
**Related:** [Programme roadmap](STARMAP_PROGRAMME_ROADMAP.md) · [Solar System and education plan](STARMAP_SOLAR_SYSTEM_AND_EDUCATION_PLAN.md) · [UX/UI design](STARMAP_UX_UI_DESIGN_SPECIFICATION.md) · [BCO exhibition plan](STARMAP_BCO_EXHIBITION_PLAN.md)

**Implementation sequencing update (2026-12-29):** the native galaxy Guide is
implemented, but it does not constitute this lesson library or a reviewed
lesson runtime. The [experience plan](STARMAP_EXPERIENCE_DELIVERY_PLAN.md) now
puts a short, optional size/distance discovery after visual navigation/scale
work (E3), using JC-01/AD-02 concepts. It needs no export, account, curriculum
chooser or general lesson platform. Explain through the scene and one prompt
at a time; ordinary exploration remains available.

A longer catalogue-structure exercise follows controlled comparison and real
selection/export support (E4/E5; bridge to AD-02/U-04). Keep the full expansion/
Hubble-constant lab gated on independent distances and compatible velocity
frames: fitting redshift-derived distance against that same redshift is not
independent experimental evidence. Full lesson specifications below are retained;
curriculum, educator and public-delivery review remains required for releases.

## 1. Learning design

Teach a concept through exploration, prediction, evidence and explanation: **notice → predict → investigate → measure → explain → transfer**. Every lesson must work without generative AI. A tutor can provide optional hints but must not supply formal assessment submissions.

The same scene supports multiple levels: a 90-second public discovery, a 5-minute explanation, a 40–60-minute school lesson, a sustained university lab and a self-paced adult pathway. The numerical model and sources remain the same; mathematical depth, scaffolding and task complexity change.

Junior Cycle references use ES (Earth and Space) and NOS (Nature of Science) strand numbers from the NCCA specification. Leaving Certificate Physics references are topic mappings to the revised specification introduced in September 2025, including uniform circular motion and Kepler's third law; check exact level/outcome mapping for each cohort before release. Mathematics, Applied Mathematics, Geography and university mappings are proposed teaching applications rather than claims of official coverage.

### Standard lesson package

- Learner outcomes written in measurable verbs, prerequisites and misconception prompts.
- Versioned scene preset and cached data subset with source IDs, units, uncertainty and provenance.
- Teacher preparation, timed steps, guidance, differentiation and accessibility alternatives.
- Original questions, anticipated evidence of learning, answer guidance and a short exit ticket.
- Optional observation / physical experiment, worksheet, data table or notebook.
- Public-display adaptation and an extension for a different audience.
- Content owner, scientific reviewer, educator reviewer, curriculum version and review date.

Use flexible timings: the 40-minute school lessons below can combine into 60–80-minute workshops. Print or export low-bandwidth tables, descriptions and graphs. Explain whether data are directly measured by learners, secondary observations, inferred properties or simulated results. Do not equate any virtual lab with a mandated practical investigation.

## 2. Lesson catalogue

| ID | Lesson | Primary audience and time | Initial priority |
|---|---|---|---|
| JC-01 | Our address in the universe | Junior Cycle, 40 min | P0 |
| JC-02 | Why does Cork have seasons? | Junior Cycle, 40 min | P0 |
| JC-03 | Moon phases and eclipses | Junior Cycle, 40 min | P0 |
| JC-04 | Planet detectives: gravity and density | Junior Cycle, 40 min | P0 |
| JC-05 | How do we know the universe is expanding? | Junior Cycle, 40 min | P1 |
| JC-06 | Solar energy, climate and habitability | Junior Cycle, 40 min | P1 |
| TY-01 | Drive a rover on Mars | Transition Year, 60 min | P0 |
| TY-02 | The history of missions to Mars | TY / Junior Cycle, 45 min | P0 |
| LC-01 | Weigh the Sun with Kepler's law | Leaving Cert Physics, 50 min | P0 |
| LC-02 | Build a satellite orbit | Leaving Cert Physics, 50 min | P1 |
| LC-03 | Light, spectra and invisible worlds | Leaving Cert Physics, 50 min | P1 |
| LC-04 | Measuring stellar distance | Leaving Cert Maths / Physics, 50 min | P1 |
| U-01 | Astrometry and selection effects | University, 90 min | P1 |
| U-02 | Rover geospatial engineering | University, 120 min | P0 |
| U-03 | Dust and radiative attenuation | University, 90 min | P2 |
| U-04 | Map galaxies and estimate expansion | University, 120 min | P2 |
| AD-01 | Tonight's sky from Cork | Adult / public, 20 min | P0 |
| AD-02 | From Cork to the cosmic web | Adult / public, 30 min | P0 |
| AD-03 | Alien worlds: evidence for exoplanets | Adult / public, 25 min | P1 |

P0 = proposed pilot, subject to availability of validated scene/data. P1 = next release, P2 = advanced scientific expansion. Individual lessons are modular and do not depend on every earlier item.

## 3. Junior Cycle lesson plans

### JC-01 — Our address in the universe

**Alignment:** ES1, NOS6/7. **Time:** 40 min. **Outcome:** sequence Earth, Solar System, stellar neighbourhood, Milky Way and galaxies; distinguish a star, planet and galaxy; express two relative scales.

- **Preparation:** Solar System and galaxy scene presets; scale comparison table; printed cards with object names and units.
- **0–5:** learners arrange scale cards independently; identify where the Moon belongs.
- **5–15:** journey from Cork to Earth, Moon, Sun and beyond; show physical versus educational scale.
- **15–25:** pairs measure/compare distance in km, AU and light-years using the measurement tool; draw a nested address diagram.
- **25–35:** compare a star with a galaxy and an exoplanet with a planet; distinguish number of detected objects from total population.
- **35–40:** exit ticket: order four objects by scale and explain why the Moon is not a planet.

**Evidence/answer guidance:** correct hierarchy, distinguish a gravitationally bound system from a single luminous star, and use units accurately. A diagram is an acceptable alternative to verbal explanation. **Misconception:** distances in a textbook picture may not be to scale. **Extension:** estimate light travel time using distance divided by c in the local regime. **BCO cut:** 3-minute narrated scale journey.

### JC-02 — Why does Cork have seasons?

**Alignment:** ES4, NOS2/4. **Time:** 40 min. **Outcome:** explain seasons using axial tilt, solar elevation and day length rather than Earth–Sun distance.

- **Preparation:** Earth/Sun scene, Cork city location preset, date slider, globe/torch (do not look at the Sun directly), daylight table.
- **0–5:** predict which hemisphere has summer at June solstice.
- **5–12:** visualise the same tilted axis at two solstices and equinoxes; preserve orientation.
- **12–25:** record modelled daylight and noon solar elevation in Cork at four dates; change latitude to equator and southern hemisphere and compare.
- **25–34:** in experiment mode compare normal tilt with zero tilt while holding other parameters fixed. State which variables are controlled.
- **34–40:** exit ticket: explain why Cork and Sydney have opposite seasons.

**Evidence:** table of four dates, labelled sketch and a two-sentence causal explanation. **Expected pattern:** longer summer daylight and higher noon elevation in Cork; opposing seasons in the southern hemisphere. Zero tilt removes tilt-driven seasonal differences, not all possible variation from eccentricity or atmospheric effects. **Extension:** compare model predictions with independently obtained local sunrise/sunset observations; distinguish model values from primary observations. **BCO cut:** two-date comparison in 90 seconds.

### JC-03 — Moon phases and eclipses

**Alignment:** ES4, NOS3/4. **Time:** 40 min. **Outcome:** explain lunar phases using changing viewing geometry and distinguish solar from lunar eclipse.

- **Preparation:** synchronised Earth-view and orbital-view presets; light source/ball model; phase cards; eclipse shadow overlay.
- **0–5:** predict why the Moon changes appearance; collect misconceptions.
- **5–15:** step through Moon orbit; pause at new, quarter and full phase; match both views.
- **15–25:** groups use the globe/light model to reproduce four phases; note illumination versus Earth's viewing direction.
- **25–32:** compare actual inclined lunar orbit with a clearly labelled coplanar experiment; identify why eclipses are not monthly.
- **32–40:** draw and label Sun–Earth–Moon geometry for each eclipse; explain why ordinary phases are not Earth's shadow.

**Evidence:** correct diagrams and phase sequence. Use textured or verbal phase descriptions as appropriate. Never present unfiltered direct solar viewing as safe; use a model or educator-supervised appropriate methods. **Extension:** keep a Moon observation diary, weather permitting. **BCO fit:** complements existing Moon workshop and weather-independent backup; 2-minute phase control.

### JC-04 — Planet detectives: gravity and density

**Alignment:** ES3 and NOS4. **Time:** 40 min. **Outcome:** compare planets using real data and distinguish mass, weight and density.

- **Preparation:** NASA fact-sheet table; planet comparison view; gravity calculator; spreadsheet or paper.
- **0–5:** predict whether a 10 kg object has the same mass on Mars and Earth.
- **5–15:** compare Earth, Moon, Mars and Jupiter: size, mass, composition and reference gravity.
- **15–25:** measure or calculate weight W = mg for 10 kg: approximately 98 N on Earth, 37 N on Mars, 16 N on Moon (rounded g values).
- **25–35:** compare mean density and radius; discuss why a gas giant's gravity is referenced to an atmospheric pressure level, not a solid surface.
- **35–40:** exit ticket: explain why a scale reading changes but mass does not.

**Evidence:** correctly labelled table, units and explanation. **Extension:** approximate density from mass and spherical volume, compare with source density using appropriate mean radius. **BCO cut:** choose a 10 kg object and compare its weight on two bodies.

### JC-05 — How do we know the universe is expanding?

**Alignment:** ES2, NOS1/4/6. **Time:** 40 min. **Outcome:** describe expansion as changing separation, distinguish redshift evidence from a physical model, and explain limits of the analogy.

- **0–5:** predict what happens to distances between dots on an expanding grid.
- **5–15:** use a stretching-grid model with two observer positions; no privileged centre within the model.
- **15–25:** measure three pair separations before/after expansion and calculate ratios.
- **25–32:** show a redshifted spectrum and compare a small curated galaxy-distance table; label measured redshift versus inferred distance.
- **32–40:** explain how the model supports one aspect of expansion and why the Big Bang is not an explosion at a special point in space.

**Evidence:** separation table and explanation with one model limitation. **Extension:** discuss light travel time and early-universe evidence with teacher scaffolding. **BCO fit:** supports existing Modelling the Universe workshop.

### JC-06 — Solar energy, climate and habitability

**Alignment:** supporting ES5/6/7, NOS6/8. **Time:** 40 min. **Outcome:** compare incident sunlight and planetary atmosphere, distinguish seasons from long-term climate change, and discuss evidence for habitability.

- **0–5:** predict whether a more distant planet must always have a colder surface.
- **5–15:** compare received solar irradiance using distance; explore Venus and Earth as a counterexample to distance-only temperature reasoning.
- **15–25:** change incident irradiance and reflectivity in a labelled simple energy-balance model; record results.
- **25–34:** examine real Earth climate evidence from an educator-vetted independent source, including human factors; note that model is not a climate forecast.
- **34–40:** explain why the atmosphere matters and why modern warming is not explained by seasons.

**Evidence:** two variable comparisons and a limitation of the model. **Extension:** compare solar power availability for Earth and Mars spacecraft.

## 4. Transition Year and space exploration

### TY-01 — Drive a rover on Mars

**Time:** 60 min. **Outcome:** interpret real route and terrain data, design a justified alternative, and compare trade-offs against archived evidence.

- **Preparation:** validated Mars route subset from existing simulation, slope/elevation data, source imagery, three marked target areas, printed grid for non-digital participation.
- **0–8:** view historical route replay, landing site and mission purpose. Identify where recorded waypoints end and interpolation starts.
- **8–18:** inspect the terrain, contour/slope legend and two scientific targets.
- **18–35:** teams plan an alternative using distance, maximum slope and an educator-set illustrative energy budget; prioritise safety and science.
- **35–45:** simulate the route, compare distance and elevation with the real route for the same endpoints; state any metric that cannot be calculated from available data.
- **45–55:** teams present reasoning, trade-offs and limitations.
- **55–60:** individual exit ticket: identify one observation, one inference and one engineering assumption.

**Evidence:** route proposal with at least two measured criteria and one limitation; do not score historical fidelity as optimal engineering. **Extension:** change constraints, add communication delay or use a grid-based pathfinding algorithm. It is not a real rover-control or mission-planning tool. **BCO cut:** 2-minute choice of two short routes with visual feedback.

### TY-02 — The history of missions to Mars

**Alignment:** ES8/NOS6/9, TY science and society. **Time:** 45 min. **Outcome:** distinguish missions, launches and spacecraft, interpret historical evidence and explain why exploration outcomes differ.

- **0–5:** ask how many probes have been sent to Mars; collect alternative definitions.
- **5–15:** explore timeline from Mariner to Viking, rover missions and recent orbiters; distinguish failed attempts and successful data return.
- **15–25:** filter the mission registry by target, launch year and type; compare launch attempts, physical spacecraft launched, successful arrivals and rovers.
- **25–35:** groups select one mission and identify a documented discovery, source and uncertainty or engineering lesson.
- **35–45:** explain why one launch can carry multiple probes; ESCAPADE is one launch with two spacecraft. Report counts with timestamp, inclusion rule and source.

**Evidence:** reproducible filtered count and brief evidence-backed mission summary. **Extension:** compare historical flown paths with a labelled teaching trajectory. **BCO cut:** 90-second mission timeline with count definition selectable.

## 5. Leaving Certificate laboratory plans

### LC-01 — Weigh the Sun with Kepler's third law

**Alignment:** 2025 LC Physics uniform circular motion and Kepler's third law using secondary data. **Time:** 50 min. **Outcome:** analyse real orbital measurements, test T² proportional to a³, estimate solar mass and discuss assumptions.

- **Preparation:** versioned planet fact sheet/ephemeris-derived table of measured semimajor axis a (m) and sidereal period T (s), uncertainties if available, graph tool and worksheet; do not calculate the input periods from the law being tested.
- **0–5:** predict which planet has the longest orbital period.
- **5–14:** derive or explain the two-body relationship T² = 4π²a³/(GM), with central mass dominating and a the semi-major axis.
- **14–28:** convert units, calculate a³ and T², plot T² (s²) against a³ (m³). Use inner planets initially to avoid poor chart readability; compare full dataset and log–log slope as an extension.
- **28–40:** fit slope k; calculate M = 4π²/(Gk), compare with independently sourced solar mass; expected order 2 × 10³⁰ kg. Do not invent precise residuals if input uncertainty is absent.
- **40–50:** exit ticket: interpret gradient units, one source of deviation and why the period changes with orbit size.

**Worked check:** for Earth a ≈ 1.496 × 10¹¹ m and T ≈ 3.156 × 10⁷ s, M ≈ 1.99 × 10³⁰ kg. Use published G and consistent units. **Assessment:** original practice rubric: units 2, transformed data 2, graph/fit 2, calculation 2, interpretation/limitations 2 (10 points, not SEC marking scheme). **Extension:** include planet mass or numerical two-body model.

### LC-02 — Build a satellite orbit

**Alignment:** LC Physics circular motion and satellite modelling. **Time:** 50 min. **Outcome:** calculate circular orbit speed/period and explain geostationary conditions.

- **0–8:** predict effect of increasing orbital radius.
- **8–20:** draw gravity/velocity vectors; derive v = sqrt(GM/r) for a circular orbit.
- **20–35:** change altitude in an experimental Earth orbit, record radius from Earth's centre, speed and period; compare with numerical model.
- **35–44:** find an orbit with a sidereal-day period; test inclination and direction.
- **44–50:** answer why a geosynchronous orbit is not necessarily geostationary.

**Check:** Earth geostationary radius about 42,164 km from centre, altitude about 35,786 km above equator; circular, equatorial, prograde. **Evidence:** equations, correct radius versus altitude, plot and reasoning; distinguish sandbox from tracked spacecraft orbit. **Extension:** compare eccentric orbits and energy.

### LC-03 — Light, spectra and invisible worlds

**Alignment:** LC Physics optics/waves/atomic physics context. **Time:** 50 min. **Outcome:** connect wavelength, frequency and spectra with astronomical measurement; distinguish absorption from redshift.

- **0–8:** identify visible vs infrared vs radio; predict whether invisible means no radiation.
- **8–18:** compare continuous and line spectra using labelled source material.
- **18–32:** identify a known spectral line at rest and in an observed spectrum; calculate redshift z = (λobs−λrest)/λrest from supplied values.
- **32–42:** toggle wavelength-dependent dust overlay; compare attenuation with spectral line shifts.
- **42–50:** explain what spectra reveal and one limitation of simplified models.

**Evidence:** correct units and calculation, distinction between dust attenuation and spectral shift. **Extension:** apply inverse square flux scaling, compare source luminosity with apparent flux. Use actual spectra with documented calibration when available, otherwise clearly labelled teaching spectra.

### LC-04 — Measuring stellar distance

**Alignment:** Maths trigonometry and scientific notation; Physics measurement context. **Time:** 50 min. **Outcome:** use parallax geometry, distinguish angular error from distance error and interpret units.

- **0–8:** thumb/near-object demonstration, alternate vantage points.
- **8–20:** view Earth at opposite sides of its orbit; mark half the total displacement as annual parallax angle.
- **20–32:** measure or read parallax in a quality-filtered Gaia sample; use d(pc) ≈ 1/p(arcsec) for high-significance positive parallaxes.
- **32–42:** compare 10 mas and 1 mas (100 pc and 1,000 pc respectively); demonstrate why fractional errors matter.
- **42–50:** explain why zero/negative/noisy parallax must not be blindly inverted.

**Evidence:** diagram, angular unit conversion, two distance calculations and limitation. **Extension:** uncertainty and Bayesian distance estimates in university lab. The visual parallax exaggeration is clearly labelled.

## 6. University and scientific labs

### U-01 — Astrometry and selection effects (90 min)

**Prerequisites:** Python/plots, basic statistics. **Outcomes:** query a reproducible Gaia subset, transform coordinates at the catalogue epoch, compare distance estimators and quantify effects of selection.

- 0–15: research question, data dictionary, source release and quality flags.
- 15–35: load a fixed query subset; record source identifiers, parallax, uncertainty, magnitudes, sky position and selection criteria.
- 35–55: compare inverse parallax in a high-significance subset with a justified distance estimator; propagate uncertainty and avoid truncation bias claims without testing.
- 55–75: compare apparent density and distance distributions under two selection rules, map sky footprint.
- 75–90: submit notebook and concise interpretation, including selection/uncertainty limitations.

**Deliverable:** versioned query, notebook, plots, data source, environment and reproducibility manifest. **Grading suggestion:** method 25%, validation 25%, analysis 30%, communication 20%. No claim of degree accreditation or exact local syllabus alignment.

### U-02 — Rover geospatial engineering (120 min)

**Prerequisites:** coordinate geometry, Python/GIS or robotics basics. **Outcomes:** transform Mars-fixed coordinates to a local terrain frame, validate real route registration and compare algorithmic routes.

- 0–20: obtain recorded waypoint/sol table and elevation metadata; inspect latitude/longitude convention, datum, resolution and gaps.
- 20–45: transform to scene frame, select independent control points, quantify residuals.
- 45–70: derive segment distance/slope where sampling supports it; identify interpolation versus observation.
- 70–95: implement or compare a simple cost-based planner with slope/obstacle/energy proxy; vary a weight and report sensitivity.
- 95–120: visualise both routes, validate against reference evidence, discuss uncertainty and reasons a real mission may differ from the simplified objective.

**Deliverable:** reproducible code/worksheet, route overlay with error summary, cost definition and limitations. **Assessment:** frame correctness 30%, validation 25%, model/analysis 30%, documentation 15%. Navigation remains a hypothetical sandbox.

### U-03 — Dust and radiative attenuation (90 min)

**Prerequisites:** photometry, logarithms, integration. **Outcomes:** integrate differential extinction, test flux attenuation and propagate uncertainty.

- 0–15: inspect Edenhofer product metadata, valid spatial region, angular/radial resolution and extinction units/band conversion.
- 15–35: sample two sightlines over covered distance; handle no-data cells explicitly.
- 35–55: integrate compatible differential extinction, compute F/F0 = 10^(−0.4A) in the appropriate band.
- 55–75: compare predicted attenuation or reddening with independent observed measurements where available; account for already-reddened flux and geometry.
- 75–90: discuss map uncertainties, bias and limitations of extinction-to-density conversions.

**Deliverable:** two plots with uncertainty and masked regions, assumptions and reproducible source specification. **Extension:** compare overlapping maps after consistent units and quality filters.

### U-04 — Map galaxies and estimate expansion (120 min)

**Prerequisites:** Python, regression, redshift basics. **Outcomes:** compare distance types, fit an illustrative local Hubble relation and interpret survey coverage.

- 0–20: load a curated Cosmicflows-4 distance/redshift subset and record reference frame/uncertainty. Inspect selection.
- 20–45: compare independent distance with redshift-derived distance where appropriate; identify peculiar velocity effects.
- 45–70: fit a local velocity–distance relation over a justified sample, compare alternative cuts and estimate uncertainty; this is a teaching estimate, not a precision H0 measurement.
- 70–95: using a named versioned cosmology, plot comoving/luminosity/angular diameter distances and lookback time versus redshift.
- 95–120: visualise galaxy footprint/voids, compare with an explicit simulated density field, discuss why missing sky coverage is not empty space.

**Deliverable:** notebook with sample selection, units, residuals, fit caveats, plots and cross-checks. **Extension:** compare DESI spectroscopic and photometric-redshift samples, or alternative cosmologies.

## 7. Adult and public learning journeys

### AD-01 — Tonight's sky from Cork (20 min)

**Goal:** identify observable targets and understand the sky changes with observer and time. Begin with a Cork horizon view (3 min), choose two visible targets from validated ephemerides (5 min), time-scrub the night and show how rotation changes the view (5 min), demonstrate a seasonal change (4 min), recap and invite questions (3 min). State model date, horizon assumptions and that weather/light pollution affect actual visibility. Offer optional observation notes and a printable list, not a guarantee of visibility.

### AD-02 — From Cork to the cosmic web (30 min)

**Goal:** understand scale and lookback time. Cork/Earth (3 min), Solar System (5 min), local stars and dust (6 min), Milky Way/Local Group (5 min), galaxy survey and cosmic web (7 min), reflection/Q&A (4 min). Pause at each scale, compare distances with a familiar unit, identify observed versus modelled structures. No mandatory quizzes; optional deeper mathematics. This is a suggested adult tour, distinct from BCO's 20-minute show plus 10-minute Q&A.

### AD-03 — Alien worlds: evidence for exoplanets (25 min)

**Goal:** understand how exoplanets can be detected without directly seeing them. Start with a confirmed planet and host star (4 min), show transit geometry and a sourced light curve (7 min), vary radius ratio/orbital inclination in teaching model (6 min), examine limits and alternative evidence (5 min), recap (3 min). Use a real example from NASA Exoplanet Archive when light-curve rights and provenance are verified. Distinguish inferred size from direct images, and model habitability from evidence of life. Fits BCO's Alien Worlds public theme where the exhibit team approves.

## 8. Assessment, authoring and progression

For every school module: a prediction prompt, evidence table or diagram, interpretation and exit ticket. Provide optional support and challenge tasks, read-aloud/captions, keyboard/touch equivalence and a static alternative. Suggested generic formative rubric: concept accuracy, evidence and units, reasoning, limitations. Teacher selects the depth; don't automatically grade open explanations as absolute fact without review.

For universities: notebook templates with source hash/query, environment, frame/units, code, diagnostics, uncertainty and report. Include independently verified reference cases. Offer accessible non-code versions for adults.

A release manifest must distinguish planned, prototype, scientist-reviewed, educator-reviewed, pilot-ready and published lessons. Publish only validated data and reviewed content. Teachers remain responsible for formal assessment conditions and applicable SEC/NCCA guidance.

## 9. Authoring schema example (illustrative, not implemented)

```yaml
id: JC-02
version: 0.1.0
title: Why does Cork have seasons?
audiences: [junior-cycle, public]
duration_minutes: 40
curriculum:
  jurisdiction: IE
  subject: Junior Cycle Science
  specification: current-version-to-be-pinned
  outcomes: [ES4, NOS2, NOS4]
scene: earth-seasons-v1
dataset_manifest: solar-ephemeris-fixture-v1
objectives:
  - Explain the role of axial tilt in seasonal daylight.
variables: [date, observer_latitude, experimental_axial_tilt]
controls:
  baseline_ephemeris: read-only
  sandbox: explicit
accessibility: [static-diagram, data-table, text-equivalent]
variants:
  public: {duration_minutes: 2, scene: cork-solstice-comparison}
  classroom: {duration_minutes: 40}
assessment: exit-ticket-jc02-v1
review: {scientific: pending, educator: pending}
```

## 10. Scientific and curriculum sources

- [NCCA Junior Cycle Science outcomes](https://curriculumonline.ie/junior-cycle/junior-cycle-subjects/science/expectations-for-students-learning-outcomes/) and [assessment guidance](https://curriculumonline.ie/junior-cycle/junior-cycle-subjects/science/assessment-and-reporting/).
- [Leaving Certificate Physics 2025 specification](https://www.curriculumonline.ie/getmedia/aec702a9-4818-45f1-917e-497c3a9a2466/SC-PHYSICS-Spec-EN.pdf), [Mathematics](https://curriculumonline.ie/senior-cycle/senior-cycle-subjects/mathematics/) and [Applied Mathematics](https://curriculumonline.ie/senior-cycle/senior-cycle-subjects/applied-mathematics/).
- [BCO Second Level Activities](https://www.bco.ie/second-level-activities/) and [Education](https://www.bco.ie/education/).
- [NASA planetary fact sheets](https://nssdc.gsfc.nasa.gov/planetary/factsheet/), [JPL Horizons](https://ssd.jpl.nasa.gov/horizons/), [NASA Mars chronology](https://nssdc.gsfc.nasa.gov/planetary/chronology_mars.html).
- [Curiosity](https://science.nasa.gov/mission/msl-curiosity/location-map/) and [Perseverance](https://science.nasa.gov/mission/mars-2020-perseverance/location-map/) location maps.
- [NASA Exoplanet Archive](https://exoplanetarchive.ipac.caltech.edu/), [Gaia Archive](https://gea.esac.esa.int/archive/), [Edenhofer map](https://zenodo.org/records/10658339), [Cosmicflows-4](https://edd.ifa.hawaii.edu/), [Astropy cosmology](https://docs.astropy.org/en/stable/cosmology/index.html).
- [CAST Universal Design for Learning](https://www.cast.org/resources/about-universal-design-for-learning/).

All lesson content is proposed and should pass scientific and educator review before public delivery. Exact data fixtures and final worksheets/notebooks are implementation deliverables, not included in this design document.
