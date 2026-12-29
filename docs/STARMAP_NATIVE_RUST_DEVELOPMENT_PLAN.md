# StarMap — Native Rust first: development architecture and delivery plan

**Status:** Agreed direction from project owner; proposed technical implementation, not a framework selection or completed application.  
**Date:** 2026-12-29  
**Related:** [Programme roadmap](STARMAP_PROGRAMME_ROADMAP.md) · [UX/UI design](STARMAP_UX_UI_DESIGN_SPECIFICATION.md) · [BCO exhibition](STARMAP_BCO_EXHIBITION_PLAN.md) · [Visual interaction reference](ui-prototype/README.md)

## 1. Decision

Stage 1 is a native Rust application running on the team's local development machine, controlled with a mouse and keyboard. Build a high-quality scientific desktop experience before considering web migration, touchscreen deployment or a public exhibition rollout. The existing HTML prototype is a design reference and interaction study only: do not port its JavaScript implementation, adopt a webview just to reuse it, or introduce a web server as a production dependency.

Retain the existing Python BCO1 demonstration and data preparation utilities as reference and validation tools. The repository's earlier guidelines refer to Rust experiments, but Rust source or Cargo manifests were not visible in the reviewed main-branch tree. The team must identify its active local Rust workspace, dependencies, target OS/GPU and current rover integration before choosing module names or moving source. Do not overwrite or independently reimplement the team's active Rust work.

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

The renderer and UI toolkit decision is an explicit technical spike against the team's local Rust application. Candidate approaches include wgpu with a compatible native window/input and GUI toolkit (e.g. winit and egui), or extending an existing Bevy-based implementation if that is already in use. These are candidates, not an instruction to switch stacks. Test text rendering, DPI, accessibility, actual GPU backend, picking, offline packaging, large point clouds, multi-window support and maintenance cost before selecting. Pin and record selected crate versions after validation. 

## 3. Native UI design hand-off

Transfer the visual tokens, scene hierarchy, screen layouts and interaction contracts from the HTML design study, not its platform code. Implement the desktop-first shell with a large astronomy canvas, browser-like object search (local), a collapsible left navigation and contextual right inspector; adjust to the team's existing renderer and navigation. Start with pointer/keyboard shortcuts, visible focus, reversible actions, explicit units and source badges; no touch-specific layout or gesture dependency. Support resizing and high DPI using native logical units.

| View | Initial native scope |
|---|---|
| Explorer | Local star scene, selection/picking, zoom, reset, object inspector, scientific labels |
| Scientific | Quality-filtered small catalogue fixture, plot/table, uncertainty, source and export |
| Education | One guided lesson (Moon/scale or validated orbital lab), step navigation and evidence prompt |
| Missions / rover | Existing rover engine adapter, archive waypoint replay and views of real terrain where available; separate hypothetical sandbox |
| Experiments | One small documented physical model with deterministic inputs and results |
| BCO preview | Later local desktop full-screen scene and staff-operated cue controls; no public touch or network required |

Use synthetic/demo data only when explicitly flagged. Keep generated concept images distinct from scientific images. The HTML reference has no real catalogue or rover integration.

## 4. Local-first engineering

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
| 0 — inventory | Review the Rust source, target OS/GPU, dataset loaders and Mars simulation with the team | Current build reproducible on local machine; baseline performance recorded |
| 1 — native foundation | Integrate the StarMap shell and existing renderer, local scene/data contracts, search, camera, selection | One validated star/solar scene, keyboard and mouse controls, reset, correct coordinate labels, stable offline run |
| 2 — native scientific and education | Scientific inspector, validated catalogue sample, one interactive lesson/experiment, real-route adapter where available | Source/uncertainty/replay labels correct; fixture tests, screenshot review and performance benchmark |
| 3 — native demonstration | Operator-led flat-screen/fullscreen BCO rehearsal using approved cached scenes, with audience output if required | Local demo runs without internet; staff controls private; venue consultation and accessibility review before public use |
| 4 — optional future migration | Evaluate web deployment and touch/kiosk separately, after native baseline is stable | Explicit approval of target device, scope, costs, accessibility, performance and data distribution; no automatic migration |

Web migration is a later decision, not a commitment to WASM or a rewrite. Preserve platform-neutral core data contracts so a web/WASM client, separate streaming service or another presentation layer can be evaluated without rebuilding the science layer. Test browser GPU capabilities, catalogue distribution and sandbox/memory limits then. Touchscreen operation is independently optional; native touch may be considered without a browser. Public BCO kiosk layouts, idle timeout, physical target reach, accessibility, touch gestures and approved installation are deferred until hardware and operator workflows are understood. Dome rendering is a separate venue-specific adapter; not part of initial desktop work.

## 6. Next decision for the development team

Identify the active Rust repository/workspace or local branch and share its build command, target machine specification and existing rover interface. Then implement the first native screen against the current rendering stack rather than creating a parallel production codebase. This document changes priorities and architecture guidance only; no native Rust source, framework dependency or application implementation is added or modified.
