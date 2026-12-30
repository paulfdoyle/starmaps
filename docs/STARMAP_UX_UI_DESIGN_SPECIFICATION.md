# StarMap — UX/UI Design Specification

**Status:** Proposed interaction design, visual direction and acceptance criteria; not implemented or user-tested  
**Related:** [Programme roadmap](STARMAP_PROGRAMME_ROADMAP.md) · [Lesson library](STARMAP_LESSON_LIBRARY.md) · [BCO exhibition](STARMAP_BCO_EXHIBITION_PLAN.md)

**Implementation priority:** translate the designs into the existing native Rust desktop application, with keyboard/mouse first. The HTML study is reference-only. Web and public touch are later optional delivery profiles; see [native Rust development](STARMAP_NATIVE_RUST_DEVELOPMENT_PLAN.md).

**Current baseline:** navigation, focus/Back/Home, quiet galaxy comparison,
curated name search, contextual inspection and the explanatory Guide already
exist. This is not a blank-shell implementation. The next design slice follows
the [visual exploration and learning delivery plan](STARMAP_EXPERIENCE_DELIVERY_PLAN.md):
review Home/M31/Great Attractor first, finish the find–approach–orbit–return
journey, add short contextual discoveries, then expose deeper investigation
on request. Keep the [scientific backlog](STARMAP_GALAXY_SCIENCE_DELIVERY_PLAN.md)
behind that hierarchy. Extend existing controls rather than adding all nine
prototype screens or another production frontend at once. See the
[implemented/partial/missing review](STARMAP_CURRENT_APP_REVIEW.md).

**Desktop layering clarification (owner feedback, 2026-12-29):** Explore is the
immediate experience; understanding and investigation progressively reveal
information around the same scene. Do not turn the architecture/profile diagram
below into a mandatory mode chooser, persistent navigation rail or permanently
open set of panels. Start with the canvas and a few familiar actions. Keep full
source evidence one action from the relevant Information/Data entry, while
concise visual-assumption labels and required credits remain readable. The
blueprints and scientific requirements below are retained in full; their
controls are contextual, not a simultaneous default-screen checklist.

## 1. Design intent

StarMap should feel like a modern observatory instrument and an inviting science exhibition, not a dashboard full of tiny controls. Lead with the sky, the object, the landscape or the scientific evidence; reveal tools as the visitor needs them. Use a single recognisable visual language from a school tablet to a university workstation and a public gallery. Do not copy an existing proprietary astronomy application.

Principles:

1. **Wonder first, evidence always:** immersive imagery and actual data, with clear source and model status.
2. **Orientation before motion:** location, scale and time always recoverable; no unexplained camera jumps.
3. **One obvious next action:** each context has a prominent action without blocking free exploration.
4. **Progressive depth:** plain-language summary first, optional quantitative and research tools.
5. **Scientifically honest visuals:** exaggerated sizes, interpolated routes, composite images, uncertain locations and simulations have persistent textual indicators.
6. **Accessible by design:** alternative interaction and content delivery, not a separate inferior experience.
7. **Fast and forgiving:** response feedback, undo, reset, deterministic fallback and no dead ends.

## 2. Audience and delivery profiles

| Profile | Primary experience | Required controls |
|---|---|---|
| Walk-up visitor | Immediate discovery in 30 seconds; 1–3-minute journeys | Large touch choices, Home, Back, Pause, More |
| Family/group | Explore together, read from a distance, switch roles | Shared screen, simple language, captions |
| School learner | Guided inquiry, practice and concrete variables | Lesson steps, prediction, data table, reset, hints |
| Teacher / facilitator | Set up and guide a session | Preset, step navigation, reveal, timing, exports |
| Adult learner | Self-directed narrative, optional depth | Search, tours, bookmarks, glossary |
| University / scientist | Reproducible analysis | Frames, filters, uncertainties, provenance, datasets, export |
| BCO astronomer | Live guided show and controlled audience view | Private cue list, preview, transitions, emergency static scene |

Profiles adapt controls and typography; they should use the existing Explorer, Education, Experiment and Scientific engines. Public Kiosk and Presenter are delivery profiles, not separate physics applications.

## 3. Information architecture

