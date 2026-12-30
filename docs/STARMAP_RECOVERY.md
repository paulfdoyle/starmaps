# STARMAP recovery on the Apple M2 Mac

Run `./scripts/run_starmap.sh` from the checkout. The launcher checks the
volume UUID and data links, uses the external Rust toolchain and build cache
under `/Volumes/STARMAP/.rust-build`, and sets HOME for the viewer process to
the external runtime directory. The old binary embeds the previous checkout
path. Use the rebuilt binary through the launcher.

On each launch, `scripts/link_starmap.py` asks diskutil for the mount point of
`E3A9A5FF-2540-3D7A-B31D-8CE2DFCB7CAA`. A suffix such as `STARMAP 1` is fine.
After reconnecting the disk, restart the launcher to refresh the managed links.
Run `python3 scripts/link_starmap.py` separately to refresh them without launching.
It refuses to overwrite conflicting files. The external
Python environment contains DuckDB, NumPy and PyArrow for the JPL browser
and unified galaxy map. It is not a full Python analysis environment.

## External layout

The data root is `/Volumes/STARMAP/starmaps-data`.

| Directory | Contents |
| --- | --- |
| data | Raw and processed products from the offline checkout, about 377 GiB |
| datasets | Runtime publications, diagnostics, mission assets and evidence, about 31 GiB |
| catalogues | Former Samsung store, about 449 GiB |
| catalogue-archive | Historical extragalactic-render/v1 and checksum inventories |
| runtime | Viewer caches and a relocated catalogue_sources.json derived from the original registry |

The original external checkout and starmaps-catalogues paths use compatibility
links. These are aliases on the same disk, not independent backups. Do not
delete the original checkout. Its tracked merged JSON remains in place and
is linked into the data root. The local tracked JSON matched it byte for byte.
The repair inventory in `.rust-build/links.tsv` records the previous targets.
11,319 links were repaired during the first pass. The two missing archive
targets were recovered on 30 December. All 231 files matched the original
SHA-256 inventory before same-volume moves. The native dump now resides at
`catalogues/galactic-catalogues/bailer-jones-edr3/gedr3dist.dump.gz`.
The inactive renderer is at `catalogue-archive/extragalactic-render/v1`
with a relative compatibility link under `catalogues/extragalactic-render`.
To repeat verification, run `shasum -a 256 -c SHA256SUMS.current` from
`catalogue-archive`. The original SHA256SUMS uses the previous archive layout.

Original manifests and DuckDB views retain historical paths. The viewer and
JPL query adapter translate active paths at read time. Acquisition histories,
queue checkpoints and older analysis scripts have not been qualified for
resumption. Do not restart bulk acquisition based on this runtime verification.

## Repeat the checks

From the repository root with the disk mounted, run

```sh
python3 -m unittest tests.test_link_starmap
python3 scripts/link_starmap.py
out=datasets/app-verification/starmap-recovery
mkdir -p "$out"
./scripts/run_starmap.sh --catalogue galaxies --galaxies-catalogue combined --smoke-screenshot "$out/home.png"
./scripts/run_starmap.sh --catalogue legacy --smoke-screenshot "$out/legacy.png"
./scripts/run_starmap.sh --catalogue hipparcos-1997 --audit "$out/hipparcos-1997.json"
./scripts/run_starmap.sh --catalogue gaia-dr4 --audit "$out/gaia-dr4.json"
.venv/bin/python scripts/query_small_bodies.py --search Ceres --limit 1
```
