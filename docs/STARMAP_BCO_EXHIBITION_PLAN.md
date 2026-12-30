# StarMap — MTU Blackrock Castle Observatory Exhibition and Presenter Plan

**Status:** Proposed BCO pilot; no venue approval, installation survey, hardware access or deployment assumed  
**Reference date:** December 2026  
**Related:** [Programme roadmap](STARMAP_PROGRAMME_ROADMAP.md) · [Solar System/education](STARMAP_SOLAR_SYSTEM_AND_EDUCATION_PLAN.md) · [Lesson library](STARMAP_LESSON_LIBRARY.md) · [UX/UI design](STARMAP_UX_UI_DESIGN_SPECIFICATION.md)

**Implementation priority:** local native Rust desktop application first; BCO touchscreen and web delivery are later optional deployment profiles. Start any BCO demonstration with a staff-operated local flat display. See [native Rust development](STARMAP_NATIVE_RUST_DEVELOPMENT_PLAN.md).

**Local baseline / sequence update (2026-12-29):** the native desktop explorer,
galaxy Guide and local Mars driver already provide reusable components; full
Mars journeys currently have a hybrid webview host. No native BCO presenter /
audience workflow or venue deployment has been established by this review.
Complete the [visual galaxy experience and contextual learning](STARMAP_EXPERIENCE_DELIVERY_PLAN.md)
first, with scientific tools revealed on request. The simple visual journey
and short discoveries may supply later reviewed show presets; a full research
export workflow is not a prerequisite for designing a public story. Neither
the HTML prototype nor existing screenshots establishes venue readiness. See [current application review](STARMAP_CURRENT_APP_REVIEW.md).

## 1. Opportunity at BCO

MTU Blackrock Castle Observatory (BCO), Cork, is a public science centre and active research observatory with education and outreach at its core. Its published visitor offer includes Ireland in Space, interactive exhibition experiences, guided Star Shows and school workshops. The Star Show normally uses a planetarium dome, with theatre substitution for some access or larger group needs; BCO describes a typical 20-minute show and 10-minute Q&A. Second-level activities include a Moon workshop, Modelling the Universe and the Transition Year Ups and Downs engineering workshop. These are existing offerings, not new activities we are claiming BCO has adopted.

StarMap should complement the established programme through a consistent scientific scene engine that works as an unattended public exhibit, a presenter-controlled show, a workshop lab and a portable outreach experience. It does not need to replace existing presentation software, exhibitions or telescopes.