```mermaid
flowchart TD
    Start[Home / discover] --> Sky[Explore the sky]
    Start --> Learn[Learn]
    Start --> Missions[Space missions]
    Start --> Lab[Experiment]
    Sky --> Levels[Scale: surface to cosmic web]
    Sky --> Search[Object search]
    Learn --> Audience[Public / School / University]
    Audience --> Lesson[Lesson or tour]
    Missions --> Timeline[Mission timeline and counts]
    Timeline --> Rover[Rover replay]
    Lab --> Scenario[Read-only baseline plus sandbox]
    Search --> Inspector[Object inspector]
    Lesson --> Inspector
    Rover --> Inspector
    Scenario --> Data[Measurements and export]
    Inspector --> Data
```

Global: Home, search, current location/scale, time, Help, accessibility and profile switch (where authorised). Deep links to scene presets use stable IDs and version; reopening a lesson restores camera/time/settings only with explicit permission in a private environment.

Primary navigation labels should be plain: Explore, Learn, Missions, Experiments. Scientific tools appear when requested. Avoid redundant headings, promotional badges, decorative numbering, persistent onboarding, or repeated facts.

## 4. Visual identity and design tokens

Suggested original StarMap visual direction: deep midnight navy science canvas, subtle cool surfaces, luminous but restrained cyan interactive highlights and amber for model warnings. Photorealistic planet textures and terrain sourced from scientific archives where possible; distinguish explanatory art or false-colour images from calibrated observations. Avoid generic galaxy backgrounds behind controls, excessive glow and tiny star-like labels.

| Token | Proposed value / role |
|---|---|
| Canvas | #070D19 dark observation background |
| Panel | #111C2E; opaque where legibility is required |
| Raised panel | #1A2940 |
| Primary text | #F3F6FB |
| Secondary text | #B9C9DB |
| Interactive accent | #70D8F3 (dark text on filled accents) |
| Measured/observed cue | #8FD9B6 + solid line and word |
| Inferred cue | #FFD18A + dashed line and word |
| Modelled/synthetic cue | #C3B4FF + dotted line and word |
| Unknown/no data | #A9B4C4 + hatched mask and word |
| Destructive/reset warning | #FF9C9C + explicit text, not colour alone |

Verify actual contrast for text, focus states, borders, overlays and chart marks in implementation; these are starting palette values, not a tested compliance report. Use a legible humanist sans-serif (e.g. system font or licensed Inter), tabular numerals for measurements, and properly typeset mathematics. Desktop candidate: 16–18 px body, 24–32 section titles, 12–14 px secondary only when readable. Touch gallery: candidate 22–28 px body, 40–64 px title, at least 60×60 logical-pixel hit areas and adequate physical spacing. Auditorium text sizes must be selected by back-row legibility and actual resolution, not desktop CSS. Use 8 px spacing grid, consistent 8–12 px corners; scientific graphs remain clean and high-contrast. Motion transitions 150–250 ms for controls; longer camera journeys user-controlled and interruptible. Reduced motion replaces flights with fades or immediate scene jumps.

## 5. High-priority screen blueprints

Wireframes are content/interaction contracts, not final artwork. Layout panels can collapse. All scenes include a Home action and reset; use clear icon+word controls rather than unlabeled icons for novices.

### A. Explorer desktop / tablet

```text
┌──────────────────────────────────────────────────────────────────┐
│ StarMap    Explore  Learn  Missions  Experiments     Search · Help │
│ Earth > Solar System > Mars          Physical scale  |  Home       │
├───────────────────────────────────────────────┬──────────────────┤
│                                               │ MARS             │
│         PRIMARY 3D SCENE                      │ planet · observed│
│         planet / orbit / selected target      │ [source image]   │
│                                               │ Gravity 3.7 m/s² │
│    scale bar · compass · selected label       │ Compare          │
│                                               │ Explore surface  │
│                                               │ Missions · Data  │
├───────────────────────────────────────────────┴──────────────────┤
│ [Back] [Play/Pause] [−]  UTC date/time  [+]  Speed   [Reset time]  │
└──────────────────────────────────────────────────────────────────┘
```

