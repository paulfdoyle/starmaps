#!/usr/bin/env python3
"""Independent checks of native GPU atlas captures; reads captured sources only."""
import csv
import hashlib
import json
import math
from pathlib import Path
import time
from urllib.parse import parse_qs, urlsplit

import numpy as np
from astropy.coordinates import SkyCoord
import astropy.units as u
from astropy.wcs import WCS

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "datasets/galaxy-images/atlas-verification"
STORE = Path(json.loads((ROOT / "datasets/galaxy-images/index.json").read_text())["store"])


def project(world, view, units):
    rect = np.array(view["plot_rect"])
    size = rect[2:]
    camera = np.array(view["camera_rows"])
    if view["view"] == "sky":
        q = camera @ world
        factor = max(size) / (2 * math.tan(math.radians(view["fov_deg"]) / 2)) / q[2]
    else:
        world = world / (1e6 if units == "pc" else 1)
        q = camera @ (world - np.array(view["target_mpc"]))
        factor = min(size) * 1.32 / (3 * view["view_scale_mpc"] + view["perspective_mix"] * q[2])
    return rect[:2] + size / 2 + q[:2] * factor


def main():
    paths = [WORK / name for name in ("all-verified-overview.json", "ngc205-unknown-depth.json")]
    captures = [(path, json.loads(path.read_text())["extragalactic"]) for path in paths]
    ids = {int(c["pgc"]) for _, view in captures for c in view["catalogue_layers"]["galaxy_images"]["checks"]}
    rows = {}
    native_ids = set()
    source = ROOT / "datasets/galaxy_atlas/raw/HECATE_v1.1.csv"
    with source.open(newline="", encoding="utf-8-sig") as stream:
        for row in csv.DictReader(stream):
            pgc = int(row["PGC"])
            assert pgc not in native_ids
            native_ids.add(pgc)
            if pgc in ids:
                rows[pgc] = row
    assert len(native_ids) == 204733 and set(rows) == ids
    reports = []
    for path, view in captures:
        images = view["catalogue_layers"]["galaxy_images"]
        atlas = images["overview"]
        focused = view.get("photo_focus")
        if not focused:
            assert atlas["loaded_images"] == images["verified_images"]
            assert atlas["loaded_pgc_sha256_le_u64"] == images["known_pgc_sha256_le_u64"]
            assert atlas["object_count_limit"] is None and atlas["failed_images"] == 0
            assert images["drawn_images"] > 96
            assert view["catalogue_layers"]["duplicate_galaxy_dots_suppressed"] >= images["drawn_images"]
        else:
            native = rows[focused["pgc"]]
            assert focused["depth"] == "unknown" and not focused["generated_depth"]
            assert focused["native_distance_mpc"] == float(native["D"])
            assert focused["native_ra_deg"] == float(native["RA"])
            assert focused["native_dec_deg"] == float(native["DEC"])
            for key, value in focused["native_measurements"].items():
                assert value == native[key], (key, value, native[key])
        native_error = display_error = 0.0
        for check in images["checks"]:
            pgc = check["pgc"]
            native = rows[pgc]
            receipt = json.loads((STORE / f"verified/{pgc // 1024}/{pgc}.json").read_text())
            assert receipt["native_row"] == native
            assert check["native_ra_deg"] == float(native["RA"])
            assert check["native_dec_deg"] == float(native["DEC"])
            assert not check["generated_depth"]
            with (STORE / receipt["image_path"]).open("rb") as stream:
                assert hashlib.file_digest(stream, "sha256").hexdigest() == check["image_sha256"] == receipt["image_sha256"]
            units = check["world_units"]
            distance = check["native_distance"]
            expected_distance = float(native["D"]) * (1e6 if units == "pc" else 1)
            assert math.isclose(distance, expected_distance, rel_tol=2e-14)
            n = receipt["qa"]["width"]
            params = parse_qs(urlsplit(receipt["url"]).query)
            w = WCS(naxis=2)
            w.wcs.ctype = ["RA---TAN", "DEC--TAN"]
            w.wcs.crval = [float(native["RA"]), float(native["DEC"])]
            if receipt["provider"] == "legacy":
                w.wcs.crpix = [(n + 1) / 2] * 2
                scale = float(params["pixscale"][0]) / 3600
            else:
                w.wcs.crpix = [n / 2] * 2
                scale = math.degrees(2 * math.tan(math.radians(receipt["fov_deg"]) / 2)) / n
            w.wcs.cdelt = [-scale, scale]
            lon, lat = w.all_pix2world([-.5, n-.5, n-.5, -.5], [n-.5, n-.5, -.5, -.5], 0)
            rays = SkyCoord(lon*u.deg, lat*u.deg).cartesian.xyz.value.T
            line = SkyCoord(float(native["RA"])*u.deg, float(native["DEC"])*u.deg).cartesian.xyz.value
            radial = 1 if view["view"] == "sky" else distance
            expected = rays / (rays @ line)[:, None] * radial
            centre = line * radial
            np.testing.assert_allclose(check["corners_world"], expected, rtol=0, atol=radial*2e-10)
            np.testing.assert_allclose(check["centre_world"], centre, rtol=0, atol=radial*2e-12)
            assert np.max(np.abs((np.array(check["corners_world"])-centre) @ line)) < radial*2e-12
            projected = np.array([project(p, view, units) for p in expected])
            native_error = max(native_error, float(np.max(np.abs(projected - check["native_corners_logical"]))))
            centre_pixel = project(centre, view, units)
            shown = centre_pixel + (projected-centre_pixel) * check["display_size_boost"]
            display_error = max(display_error, float(np.max(np.abs(shown - check["corners_logical"]))))
        assert native_error < .002 and display_error < .003, (path, native_error, display_error)
        reports.append({"capture": str(path.relative_to(ROOT)), "verified_population": images["verified_images"], "loaded_atlas_images": atlas["loaded_images"], "drawn_image_planes": images["drawn_images"], "reference_observations_checked": len(images["checks"]), "native_corner_error_pixels": native_error, "display_corner_error_pixels": display_error, "depth_generated": False})
    result = {"status": "verified", "checked_unix": time.time(), "native_hecate_rows": len(native_ids), "distinct_reference_images_checked": len(ids), "captures": reports, "scope": "Complete GPU population identity digests for overview; original source bytes, native values, Astropy WCS and independent projection of captured source observations. No full completed-image-library rescan."}
    (WORK / "verification.json").write_text(json.dumps(result, indent=2)+"\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