Sources: [BCO About](https://www.bco.ie/about/), [Star Show](https://www.bco.ie/plan-your-visit/star-show/), [Second Level Activities](https://www.bco.ie/second-level-activities/), [Education](https://www.bco.ie/education/), [Exhibitions](https://www.bco.ie/exhibitions-events/), [Visit information](https://www.bco.ie/plan-your-visit/). Venue details are subject to change; confirm with BCO staff before planning delivery.

## 2. Exhibition modes

| Mode | Audience | Interaction / typical duration | Output |
|---|---|---|---|
| Attract | Passers-by | Silent, optional captioned scene loop; 30–60 s | Gallery display |
| Self-service kiosk | Individual, family, school group rotation | Choose and interact; 1–3 min per topic | Touch display or accessible alternative controls |
| Ambient universe | Visitors moving through a space | Slow, readable autonomous tour; 3–5 min loop | Large non-touch wall display |
| Astronomer-led show | Public group | Operator chooses scenes, 20 min + 10 min Q&A | Theatre main screen; dome only after technical compatibility test |
| Guided laboratory | School / university group | Facilitated 40–90 min, or longer university lab | Classroom projection and optional shared devices |
| Outreach / remote | Schools, adult learners | Portable cached lessons, web/desktop playback | Laptop/projector or remote display |

Public profiles use approved content, no login and no unrestricted AI chat. The presenter can adapt pace, select content and answer questions while the audience view remains uncluttered. Use the same scene presets, provenance and experiment definitions in all profiles.

## 3. Visitor journey and content

The proposed experience starts locally and expands outward, making the cosmos relevant to everyday life in Cork.

1. See an attractive view of the night sky over Cork. A short prompt invites the visitor to explore.
2. Select a bounded experience (one tap). Show the central object and one meaningful action within seconds.
3. Manipulate one variable or discover one piece of evidence.
4. Show a short, plain-language takeaway and optional deeper view.
5. Offer Home, another topic, or optional QR link to a reviewed lesson on a personal device. The QR is never required to finish and is not tied to visitor identity. No personal phone tracking.

### Public experience cards (initial set)

| Experience | Duration | Visitor action | Learning takeaway |
|---|---:|---|---|
| Tonight in Cork | 2 min | Select time and a visible target | The sky changes with observer and time; model visibility is not weather |
| Earth and Moon | 2 min | Move through lunar phases or compare seasons | Illumination and geometry explain predictable events |
| Drive a Mars rover | 3 min | Replay real route, choose an alternative segment | Terrain and engineering constrain exploration |
| Journey to Mars | 2 min | Scrub historical mission timeline; change count definition | Launches and spacecraft are not the same |
| Alien worlds | 2 min | Change transit geometry and inspect light curve | Exoplanets are often inferred from evidence |
| Beyond the stars | 3 min | Zoom from Solar System to local stars, dust and galaxies | Distances, observed data and model coverage differ by scale |

Prioritise fully validated scenes over promising all six at launch. A kiosk route always ends with an explicit optional return home and never traps the visitor in a simulation. Design to be understandable from a single still image if motion is disabled.

### Flagship Mars exhibit storyboard (3 min)

| Time | Screen | Interaction / narration |
|---|---|---|
| 0:00–0:25 | Earth to Mars overview | Choose named rover; zoom jump or controlled flight |
| 0:25–1:05 | Landing site and route overview | Follow the actual route; show dated sol, recorded points and interpolation |
| 1:05–1:50 | Terrain with two candidate paths | Which would you choose? Compare slope and distance under illustrative constraints |
| 1:50–2:30 | Archived imagery/waypoint | Show why the mission reached this location; explain documented science goal |
| 2:30–3:00 | Mars mission timeline | Compare mission/spacecraft counts and return Home |

Use the rover currently being developed as the core of this exhibit, without assuming its data access or integration interface. An alternative route is labelled hypothetical. If terrain/route registration or quantitative metrics fail validation, show a sourced static map, verified waypoints and no unsupported calculation. This is not a connection to a live rover.

## 4. Presenter-led BCO Star Show concept

Proposed title: **From Cork to the Edge of the Observable Universe**. Designed to fit BCO's existing show format, not a confirmed new booking.

| Cue | Time | Audience scene | Presenter prompt |
|---|---:|---|---|
| 1 | 0–3 min | Cork night sky at selected date/time | What can we see tonight? Rotate sky or select a visible target; note weather dependence |
| 2 | 3–6 min | Moon and Earth orbit | Why does the Moon change shape? Predict/compare viewpoint |
| 3 | 6–10 min | Mars and actual rover traverse | How do scientists choose where to drive? Show real data, then an optional hypothetical route |
| 4 | 10–13 min | Sun, neighbouring stars and exoplanet | How do we detect things we cannot see directly? |
| 5 | 13–16 min | Milky Way and interstellar dust | Explain why dust hides stars, show observed/inferred layers |
| 6 | 16–20 min | Local Group, galaxy surveys and cosmic web | How does light travel let us see the past? Label simulation vs surveys |
| 7 | 20–30 min | Q&A, selected scene or static sky | Presenter follows audience questions, then returns to Cork |

Each cue includes a primary question, two approved facts, a source credit, one interaction and a fallback still or static graph. Provide full script, optional narration and caption text in a versioned show package. The show may be paused at any cue; no mandatory auto-flight speed. Add alternative shorter 5-minute and 10-minute versions using fewer stops, not accelerated narration.

### Presenter and display separation

```mermaid
flowchart LR
    O[Private operator console] -->|Approved scene and cue commands| S[Local scene state service]
    S --> A[Audience renderer]
    S --> P[Operator preview and current state]
    C[Cached reviewed media and data] --> S
    C --> A
    F[Local fallback images and script] --> A
    R[Optional source/network updates] --> C
```

Audience renderer displays the scene, scale, time, essential labels and source/model disclosure. Presenter console has preview, next/previous, cue list, notes, timer, pause, Home, static fallback, reduce-motion, mute, and visible status of the public output. Provide one reliable manual recovery control. Operator state is not public; do not mirror OS notifications or the control console. For network loss, continue local approved content. On disconnect, audience holds the last safe scene or fades to an approved static card.

### Dome versus flat display

Start with flat-screen/theatre output and test projector refresh, resolution and legibility. Dome output is a later rendering adapter (e.g. fulldome fisheye, warp/blend or venue-supported media interface), not a stretched desktop screen. Confirm dome geometry, projector setup, playback standards, existing software and operator workflow directly with BCO. A separate private monitor is required for cues. Test horizon orientation, seam, image clipping, audience comfort, text placement and emergency fallback; if incompatible, use theatre mode. Avoid rapid roll, high-speed full-field motion, flashing or disorienting zoom. Offer equivalent flat-screen content for visitors who cannot use a dome.

## 5. School programme integration

| Existing or proposed workshop context | StarMap support | Suggested activity |
|---|---|---|
| Existing Moon workshop | JC-03 | Synchronised orbital/observer views, phase prediction, actual sky when conditions permit |
| Existing Modelling the Universe | JC-01, JC-05 | Scale journey, expanding-grid model and redshift evidence |
| Existing Ups and Downs (TY) | TY-01 as complementary activity | Mars terrain trade-offs and engineering inquiry; not a replacement for existing physical rocket/lander activity |
| Proposed Solar System workshop | JC-02, JC-04 | Seasons in Cork, gravity and planetary comparisons |
| Proposed Leaving Cert lab | LC-01, LC-02 | Real orbital data, graphs and satellite modelling |
| Proposed university technical session | U-02, U-03, U-04 | Real rover route engineering, attenuation, galaxy datasets |
| Adult public programme | AD-01–03 | Night sky, exoplanets, cosmic scale, mission history |

### Example 75-minute second-level visit module

- 0–8: welcome, accessibility and science question; show Cork-to-Mars scene.
- 8–20: explain a real route and inspect source imagery.
- 20–40: pairs plan an alternative route on two to four shared stations or on paper.
- 40–55: compare evidence and share results on presenter display.
- 55–65: connect with mission history and engineering trade-offs.
- 65–75: exit ticket and takeaway lesson link.

Adjust group size and station count with BCO education staff rather than assuming published tour capacity is suitable for this configuration. Include a printed alternative and educator notes. No formal assessment substitution. Pre-visit: optional classroom question. Post-visit: downloadable worksheet, source table and optional extension. Museum activity can be valuable without compulsory account or homework.

## 6. Irish identity and local relevance

Start with time/date and a Cork sky preset, not a demand for visitor GPS. Explore the Irish connection to astronomy: Newgrange and solar alignment, Dunsink, Birr's telescope and Ireland's contemporary space work. Use vetted history and asset sources; align with BCO's Ireland in Space theme rather than duplicate it. Connect to Alien Worlds where appropriate. Any BCO logo, co-branding, institution name placement or interpretation content must be approved by venue owners.

Possible local observation extension: if BCO staff choose to connect approved observatory imagery, expose a read-only gallery or dated observation feed. Label acquisition date, instrument, wavelength and processing; when unavailable, show archival images explicitly. StarMap must not operate a real telescope, observatory dome, public infrastructure or rover from a public display.

## 7. Physical installation choices (site survey required)

| Option | Suggested purpose | Open decision |
|---|---|---|
| Large horizontal/vertical touch display | Walk-up experience | Screen size, display orientation, stand, accessible reach and viewing distance |
| Large non-touch display / wall projection | Ambient loop, overflow or group viewing | Mounting, glare, audio, cable routes, crowd flow |
| Theatre dual-output | Public show and classroom | Main display resolution/refresh, operator station, control path |
| Dome adapter | Optional immersive show | Existing projection system, warping, media interfaces, calibration |
| Portable laptop/projector | Outreach and workshops | Offline content pack, controls, device power and transport |

Candidate single-station hardware: modern local GPU-capable PC or existing compatible workstation, SSD, touch/keyboard/trackball alternatives and separate staff access. Determine specifications by measured scene load, resolution, memory and thermal tests, not assumed procurement. Validate cooling, electrical/network and physical installation with venue IT/facilities, including any heritage-building restrictions. No budget or procurement has been authorised.

Accessibility: seated and standing reach, clear circulation, alternative flat-screen experience, high-contrast large text, captions, no mandatory audio, reduced motion, nonvisual/static equivalents, accessible button alternatives for pinch/drag. BCO itself notes constraints in historic roof/fort access; design a comparable experience in an accessible area in consultation with staff. Consider ambient sound and glare during actual operating conditions. No forced VR/headset is required.

## 8. Operational and technical architecture

### Local-first distribution

- Package versioned scene presets, low/high LOD media, source manifests, lesson variants, fallback stills, fonts and narration/captions.
- Use automatic integrity checks and activate only validated, approved content packs; keep last-known-good local pack.
- Fetch catalogue/media updates in staff-approved maintenance windows; no dependence on live external service for the public home, Mars replay or scheduled show.
- Use local IPC/service or a restricted local network for separate display and presenter endpoints. Authenticate staff controls and bound accepted commands; no remote administration exposed to public visitors.
- Kiosk OS session restricts application switching, public filesystem and external browsing. Staff can exit through an authorised maintenance route. Keep keys, tokens and diagnostics off public devices.
- Watchdog restarts on failure into approved Home; network/offline banners only if relevant. Preserve private staff defaults separately from visitor session.
- Do not store visitor identities, voice, faces or precise location by default; no unreviewed visitor input shown on main display. Aggregate usage metrics only with venue-approved policy; avoid collecting personal data from children.

### Kiosk state machine

```mermaid
stateDiagram-v2
    [*] --> Attract
    Attract --> Home: Touch or accessible input
    Home --> Experience: Choose
    Experience --> Home: Home or end
    Experience --> IdleWarning: Inactivity
    IdleWarning --> Experience: Continue
    IdleWarning --> Home: Grace period expires
    Home --> Attract: Idle
    Experience --> SafeFallback: Scene error
    SafeFallback --> Home: Recover
```

Initial timeout proposal: after 90 seconds of actual inactivity, offer a 20-second warning with Continue; adjustable longer duration for accessibility or staff activity. Do not reset while active input, a guided replay or accessibility extension is in progress. Rehearse reset paths: clear selected objects, sandbox, transient learner input and tutor history; keep staff settings. Silent ambient mode by default; optional user-initiated sound has clear controls and captions. Safe fallback if data unavailable: cached annotated still, static fact table and Home.

### Maintenance workflow

| Frequency | Staff action |
|---|---|
| Opening | Launch approved pack; check display/audio, local scene readiness, date/time, high-contrast and reset |
| Before a show | Preview cue list, verify cached assets and static fallback, confirm local observer date/target choices |
| Throughout day | One-action Home/restart, switch to low-detail/profile fallback if needed |
| Closing | End sessions; safe shutdown; retain only operational/aggregate metrics if approved |
| Periodic update | Stage new version, science/education QA, rehearsal, sign-off, rollback test, activate in maintenance window |

Assign ownership: StarMap development team (engine/integration), BCO education team (lesson/interpretation review), astronomy/science reviewers (facts, source validation), venue IT/facilities (installation, networks, safety and support), designated presenter team (show operation and scripts). Proposed responsibilities subject to agreement; no staff commitments made.

## 9. Pilot and acceptance criteria

### Stage A — discovery and concept review

Meet BCO education, astronomy, visitor experience, accessibility and IT/facilities representatives. Walk the gallery, theatre and dome if appropriate. Measure viewing distances, physical access, screen/interface capability and existing workflow. Agree first exhibit location, approved content, brand treatment, safety, maintenance, budget and evaluation plan. Validate whether a complementary rather than replacement integration is desired.

### Stage B — low-risk demonstrator

Use existing development workstation and flat display. Demonstrate validated Cork sky, Moon phase or seasons, current Mars rover replay, and local mission timeline. Include a 20-minute presenter rehearsal and one teacher-reviewed activity. No installation commitment; iterate screen layouts with visitors/staff.

### Stage C — supervised pilot

After the native desktop demonstration and venue approval, deploy an approved cached pack on agreed theatre output and, only if separately approved, a later kiosk. Test with public visitors and small school groups; observe accessibility and comprehension. Compare teacher feedback, usability observations and operational burden. Establish actual hardware/performance thresholds.

### Stage D — exhibition readiness

Approval required for public launch, content, asset attribution, physical access, institutional IT and safety. Test recovery, offline behaviour, data retention and operator training. Only then consider unattended operation and dome adaptation.

### Proposed measurable gates

- Visitor starts first meaningful interaction in under 30 seconds for at least 80% of formative pilot participants (target, not measured result).
- At least 80% of observed pilot users can return Home unaided; accessibility alternatives usable with target users.
- A visitor can state one takeaway and distinguish measured from modelled route in a short anonymous exit question; set comprehension target with educator.
- Each approved exhibit shows source/time/scale and model status as appropriate.
- One-hour offline test retains all pilot experiences; 8-hour unattended soak on agreed device, restart to approved home after simulated crash.
- Presenter rehearses full 20-minute programme plus Q&A without internet and can recover to a still within 3 seconds of invoking the local fallback (candidate target).
- All display output and text are legible at actual back-row/standing/seated positions; no uncontrolled full-field motion or staff UI leak.
- Real rover route alignment and count fixtures pass scientific acceptance tests; no unverified mission outcomes or missing-data estimates.
- Teacher/education partner signs off lesson mapping and practical learning activity. No claim of BCO adoption until approval.

## 10. Decision log and open items

- Which existing BCO1 modules and Mars rover components should be reused? Source code/interface audit required.
- What are the actual theatre, gallery and dome screen dimensions, resolution, input devices, supported render formats and available hardware?
- Which exhibition location, visitor age range, supported languages and accessible alternatives are priorities?
- Which three public scenes and two education activities are the minimum pilot pack?
- What are BCO's content approval, asset/licensing, IT, visitor data and safety policies?
- Who owns operations and maintenance, and how will updates be approved?
- What hardware/resource budget and deployment timeline are authorised?

This plan proposes a BCO-specific delivery profile and pilot, not completed software, confirmed venue requirements or an approved installation. It is intentionally designed to preserve existing scientific and educational programmes while adding a reusable StarMap experience.

## Interactive design preview

The [StarMap interface prototype](ui-prototype/README.md) includes a touch-oriented six-journey exhibit home, experience detail and takeaway screens, private show cue console and audience preview. This is a local flat-screen concept without instrument control or approved venue installation. Review with BCO before choosing the hardware, physical typography, branding or dome adapter.