Canvas is the main attraction. Inspector on selection; no empty permanent fact panel on small screens. Time bar shows what is being changed: reference UTC date, historical mission replay sol, light-cone lookback or sandbox time. Never use a single date scrubber to imply all frames represent simultaneous cosmic history. Search supports scientific names, aliases, missions and learning topics; results show category and location. Camera navigation: drag orbit, zoom, pan, explicit Focus and Back. Touch/pointer and keyboard alternatives; do not require gesture-only actions. Place object labels with priority and collision avoidance.

### B. Rover historical replay / engineering lab

```text
┌──────────────────────────────────────────────────────────────────┐
│ Mars > [mission] > [site]      ARCHIVED REPLAY · through Sol [N]  │
├─────────────────────────────────────┬────────────────────────────┤
│ 3D TERRAIN                          │ TOP-DOWN ROUTE MAP          │
│ selected waypoint and rover pose    │ ━━━ measured waypoints    │
│ terrain elevation, horizon          │ - - interpolated segments │
│                                     │ ··· hypothetical route   │
│ [Terrain / Rover / Source image]    │ [legend] [centre]          │
├─────────────────────────────────────┴────────────────────────────┤
│ Sol [previous] [play/pause] ═════ [next]     [Evidence] [Sandbox]  │
│ Cumulative distance · Elevation · selected waypoint/uncertainty  │
└──────────────────────────────────────────────────────────────────┘
```

Synchronized 2D and 3D selection; map route line styles communicate status. Add accessible list of waypoints and keyboard previous/next. Evidence drawer has timestamp, exact source record, picture and location uncertainty. No map tiling implies resolution beyond source; unknown slopes/poses read Not available. Sandbox is a separate state with a distinct persistent banner, independent reset and a comparison table with units. Never overwrite historical route.

### C. Mission atlas

```text
┌──────────────────────────────────────────────────────────────────┐
│ Missions to Mars    [year range] [agency] [type] [status] [Reset] │
│ [Launch attempts ▼]  [COUNT]     as of [date] · What is counted?  │
├─────────────────────────────────────┬────────────────────────────┤
│ Timeline: launch / arrival / outcome│ Selected mission            │
│ grouped by decade or type           │ spacecraft list / evidence │
│ accessible table available          │ events / discoveries        │
│                                     │ [Replay if available]      │
├─────────────────────────────────────┴────────────────────────────┤
│ [Compare selected] [Sources] [Export filtered records]            │
└──────────────────────────────────────────────────────────────────┘
```

Counts are derived from versioned registry queries. Clicking a count drills into the rows counted; show definitions, filters, data version and as-of date. Distinguish launches, spacecraft, successful arrivals and landings. Never imply success just because launch occurred. If no archived trajectory exists, offer documented events with optional labelled illustrative trajectory.

### D. Lesson / experiment

```text
┌──────────────────────────────────────────────────────────────────┐
│ Learn > Junior Cycle > Seasons             Step 2 of 5 [Exit]     │
├───────────────────────────────────────────────┬──────────────────┤
│ Earth/Sun view and labelled illumination      │ PREDICT          │
│ synchronized local horizon or data table       │ Which date has   │
│                                               │ more daylight?   │
│ date control / tilt (sandbox only)             │ [June] [Dec]     │
│ current date / latitude / model indicator      │ [Check] [Hint]   │
│                                               │ [Record result]  │
├───────────────────────────────────────────────┴──────────────────┤
│ [Back] [Reset experiment]        [Measurements]       [Next]       │
└──────────────────────────────────────────────────────────────────┘
```

Sequence: question, prediction, manipulation, evidence, explanation, transfer. Accept multiple forms of evidence (diagram, written explanation, table, spoken response where appropriate). Show the next action without preventing exploration. Reveal hints in layers: prompt → concept → worked analogue → practice check. Do not provide completed assessment submissions. Preserve learner decisions locally where appropriate and allow clear/reset.

### E. Scientific view

Use large primary plot/scene plus an optional inspector with frame, unit, epoch, dataset version, quality flags, uncertainty and selection mask. Provide a filter drawer, multi-object comparison, table, linked plot/scene brushing (with keyboard equivalents), calculation tool and export. Every plot has axes, units, definition, source and uncertainty/quality legend as applicable. No decorative gauges. Offer CSV/Parquet/FITS as appropriate, query/parameter manifest, reproducible Python snippet and data licence. Scientific tasks must run independent of the tutor.

