#!/usr/bin/env python3
"""Check motion derivatives against raw data and the renderer's ICRS basis."""
import csv
import gzip
import hashlib
import json
from pathlib import Path

import numpy as np
from astropy.io import fits

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "datasets/galaxy-velocities"
manifest = json.loads((OUT / "manifest.json").read_text())
payload = (OUT / "overlay.json.gz").read_bytes()
assert hashlib.sha256(payload).hexdigest() == manifest["product"]["sha256"]
data = json.loads(gzip.decompress(payload))
for source in manifest["sources"]:
    assert hashlib.sha256((ROOT / source["path"]).read_bytes()).hexdigest() == source["sha256"]

measurements = {r["pgc"]: r for r in data["radial"]}
with (ROOT / "datasets/galaxy_atlas/raw/HECATE_v1.1.csv").open() as stream:
    for row in csv.DictReader(stream):
        r = measurements[int(row["PGC"])]
        assert r["v"] == float(row["V"])
        quoted = float(row["E_V"]) if row["E_V"] else None
        assert r["error"] == quoted
assert measurements[2557] == {"pgc": 2557, "v": -290.0, "error": 15.5}
assert measurements[17223]["v"] == 284.2

# Independent matrix: renderer SGX axis, negative renderer vertical axis = SGY,
# and negative renderer forward axis = SGZ. Do not silently mirror either axis.
icrs_to_sg = np.array([
    [0.37501555570303163, 0.3413588718562475, 0.8618801851683191],
    [-0.8983204377276138, -0.09572710024885137, 0.42878516000301947],
    [0.2288749093754375, -0.9350456902649069, 0.27075049949244595],
])
v = fits.getdata(OUT / "raw/CF4gp_new_64-z008_velocity.fits").astype(float)
e = fits.getdata(OUT / "raw/CF4gp_new_64-z008_velocity_cube_error.fits")
spacing = 1000 / 64 / 0.745
checked = set()
for f in data["flows"]:
    xyz = np.array(f["xyz"])
    sg = icrs_to_sg @ xyz
    index = np.rint(sg / spacing + 32).astype(int)
    assert np.allclose((index - 32) * spacing, sg, atol=1e-8)
    x, y, z = index
    assert (z, y, x) not in checked
    checked.add((z, y, x))
    assert np.allclose(icrs_to_sg @ f["velocity"], v[::-1, z, y, x] * 52, atol=1e-8)
    assert abs(f["rms"] - e[z, y, x] * 52) < 1e-10
    assert np.linalg.norm(xyz) <= 250 + 1e-8
expected = sum(np.linalg.norm((np.array([x, y, z]) - 32) * spacing) <= 250
               for z in range(64) for y in range(64) for x in range(64))
assert len(checked) == expected == 7123

hash_path = ROOT / "datasets/performance/galaxy-motion/original-hashes.json"
if hash_path.exists():
    for name, expected in json.loads(hash_path.read_text()).items():
        assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == expected, name
print(f"Verified all {len(measurements)} radial measurements/errors and {len(checked)} flow nodes against original inputs; original inventories unchanged.")
