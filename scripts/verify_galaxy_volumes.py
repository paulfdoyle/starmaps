#!/usr/bin/env python3
"""Independently check local native 3D captures against sealed source images."""
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "datasets/galaxy-images/volume-review"


def main():
    index = json.loads((ROOT / "datasets/galaxy-images/index.json").read_text())
    store = Path(index["store"])
    reports = []
    for path in sorted(WORK.glob("*.json")):
        capture = json.loads(path.read_text())
        if "extragalactic" not in capture:
            continue
        view = capture["extragalactic"]
        images = view.get("galaxy_images") or view["catalogue_layers"]["galaxy_images"]
        assert images["drawn_points"] <= images["point_budget"] == 240_000
        assert images["photo_surfaces_in_3d"] == 0
        checked = 0
        for check in images["checks"]:
            assert check["representation"] in {"photo_coloured_volume", "low_poly_volume"}
            pgc = check["pgc"]
            image_store = store
            if pgc >= 1 << 62:
                manifest = json.loads((ROOT / "datasets/sga-2020/objects-manifest.json").read_text())
                image_store = Path(manifest["path"]).parent
            receipt = json.loads((image_store / f"verified/{pgc // 1024}/{pgc}.json").read_text())
            source = image_store / receipt["image_path"]
            assert hashlib.sha256(source.read_bytes()).hexdigest() == check["image_sha256"]
            assert receipt["ra_deg"] == check["native_ra_deg"]
            assert receipt["dec_deg"] == check["native_dec_deg"]
            assert check["generated_depth"] and check["photo_surfaces_in_scene"] == 0
            if check["representation"] == "low_poly_volume":
                assert check["model_points"] == 0 and check["model_triangles"] == 8
                axes = np.array(check["axes_world"])
                assert np.isfinite(axes).all() and np.linalg.det(axes) > 0
                rgb = np.array(check["rgb"])
                assert ((0 <= rgb) & (rgb <= 1)).all()
            else:
                assert 0 < check["model_points"] <= 24_576
            centre = np.array(check["centre_world"])
            ra, dec = np.radians([receipt["ra_deg"], receipt["dec_deg"]])
            line = np.array([np.cos(dec) * np.cos(ra), np.cos(dec) * np.sin(ra), np.sin(dec)])
            distance = check["native_distance"]
            np.testing.assert_allclose(centre, line * distance, atol=1e-10)
            # Selected detail uses original decoded source colours. Tiny overview
            # models use the documented downsampled display image instead.
            colours = set(map(tuple, np.asarray(Image.open(source).convert("RGB")).reshape(-1, 3))) if view.get("inspection") else None
            depths = []
            rect = np.array(view["plot_rect"])
            camera = np.array(view["camera_rows"])
            scale = view["view_scale_mpc"]
            target = np.array(view["target_mpc"])
            size = rect[2:]
            def project(world):
                q = camera @ (world - target)
                factor = min(size) * 1.32 / (3 * scale + view["perspective_mix"] * q[2])
                return rect[:2] + size / 2 + q[:2] * factor
            if check["representation"] == "low_poly_volume":
                # Independently project all six vertices of the fixed 3D proxy.
                units = 1e6 if check["world_units"] == "pc" else 1
                points = [(centre + sign * axis * check["display_size_boost"]) / units
                          for axis in axes for sign in (-1, 1)]
                assert all(np.isfinite(project(world)).all() for world in points)
                line_depths = axes @ line
                assert np.linalg.norm(line_depths) > 0, "Coarse shape collapsed into the sky plane"
                checked += len(points)
                continue
            for sample in check["point_checks"]:
                offset = np.array(sample["offset_unit"])
                world = centre + offset * check["model_radius"]
                np.testing.assert_allclose(world, sample["world_position"], atol=1e-10)
                xy = project(centre) + (project(world) - project(centre)) * check["display_size_boost"]
                np.testing.assert_allclose(xy, sample["logical_xy"], atol=0.005)
                if colours is not None:
                    assert tuple(sample["rgb"]) in colours
                depths.append(offset @ line)
                checked += 1
            assert any(abs(z) > 1e-4 for z in depths), "Volume collapsed to the observed plane"
        assert checked > 0, path
        reports.append({"capture": path.name, "independent_projected_samples": checked,
                        "drawn_points": images["drawn_points"], "low_poly_volumes": images.get("drawn_low_poly_volumes", 0), "render_ms": images["render_ms"]})
    assert reports, "Create native smoke captures in datasets/galaxy-images/volume-review first"
    result = {"status": "verified", "captures": reports}
    (WORK / "verification.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