### F. Public kiosk home

```text
┌──────────────────────────────────────────────────────────────────┐
│                       EXPLORE THE UNIVERSE                       │
│ [ Tonight in Cork ]  [ Drive a Mars rover ]  [ Walk through time ]│
│ [ Earth & Moon    ]  [ Discover alien worlds] [ Beyond the stars ]│
│       Full-bleed unobtrusive scene, legible overlay, one tap start │
│                      [Accessibility] [Language]                  │
└──────────────────────────────────────────────────────────────────┘
```

Six launch choices are a maximum proposal for a large touch screen; validate at the venue and reduce to three on smaller screens. No login, keyboard requirement or unsolicited audio. Each launch opens a bounded scene with an obvious interaction and Home. Auto-reset to home only after inactivity warning and grace period; accessible extended-time control. Idle attract loop cannot trap a visitor.

### G. Presenter console and audience output

Presenter's separate private view: queue, selected cue, small preview, time, scene status, actual audience state, pause, show notes, accessibility toggle, previous/next, static fallback. Audience screen: immersive full scene with only concise labels, context, units and provenance/model markings essential for understanding. Keep admin credentials, notifications, unreviewed content, notes and technical diagnostics off the public screen. Local presenter can recover even if network/AI fails. See [BCO exhibition plan](STARMAP_BCO_EXHIBITION_PLAN.md).

## 6. Core interactions and state contracts

- **Focus:** object selection → inspector opens → Focus moves camera only on request in reduced-motion profile. Back returns to previous valid camera/scale/time; Home resets to profile home.
- **Scale transitions:** preserve spatial breadcrumb, target and unit. Offer Preview/Jump or Flight; never change physical units silently. Distinguish physical scale from illustration.
- **Time:** pause/play, speed presets, step intervals, date input, Now/reset for the ephemeris; validity bounds; replay uses mission/sol; cosmology uses lookback/redshift; model epoch explicit.
- **Compare:** select two to four objects; align equal units, source and uncertainty. Avoid mixed axis magnitudes by using clear alternatives/scale choices and tables.
- **Scientific provenance:** one action from selected record to source details; public view has concise status and source credit; research view includes full version/frame and uncertainty. No data never renders as zero.
- **Learning:** scene preset initializes read-only baseline; sandbox created on first parameter edit; undo and reset return to defined starting values; measurements include inputs and model version.
- **AI tutor:** optional, collapsed initially, explicit actions and previews for scene/time changes. Ground answers in approved data/lessons, show citations, never require AI for controls. No unmoderated chat on an unattended public exhibit.
- **Feedback:** immediate loading state with cancel, stage and progress when measurable. Recoverable errors offer retry/offline alternative. Don't trigger long fetches by hover. Render low-resolution fallback on slow devices.

### Illustrative scene contract (to evaluate against current implementation)

```yaml
scene_id: mars-rover-replay
profile: kiosk
camera: {preset: landing-site-overview, transition: reduced-motion}
frame: mars-fixed-documented-version
time: {kind: mission-sol, value: 100, validity: dataset-defined}
source_manifest: rover-traverse-versioned
selection: {object_id: rover, waypoint_id: null}
layers: [terrain, observed-waypoints, interpolated-route]
science_status: observed-and-inferred
sandbox: false
```

Separate science, scene, presentation and learner session state. Permissioned commands for select, focus, set-time, toggle layer, measure, start sandbox and load preset; deterministic validation before execution. Presenter queue references approved scene/asset versions. Avoid mixing public session state with private operator state.

## 7. Accessibility and learner inclusion

Target WCAG 2.2 AA for applicable web interfaces and verify native/touch equivalents. At least 4.5:1 normal text contrast / 3:1 large text; visible focus and non-text contrast; meaningful names, logical tab order and no keyboard trap. Aim for ≥44 px target size in ordinary interfaces and ≥60 logical px on public kiosks; verify physical target size and reach in situ. Provide keyboard and alternative button equivalents for drag, pinch, wheel and scrubber; accessible native controls for scene objects. Do not rely on colour alone, time pressure, sound or precise hand movement. Supply text/chart/table alternatives to scientific 3D content, captions/transcripts, reduced motion, adjustable type size, optional audio with user control, and pause on animated content.

