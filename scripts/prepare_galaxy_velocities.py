#!/usr/bin/env python3
"""Prepare additive motion overlays; never rewrite a source catalogue.

Run with .venv/bin/python scripts/prepare_galaxy_velocities.py [--download].
Dependencies: numpy, astropy. Downloads are pinned researcher mirrors of the
published CF4gp products; hashes establish reproducibility, not publisher assent.
"""
import argparse
import csv
import gzip
import hashlib
import json
from pathlib import Path
import urllib.request

import numpy as np
from astropy.coordinates import CartesianRepresentation, SkyCoord
from astropy.io import fits
import astropy.units as u

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "datasets/galaxy-velocities"
COMMIT = "c9351d81ea224abec0e75ad4ce03d6a0ed6722b0"
MIRROR = f"https://raw.githubusercontent.com/Leolardo/Laniakea_Backreaction_nb/{COMMIT}/"
FILES = {
    "CF4gp_new_64-z008_velocity.fits": "f51e2687fb4cb25ef3dbbacb9209f105daca7e516faf0f76c7ffb63804c88c5f",
    "CF4gp_new_64-z008_velocity_cube_error.fits": "7a5594d6abf3ae6bde16dd45df41fcff039202480fbe34d772b382fc20869239",
}
PROJECT = "https://projets.ip2i.in2p3.fr/cosmicflows/"
PAPER = "https://doi.org/10.1051/0004-6361/202245331"
NOTEBOOK = MIRROR + "main.ipynb"


def finite(value):
    try:
        value = float(value)
        return value if np.isfinite(value) else None
    except (TypeError, ValueError):
        return None


