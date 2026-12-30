# StarMap — Native Rust first: development architecture and delivery plan

**Status:** Native Rust direction confirmed; revised against the active local application. The remaining delivery work is proposed, not declared complete.  
**Date:** 2026-12-29  
**Related:** [Programme roadmap](STARMAP_PROGRAMME_ROADMAP.md) · [UX/UI design](STARMAP_UX_UI_DESIGN_SPECIFICATION.md) · [BCO exhibition](STARMAP_BCO_EXHIBITION_PLAN.md) · [Visual interaction reference](ui-prototype/README.md)

**Project-wide staging:** follow the [comprehensive update plan](STARMAP_STAGED_PROJECT_UPDATE_PLAN.md)
for delivery order, release milestones and implementation packages. This
document defines the native platform and architectural constraints. Existing
E/G identifiers remain local to the experience/scientific specifications.

## 1. Decision

Stage 1 is a native Rust application running on the team's local development machine, controlled with a mouse and keyboard. Build an inviting visual desktop experience with contextual learning and optional scientific depth before considering web migration, touchscreen deployment or a public exhibition rollout. The existing HTML prototype is a design reference and interaction study only: do not port its JavaScript implementation, adopt a webview just to reuse it, or introduce a web server as a production dependency.

Retain the existing Python BCO1 demonstration and data preparation utilities as reference and validation tools. The local review now confirms the root Cargo workspace: `starmaps-core`, `starmaps-catalog`, `starmaps-app` and `starmaps-db`. The active app uses eframe/egui 0.33.3, wgpu 27.0.1 and Metal on the development Mac. Use this workspace, not the historical `rust_code/` experiments, for continued production work. Do not move crates or independently reimplement the active app.

The upstream-only review could not see these local sources: at the current review they remain untracked in Git. Prepare a reviewed source-only checkpoint and portable fixtures before substantial new development; do not stage the large dataset/cache trees. See the [current application review](STARMAP_CURRENT_APP_REVIEW.md) for implemented/partial/missing status and evidence.

The owner has selected **completing galaxy science and exploration** as the next milestone. Follow the [experience delivery plan](STARMAP_EXPERIENCE_DELIVERY_PLAN.md): visual journey first, optional short learning next, deeper investigation on request. The [scientific capability backlog](STARMAP_GALAXY_SCIENCE_DELIVERY_PLAN.md) retains the detailed research requirements. This changes delivery order and disclosure, not the shared multiscale/education/science goals.

## 2. Native architecture

Use one shared scientific domain layer and one scene/view state model so desktop exploration, research, lessons, rover replay and later BCO output all use the same validated data and models.

    Local catalogue + terrain + mission/lesson packs
                       |
        Rust ingestion / validation / indexing
                       |
          Domain models / time / frames / units
                       |
        Scene state / commands / query / provenance
                   /               \
         GPU rendering              Native UI
                   \               /
             Native desktop window

A conceptual workspace, to adapt to the existing codebase:

| Boundary | Responsibility |
|---|---|
| Domain/core | Typed coordinates, units, epochs, object IDs, physical models, provenance, uncertainties; no window or UI dependencies |
| Data | Local readers, catalogue indices, streaming and cache, dataset manifests and versions |
| Scene | Scene presets, camera, scale navigation, selection, renderable batches, time modes and level of detail |
| Renderer | Native GPU resources, picking, draw scheduling, textures, point clouds, terrain and charts |
| UI shell | Navigation, native panels, charts, object inspector, accessible input and display configuration |
| Learning/mission adapters | Lesson state, reproducible experiments, archived rover waypoints, mission registry |
| BCO output adapter (later) | Operator-led view, separate audience window, cached show cues, safe fallback without exposing staff controls |

Retain the existing eframe/egui + wgpu stack and pinned dependencies. The technical work is now to close its identified gaps in shared state/commands, text and high-DPI behaviour, accessibility, picking, offline packaging and later multi-window output—not to choose another renderer. Feature flags for other GPU/window backends do not establish tested cross-platform support. Extend module boundaries incrementally rather than beginning with a workspace reorganisation.

Native Mars terrain/driving is already implemented. Full journey playback is a separate existing WKWebView/Python-service adapter on macOS; preserve it while planning native route/terrain parity. Do not treat that adapter as completion of the native-only journey goal, or introduce more production webviews from the HTML design study. Python scientific preparation/validation remains reusable; runtime helper dependencies require explicit packaging decisions.

## 3. Native UI design hand-off

Transfer the visual tokens, scene hierarchy and interaction contracts from the HTML design study, not its platform code. Refine the existing native shell around a large astronomy canvas, local Find, dependable Back/Home and one contextual drawer. Do not add a permanent left navigation just to mirror the prototype. Start with pointer/keyboard, visible focus, reversible actions and concise scale/status cues; reveal explanations and source details on request. Support resizing, high DPI and reduced motion using native logical units. Apply the control/layout budget and four-state review in the experience plan.

| View | Initial native scope |
|---|---|
| Explorer | Local star scene, selection/picking, zoom, reset, object inspector, scientific labels |
| Scientific | Quality-filtered small catalogue fixture, plot/table, uncertainty, source and export |
| Education | One guided lesson (Moon/scale or validated orbital lab), step navigation and evidence prompt |
| Missions / rover | Existing rover engine adapter, archive waypoint replay and views of real terrain where available; separate hypothetical sandbox |
| Experiments | One small documented physical model with deterministic inputs and results |
| BCO preview | Later local desktop full-screen scene and staff-operated cue controls; no public touch or network required |