Use CAST Universal Design for Learning: multiple means of engagement, representation, action/expression. Include contrast-tested non-digital worksheet and static exhibit companion. Provide age-appropriate language, optional English/Irish localisation after review, and inclusive language. A kiosk timeout must be adjustable and must offer a warning and extension. Do not collect location from visitors by default; Cork preset is venue context.

Exhibit installation requires physical accessibility assessment: actual reach, seated sightline, glare, audio, circulation and alternative access routes. WCAG alone does not establish museum accessibility.

## 8. Performance, resilience and design validation

Proposed pilot targets, to benchmark on agreed hardware:

| Metric | Initial target |
|---|---|
| Visible response to local interaction | Under 100 ms p95 |
| Locally cached home usable after launch | Under 3 seconds on pilot hardware |
| Cached lesson/scene transition | Under 2 seconds or immediate progress/static preview |
| Desktop/kiosk 3D interaction | 30 fps minimum target, 60 preferred; lower-detail fallback |
| Presenter show | No visible sequence-breaking stall during rehearsed 20-minute show |
| Public kiosk unattended soak | 8-hour session without unrecoverable crash; automatic restart to approved home |
| Accessibility | Keyboard/touch and nonvisual equivalent verified for core workflows; WCAG review |
| Visitor discovery | At least 80% of pilot visitors start a first experience without staff help within 30 seconds (proposed success metric) |

Measure frame time, peak memory, asset load, dropped frames, offline state and restart on target screens. No requirement to download whole Gaia/Euclid releases to a gallery computer. Progressive LOD, local caching, deterministic snapshots, lower-resolution assets, prioritised prefetch and data budgets are key. Document all performance measurements and trade-offs, not just averages.

Conduct formative tests with public visitors, school learners/teachers, university students and BCO presenters (with appropriate approvals and consent). Observe findability, recovery, understanding of provenance, misinterpretations, accessibility and shared-screen participation. Proposed samples: 5–8 participants per key group per iteration where practical; not statistically representative. Avoid personal tracking by default and collect aggregate counts or anonymous observation notes only if approved.

## 9. Design deliverables and implementation handoff

1. Confirm asset licensing, concept direction and existing StarMap render/input capabilities.
2. Create high-fidelity original mock-ups of the seven blueprint screens in relevant aspect ratios; review with BCO, educators and accessibility users.
3. Prototype navigation and two pilot learning interactions with test fixtures.
4. Build a reusable component library: object card, provenance marker, timeline, scale breadcrumb, compare view, graph/table, accessible control, lesson step, mission counter, route map and presentation queue.
5. Implement and test the native desktop profile first. Evaluate native theatre output, and only later tablet/web/public-touch profiles, independently.
6. Validate performance, accessibility, scientific clarity and visitor flow; release only reviewed content.

No frontend framework or final visual artwork has been selected in this document. Keep public/gallery configuration independent from development environments. Review the team's current native Rust renderer and rover integration before adopting any new UI/GPU toolkit. Preserve the Python BCO1 demo as reference.

## 10. References

- [WCAG 2.2](https://www.w3.org/TR/WCAG22/) — applicable web accessibility baseline.
- [CAST Universal Design for Learning Guidelines](https://udlguidelines.cast.org/) — inclusive lesson design.
- [BCO Star Show](https://www.bco.ie/plan-your-visit/star-show/) and [BCO visit information](https://www.bco.ie/plan-your-visit/) — real venue context.
- [Lesson library](STARMAP_LESSON_LIBRARY.md) and [BCO exhibition plan](STARMAP_BCO_EXHIBITION_PLAN.md) — proposed learning and delivery requirements.

## High-fidelity design study

A standalone [interactive UI prototype](ui-prototype/README.md) now implements nine reviewable screen designs and sample interactions, including the BCO public exhibit and a separate presenter/audience display. Its assets and science fixtures are illustrative/synthetic; it is not integrated into the scientific engine. See the prototype README for testing limitations and production hand-off.