def prepare(download=False):
    raw = OUT / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    sources = []
    for name, expected in FILES.items():
        path = raw / name
        if not path.exists() and download:
            data = urllib.request.urlopen(MIRROR + name, timeout=30).read()
            if hashlib.sha256(data).hexdigest() != expected:
                raise ValueError(f"Mirror checksum mismatch: {name}")
            path.write_bytes(data)
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if actual != expected:
            raise ValueError(f"Source changed: {name}")
        sources.append({"path": str(path.relative_to(ROOT)), "sha256": actual,
                        "mirror_url": MIRROR + name})

    hecate = ROOT / "datasets/galaxy_atlas/raw/HECATE_v1.1.csv"
    radial = []
    counts = dict(source_rows=0, approaching=0, receding=0, zero=0,
                  missing_error=0, interval_crosses_zero=0)
    with hecate.open(newline="") as stream:
        for row in csv.DictReader(stream):
            counts["source_rows"] += 1
            v, error = finite(row["V"]), finite(row["E_V"])
            if v is None:
                continue
            error = error if error is not None and error >= 0 else None
            radial.append({"pgc": int(row["PGC"]), "v": v, "error": error})
            counts["approaching" if v < 0 else "receding" if v > 0 else "zero"] += 1
            counts["missing_error"] += error is None
            counts["interval_crosses_zero"] += error is not None and abs(v) <= error
    radial.sort(key=lambda r: r["pgc"])
    assert len({r["pgc"] for r in radial}) == len(radial)
    sources.append({"path": str(hecate.relative_to(ROOT)),
                    "sha256": hashlib.sha256(hecate.read_bytes()).hexdigest(),
                    "columns": ["PGC", "V", "E_V"],
                    "documentation": "https://hecate.ia.forth.gr/catalog.php"})

    velocity = fits.getdata(raw / next(iter(FILES))).astype(float)
    error = fits.getdata(raw / list(FILES)[1]).astype(float)
    assert velocity.shape == (3, 64, 64, 64) and error.shape == (64, 64, 64)
    assert np.isfinite(velocity).all() and np.isfinite(error).all() and (error >= 0).all()
    # Author project: SGZ,SGY,SGX storage and velocities/errors x52.
    # Pinned research notebook cells 7,15,17,29 explicitly register spatial
    # index 32 at SG=0, spacing 1000/64 Mpc/h, component 2=vx,1=vy,0=vz.
    # FITS headers contain NO WCS. Record this external registration explicitly.
    # Do NOT adopt that notebook's later constant 170 km/s error substitution.
    h = 0.745  # grouped CF4 best-fit H0=74.5; explicit scale choice, not a fit here
    z, y, x = np.indices(error.shape)
    sg = np.column_stack((x.ravel()-32, y.ravel()-32, z.ravel()-32)) * (1000/64/h)
    keep = np.linalg.norm(sg, axis=1) <= 250.0
    sg = sg[keep]
    xyz = SkyCoord(CartesianRepresentation(sg.T * u.Mpc), frame="supergalactic").icrs.cartesian.xyz.value.T
    basis = SkyCoord(CartesianRepresentation(np.eye(3) * u.Mpc), frame="supergalactic").icrs.cartesian.xyz.value
    # Astropy columns are transformed unit axes. Rotation preserves vector speed.
    vsg = velocity[::-1].reshape(3, -1).T[keep] * 52.0
    vicrs = vsg @ basis.T
    assert np.allclose(np.linalg.norm(vsg, axis=1), np.linalg.norm(vicrs, axis=1))
    assert np.allclose(basis.T @ basis, np.eye(3), atol=1e-12)
    flows = [{"xyz": p.tolist(), "velocity": v.tolist(), "rms": float(e)}
             for p, v, e in zip(xyz, vicrs, error.ravel()[keep] * 52.0)]
    metadata = {
        "format": "starmaps.galaxy-velocities.v1", "sources": sources,
        "radial": {"frame": "heliocentric", "units": "km/s", "counts": counts,
                   "error": "HECATE quoted E_V; missing stays unknown; not a 3D velocity"},
        "flows": {"publication": PAPER, "publisher_project": PROJECT,
                  "mirror_commit": COMMIT, "registration_reference": NOTEBOOK,
                  "registration_cells": [7, 15, 17, 29],
                  "kind": "CF4gp grouped posterior-mean reconstructed peculiar field",
                  "frame": "CMB peculiar velocity, average expansion removed",
                  "native_array_order": "component(SGZ,SGY,SGX), SGZ,SGY,SGX",
                  "native_grid": [64, 64, 64], "native_box_mpc_h": 1000,
                  "origin_index": 32, "velocity_and_error_factor": 52,
                  "h": h, "spacing_mpc": 1000/64/h, "display_radius_mpc": 250,
                  "error": "Published scalar HMC standard-deviation grid, not component covariance, speed error, or direction cone; systematic errors not included",
                  "coordinate_limit": "Low-redshift contextual alignment with native catalogue-distance map; not a common precision comoving-distance solution",
                  "resolution_limit": "Coarse cells do not resolve Virgo core infall or individual galaxy orbits",
                  "mirror_limit": "Publisher host unavailable at acquisition; immutable researcher mirror verified against pinned hashes, not publisher checksums"},
    }
    product = {"format": metadata["format"], "spacing_mpc": 1000/64/h,
               "radial": radial, "flows": flows}
    payload = json.dumps(product, separators=(",", ":"), allow_nan=False).encode()
    (OUT / "overlay.json.gz").write_bytes(gzip.compress(payload, mtime=0))
    metadata["product"] = {"path": "overlay.json.gz", "sha256": hashlib.sha256((OUT / "overlay.json.gz").read_bytes()).hexdigest(),
                           "bytes": (OUT / "overlay.json.gz").stat().st_size,
                           "radial_records": len(radial), "flow_nodes": len(flows)}
    (OUT / "manifest.json").write_text(json.dumps(metadata, indent=2) + "\n")
    print(json.dumps({"counts": counts, **metadata["product"]}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true", help="Download missing pinned CF4gp files")
    prepare(parser.parse_args().download)