This table states product scope, not a fresh-start backlog. Explorer, catalogue
inspection, Solar System views and the local Mars driver already have working
native implementations. First review their visual hierarchy, then complete
the ordinary approach/inspection/return journey and a short contextual discovery.
Controlled native catalogue comparison, wider indexed search, multi-source
inspection and reproducible exports follow as optional tools. A sourced Guide
exists; a complete lesson/experiment runner and native presenter/audience
delivery do not. None of the table's views needs to be permanently visible.

Use synthetic/demo data only when explicitly flagged. Keep generated concept images distinct from scientific images. The HTML reference has no real catalogue or rover integration.

## 4. Local-first engineering

Follow the [MoveSpeed storage/retrieval plan](STARMAP_DATA_STORAGE_AND_ACQUISITION_PLAN.md):
authoritative stores, retained originals and bulk staging external; compact
runtime publications/pages/caches local according to measured budgets. Replace
hard-coded Samsung locations through shared versioned resolution. Verify new
format/copy/cutover and actual retrieval/refresh performance before retiring
old copies or scheduling new bulk sources. The installed-app hold still applies.

- Keep large datasets and terrain cached locally outside normal Git history; commit source manifests, source licensing, validation fixtures and ingestion instructions.
- Load only required spatial cells and levels of detail. Use double-precision domain calculations and local/render-relative coordinates where justified; avoid placing full cosmic scales into one floating-point render frame.
- Profile catalogue load, memory, VRAM, scene transitions, picking and frame times on the actual developer machine. Initial target: smooth interaction at the actual display resolution, aiming for 60 fps with a documented 30 fps lower-detail fallback. Measure rather than assume.
- Keep read-only historical replay distinct from simulation. Never present interpolated terrain/route positions as measured.
- Use small reproducible fixtures, coordinate/time/unit tests, scientific regression checks against independent reference data and a native interaction checklist with screenshots captured on the team's machine.
- Run the selected workspace's Cargo formatting/lint/test/build commands in local development once actual crate paths are known. Establish CI only after agreeing the workspace layout and hardware-independent tests.
- No mandatory cloud, browser runtime, network service, online account or live connection to a spacecraft/observatory. Log local errors and allow recovery to a safe static state.

## 5. Delivery gates

| Stage | Deliverable | Acceptance gate |
|---|---|---|
| Foundation — alongside early experience work | Source-only checkpoint, portable fixtures and stable native references where required | Source/data identity is reproducible; scientific persistence cannot silently relink objects; no setup wizard added |
| E0/E1 — visual experience | Four-state review and coherent find/approach/orbit/read/return through the existing shell | Inviting, readable scenes; basic facts first; few controls; exact return and accessible input; no Data required |
| E2/E3 — scale and understanding | Readable wide structure, bounded approach-only 3D detail, useful Places and one optional short discovery | Real-data loading/orbit/zoom checks; explained coverage; a learner understands one size/distance relationship without exports or AI |
| E4/E5 — optional scientific depth | Native controlled comparison, indexed evidence, cohorts, save/reopen/export and longer evidence exercise | Fixed comparison settings, source/count parity, reproducibility and performance; default exploration remains quiet |
| Later — domain and demonstration | Native Mars journey parity/next reviewed lesson or dust pilot; later staff-operated BCO demonstration | Reuse existing assets/engine; content, offline behaviour, accessibility and venue review appropriate to scope |
| Future — deployment choices | Evaluate web and touch/kiosk separately | Explicit target, scope, cost, accessibility, performance and distribution decisions; no automatic migration |

Web migration is a later decision, not a commitment to WASM or a rewrite. Preserve platform-neutral core data contracts so a web/WASM client, separate streaming service or another presentation layer can be evaluated without rebuilding the science layer. Test browser GPU capabilities, catalogue distribution and sandbox/memory limits then. Touchscreen operation is independently optional; native touch may be considered without a browser. Public BCO kiosk layouts, idle timeout, physical target reach, accessibility, touch gestures and approved installation are deferred until hardware and operator workflows are understood. Dome rendering is a separate venue-specific adapter; not part of initial desktop work.

## 6. Next decision for the development team

Start with E0's four reviewable states and E1's coherent journey in the
[experience plan](STARMAP_EXPERIENCE_DELIVERY_PLAN.md). Keep source/fixture work
alongside it. Then improve scale/detail transitions and deliver a short optional
discovery before expanding scientific tools. Use Local Group and Great Attractor
as small/large examples. When building controlled comparison at E4, extend the
current cache/query contracts for fixed reference positions; do not scan the
full catalogue on every toggle. Keep every stage inside the existing Rust app.

Root build command: `cargo build --release -p starmaps-app --bin starmaps-app`.
Separate the existing portable, downloaded-data and offscreen-Metal checks; see
[runtime cache validation](runtime_galaxy_caches.md). Installed-app and native-GUI
verification remain paused unless explicitly authorised. This revision changes
plans only; it does not install, launch, replace or modify the application.
