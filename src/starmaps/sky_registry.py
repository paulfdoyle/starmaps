"""Read-only federation over the existing, release-qualified catalogues.

No native rows are copied. Connections attach only the requested databases, so
an unavailable external disk does not prevent use of the local sky layers.
"""
from contextlib import contextmanager
import json
from pathlib import Path
import re

import duckdb

ROOT = Path(__file__).resolve().parents[2]
DEFAULT = ROOT / "datasets/sky-layers/v1"

# Aliases are namespaces, not claims that two native identifiers are equivalent.
SOURCES = [
    ("stars", "data/processed/star-database/catalogues.duckdb", "source", "Gaia DR4 / Hipparcos 1997 / legacy", "catalogue_objects", "catalogue_id + source_id"),
    ("young", "data/raw/candidates/gaia-young-dr4-v1/young-stars.duckdb", "young-star", "Gaia DR4 ap_hot", "catalogue_objects", "Gaia DR4 source_id"),
    ("starhorse", "datasets/galactic-acquisition/catalogues.duckdb", "distance", "StarHorse EDR3 2021 / spectroscopic 2023", "distance_measurements", "product + EDR3/DR3 source_id"),
    ("bailer_jones", "datasets/bailer-jones-edr3/catalogues.duckdb", "distance", "Bailer-Jones EDR3", "distance_estimates", "EDR3 source_id; no directions in export"),
    ("clusters", "datasets/hunt-reffert2024/catalogues.duckdb", "cluster", "Hunt & Reffert 2024", "catalogue_objects", "cluster ID; DR3 membership links separate"),
    ("vvv_cepheids", "datasets/vvv-cepheids/catalogues.duckdb", "variable", "VVV Cepheids", "catalogue_objects", "publication + native ID"),
    ("vvv_rrab", "datasets/vvv-rrab/catalogues.duckdb", "variable", "VVV RRab", "catalogue_objects", "publication + native ID"),
    ("red_msx", "datasets/red-msx/catalogues.duckdb", "mixed-tracer", "Red MSX", "catalogue_objects", "publication + native name"),
    ("rms", "datasets/rms-followup/catalogues.duckdb", "mixed-tracer", "RMS follow-up", "catalogue_objects", "publication + table + native row"),
    ("stellar_bulk", "datasets/stellar-bulk/catalogues.duckdb", "parameters", "Zhang stellar parameters", "catalogue_objects", "publication + Gaia release + native ID"),
    ("ps1_rrlyrae", "datasets/ps1-rrlyrae/catalogues.duckdb", "variable", "PS1 RR Lyrae", "catalogue_entries", "publication + native row locator"),
    ("red_clump", "datasets/gaia-red-clump/catalogues.duckdb", "tracer", "Gaia red clump", "catalogue_objects", "publication + Gaia release + native ID"),
]


def literal(value):
    return "'" + str(value).replace("'", "''") + "'"


def publish_registry(output=DEFAULT, logical_path=None):
    output = Path(output)
    logical_path = Path(logical_path) if logical_path is not None else output
    output.mkdir(parents=True, exist_ok=True)
    sources = [dict(alias=a, path=str(ROOT / p), kind=k, release=r,
                    primary_view=v, identity=i, available=(ROOT / p).is_file())
               for a, p, k, r, v, i in SOURCES]
    sources += [dict(alias="layers", path=str(logical_path / "catalogues.duckdb"),
                     kind="typed-object-layers", release="immutable local snapshots",
                     primary_view="sky_objects", identity="catalogue_id + source_id",
                     available=(output / "catalogues.duckdb").is_file())]
    report = dict(format="starmaps.catalogue-registry.v1", sources=sources,
                  identity_policy="Release-qualified IDs; no inferred cross-release equality",
                  count_policy="Native rows, identities, accepted 3D objects and glyphs are separate",
                  native_policy="Read-only attachments; native measurements and alternative distances retained")
    (output / "registry.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


@contextmanager
def connect(names=("layers",), registry=DEFAULT / "registry.json"):
    """Use ``db.sql('select * from stars.catalogue_objects ...')`` etc.

    Callers explicitly opt into large/external products. The connection itself
    never materializes a catalogue or silently replaces a preferred distance.
    """
    entries = {s["alias"]: s for s in json.loads(Path(registry).read_text())["sources"]}
    connection = duckdb.connect(":memory:")
    try:
        connection.execute("SET threads=4")
        for name in names:
            if not re.fullmatch(r"[a-z_]+", name) or name not in entries:
                raise ValueError(f"Unknown catalogue namespace: {name}")
            path = Path(entries[name]["path"])
            if not path.is_file():
                raise FileNotFoundError(f"Catalogue {name} is unavailable: {path}")
            connection.execute(f"ATTACH {literal(path)} AS {name} (READ_ONLY)")
        yield connection
    finally:
        connection.close()
