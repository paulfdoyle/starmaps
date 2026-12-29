# StarMap — high-fidelity interface prototype

A self-contained visual and interaction design study for the StarMap programme. **Reference only:** the production application is native Rust desktop first, not HTML/JavaScript. See the [native Rust development plan](../STARMAP_NATIVE_RUST_DEVELOPMENT_PLAN.md). Web and touchscreen migration are optional later stages. It lives alongside, not inside, the Python BCO1 implementation. No packages, build step, external fonts, API keys or online imagery are required to view it.

## Open the prototype

Clone/download the repository and open [index.html](index.html) in a browser. For the presenter/audience workflow, serve the files from the repository root:

```bash
python3 -m http.server 8000 --bind 127.0.0.1
```

Open `http://127.0.0.1:8000/docs/ui-prototype/index.html`. This is a local design review, not a public deployment. The GitHub file viewer displays HTML source rather than running it.

| View | Deep link (append to index.html) | Review task |
|---|---|---|
| Explorer | `#explore` | Select among five scales, search scenes, zoom the illustrative view and change layer |
| Education | `#learn` | Filter by Irish Junior Cycle, TY, Leaving Certificate, university or adult; open a lesson and advance through inquiry steps |
| Scientific | `#science` | Filter synthetic stellar points by parallax/quality, toggle a schematic dust overlay, export sample CSV |
| Mission atlas | `#missions` | Filter six sample historic Mars missions and inspect an entry |
| Rover | `#rover` | Inspect a synthetic traverse, select a waypoint and compare a hypothetical route |
| Experiments | `#experiments` | Change a model parameter; compare Kepler-period and transit-depth examples |
| BCO kiosk | `#exhibit` | Browse six touch-friendly journeys, open an experience, reveal its takeaway and return home |
| Presenter | `#presenter` | Select the seven show cues, read private prompts and open a separate audience preview |
| Audience | `#audience` | Large-format illustration and essential scene label without private notes |

The exhibit is a flat-screen concept, not a dome renderer. The audience window uses a best-effort same-origin BroadcastChannel preview; the local HTTP server is recommended. It is not authenticated, so do not expose it on an exhibition network. The kiosk resets its open journey after two minutes; the desktop navigation is intentionally available for design reviewers via Exit preview. No venue identity/logos, booking or approval is implied.

## Visual system

Original midnight observatory palette from the [UX/UI design specification](../STARMAP_UX_UI_DESIGN_SPECIFICATION.md): dark canvas (#070D19), solid information panels (#111C2E), cyan interactions (#70D8F3), warm amber inference and lavender synthetic/modelled indicators. Large, high-contrast type and 60px public actions; responsive grids, native labels, focus rings, reduced-motion and contrast toggles. The design prioritises the astronomical scene; research and teaching controls appear in context rather than crowding the canvas.

The generated illustration assets are deliberately local. See [asset manifest](assets/README.md). Every scene labels the artwork or synthetic data; none is a real Gaia survey, telescope image, official rover photograph or current sky. Mission entries and planetary figures are small illustrative reference fixtures, not a verified archive or completeness count.

## Scientific and educational integration hand-off

- Use this Explorer layout as a native Rust design reference; connect the team's existing native renderer and verified data adapters rather than embedding this HTML. Preserve selection/time/scale and source status; don't infer data coverage from artwork.
- Bind mission counts and rover waypoints to a versioned historical data source, and keep interpolated and hypothetical segments distinct. The illustrative route in this prototype must never be treated as actual Perseverance telemetry.
- Replace synthetic scatter data with a quality-filtered catalogue fixture and uncertainties. The CSV is labelled synthetic.
- Connect the learning flow to the [19 lesson plans](../STARMAP_LESSON_LIBRARY.md); these eight tiles are example entry points and the assessment is a generic placeholder.
- Replace simple model formulas with documented, tested physics adapters as required.
- Review with BCO staff and teachers; measure reach, contrast and back-row legibility on venue screens. Use separate authorised show control and audience rendering; preserve cached static fallback and avoid unrestricted public controls.

## QA

Run the dependency-free template and fixture checks:

```bash
node docs/ui-prototype/smoke.cjs
```

Optional browser QA and screenshot capture, on a machine with Playwright and its Chromium installation (or set `CHROMIUM_PATH` to an installed executable):

```bash
node docs/ui-prototype/check.cjs
```

This captures nine desktop views plus a mobile exhibit view under `screenshots/`, and tests navigation, slider controls, filters and overflow. The JavaScript syntax and dependency-free smoke checks passed in the authoring environment. Chromium could not launch there (browser binary absent); visual screenshots, live interactive regression, actual contrast measurements, accessibility assessment and venue deployment remain unverified. Do not treat this prototype as a production or compliance-tested UI.

## Related

[Programme roadmap](../STARMAP_PROGRAMME_ROADMAP.md) · [Lesson library](../STARMAP_LESSON_LIBRARY.md) · [UX/UI specification](../STARMAP_UX_UI_DESIGN_SPECIFICATION.md) · [BCO exhibition plan](../STARMAP_BCO_EXHIBITION_PLAN.md)
