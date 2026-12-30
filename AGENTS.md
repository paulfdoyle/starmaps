# Repository Guidelines

## Current development direction
- Initial production work is native Rust desktop on the team's local development machine. Review the active local Rust workspace before moving or adding crates; the historical layout below may differ from the current main branch.
- The HTML design study under `docs/ui-prototype/` is reference-only, not a production frontend. Web migration and touch/kiosk delivery are optional later decisions.
- Use [the comprehensive staged project update plan](docs/STARMAP_STAGED_PROJECT_UPDATE_PLAN.md) for cross-project delivery order and milestone gates; retain the linked experience/science/domain specifications.
- Follow [the MoveSpeed storage/retrieval plan](docs/STARMAP_DATA_STORAGE_AND_ACQUISITION_PLAN.md): authoritative and raw stores move to MoveSpeed; internal storage prioritises bounded runtime working data. Keep migration/formatting and acquisition execution separate from planning; qualify copies/locations and retrieval performance before retiring sources or starting new bulk jobs.
- Follow [the native Rust development plan](docs/STARMAP_NATIVE_RUST_DEVELOPMENT_PLAN.md); preserve the Python reference demo and existing rover work. Do not add a competing production frontend without approval.
- Follow [the experience delivery plan](docs/STARMAP_EXPERIENCE_DELIVERY_PLAN.md): lead with inviting visual exploration, reveal short explanations in context, and expose detailed scientific tools on request. Scientific correctness underpins every depth; do not make a dashboard of all available controls the default.
- Review the Home, M31 close-up, Great Attractor and optional Data states before broad galaxy UI expansion. Reuse the existing scene, history, renderer and background caches; keep loading/diagnostic details out of ordinary exploration.

## Project Structure & Module Organization
- `python_scripts/`: primary Python code and utilities (e.g., `main.py`, `Astro3D.py`, `graphics.py`), plus performance experiments in `python_scripts/performance_testing_for_coordinate_conversions/` and `python_scripts/artifacts/`.
- `datasets/`: JSON/CSV star and exoplanet data; many scripts read/write files here (e.g., `../datasets/updated_star_positions.csv`).
- `images/`: reference imagery and generated outputs.
- `rust_code/`: Rust prototypes (`star_field/`, `star_field_gpu/`) plus a copy of datasets used by the Rust code.
- `my-sky-tests/` and `Paper Draft/`: manual notes and paper assets (non-code).

## Build, Test, and Development Commands
- Python scripts expect to run from `python_scripts/` because of relative paths into `../datasets`:
  - `cd python_scripts && python3 main.py`
  - `cd python_scripts && python3 Astro3D.py` (or any other script entry point)
- Rust crates run from their crate directories:
  - `cd rust_code/star_field && cargo run`
  - `cd rust_code/star_field_gpu && cargo run`

## Coding Style & Naming Conventions
- Python uses 4-space indentation and snake_case for functions/variables; keep new module names consistent with nearby files (e.g., `data_handling.py`, `updatejson.py`).
- Rust follows standard Rust style; keep modules small and focused.
- Preserve relative-path conventions for data access (scripts often use `../datasets/...` from `python_scripts/`).

## Testing Guidelines
- No automated test framework is configured. Ad-hoc scripts live in `python_scripts/` (e.g., `test_pygame.py`, `test-starimages.py`) and notes in `my-sky-tests/`.
- If you add tests, document how to run them and keep the data files they touch in `datasets/`.

## Commit & Pull Request Guidelines
- The history only contains `initial upload`; there is no established commit convention. Use concise, imperative summaries like "Add GPU renderer for star field."
- PRs should describe changes, list any updated data files, and include screenshots/GIFs for rendering or visualization changes. Note performance impacts when relevant.

## Data & Assets
- Data files can be large; avoid manual edits unless required. If a script generates outputs, keep them in `datasets/` and mention the generator script in the PR.
