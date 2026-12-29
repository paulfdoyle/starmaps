# Starmaps

StarMap is a scientific visualisation and education project. **The initial production development target is a native Rust desktop application on the team's local machine.** The existing Python BCO1 demo is retained for reference and validation. Web migration and touchscreen deployment will be evaluated later. See the [native Rust development plan](docs/STARMAP_NATIVE_RUST_DEVELOPMENT_PLAN.md).

## Quick Start (BCO1)
Run the BCO1 demo from the repo root:

```bash
python3 scripts/run_bco1.py
```

Outputs (if generated) are written to `assets/images/generated/`.

## Data
The BCO1 demo uses:
- `data/processed/updated_merged_star_exo_data.json`
- Legacy directories `datasets/` and `rust_code/datasets/` are reference-only; keep active datasets under `data/processed/` to avoid duplication.

## Layout
- `src/starmaps/`: core Python package (BCO1 module lives here).
- `scripts/`: runnable entry points.
- `data/`: datasets (`raw/`, `processed/`).
- `assets/`: images and static resources.
- `archive/`: legacy code retained for reference.
- `AI_first/`: process + PM/BugMgmt bundle.

## Interface design prototype

[Open the high-fidelity design study](docs/ui-prototype/README.md) for Explorer, Education, Scientific, Missions, Rover, Experiments, BCO exhibition, Presenter and Audience views. The standalone HTML prototype uses local illustrative assets and serves only as a visual and interaction reference for the native Rust implementation; it is not the production frontend.
