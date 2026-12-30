#!/usr/bin/env python3
"""Check real native target tracking with independent Astropy horizon vectors."""
import json
import math
from pathlib import Path
import subprocess

from astropy.coordinates import AltAz, EarthLocation, SkyCoord
from astropy.time import Time
from astropy.utils import iers
import astropy.units as u
import numpy as np

iers.conf.auto_download = False
iers.conf.auto_max_age = None
ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "datasets/earth-sky/verification/tracking"


def capture(name, utc, target="Orion", rate=0, track=True):
    path = OUTPUT / f"{name}.png"
    args = [str(ROOT / "target/release/starmaps-app"), "--view", "sky",
            "--sky-utc", utc, "--sky-rate", str(rate), "--constellations", "ori"]
    if track:
        args += ["--sky-track"]
        args += ["--sky-pattern", "ori"] if target == "Orion" else ["--object-id", target]
    else:
        args += ["--sky-azimuth", "135", "--sky-altitude", "35"]
    args += ["--smoke-screenshot", str(path)]
    with path.with_suffix(".log").open("w") as log:
        subprocess.run(args, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                       check=True, timeout=90)
    report = json.loads(path.with_suffix(".json").read_text())
    earth = report["earth_observer"]
    assert earth["ready"] and not earth["error"]
    assert earth["solar_system"] and len(earth["bodies"]) == 9
    assert report["sky_layers"]["selected_constellations"] == ["ori"]
    if not track:
        assert earth["tracking"] is None
        return report, None
    t = earth["tracking"]
    assert t["name"] == target
    assert t["kind"] == ("constellation" if target == "Orion" else "star")
    assert earth["playing"] == (rate != 0)
    observer = earth["observer"]
    location = EarthLocation.from_geodetic(observer["longitude_deg"] * u.deg,
                                          observer["latitude_deg"] * u.deg,
                                          observer["height_m"] * u.m)
    horizon = SkyCoord(ra=t["ra_deg"] * u.deg, dec=t["dec_deg"] * u.deg).transform_to(
        AltAz(obstime=Time(earth["unix_seconds"], format="unix"), location=location,
              pressure=0 * u.hPa))
    az, alt = horizon.az.rad, horizon.alt.rad
    enu = np.array([math.cos(alt) * math.sin(az), math.cos(alt) * math.cos(az), math.sin(alt)])
    x, y, z = np.asarray(report["camera_rows"]) @ enu
    focal = max(report["plot_rect"][2:]) / (2 * math.tan(math.radians(report["fov_deg"]) / 2))
    error = math.hypot(x, y) / z * focal
    assert z > 0.99 and error < 2., (name, error)
    assert earth["tracking_below_horizon"] == (horizon.alt.deg < 0)
    anchors = report["sky_layers"]["pattern_anchor_checks"]
    beta = next((v for v in anchors if v["name"] == "Betelgeuse"), None)
    if target == "Betelgeuse":
        if horizon.alt.deg < 0:
            assert beta is None and earth["ground"]
        else:
            assert beta is not None
            left, top, width, height = report["plot_rect"]
            assert math.dist(beta["logical_xy"], [left + width / 2, top + height / 2]) < 2.
    print(name, earth["utc"], target, f"pointing error {error:.3f}px", flush=True)
    return report, error


def rotation_check(before, after):
    def angle(report):
        star = next(v for v in report["sky_layers"]["pattern_anchor_checks"] if v["name"] == "Betelgeuse")
        left, top, width, height = report["plot_rect"]
        x, y = star["logical_xy"]
        return math.atan2(y - top - height / 2, x - left - width / 2)
    rotation = math.degrees(math.remainder(angle(after) - angle(before), 2 * math.pi))
    assert abs(rotation) > 1., rotation
    return rotation


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    errors = {}
    reports = {}
    cases = [
        ("orion-21", "2026-12-26T21:00:00Z", "Orion", 0),
        ("orion-22", "2026-12-26T22:00:00Z", "Orion", 0),
        ("betelgeuse-21", "2026-12-26T21:00:00Z", "Betelgeuse", 0),
        ("betelgeuse-22", "2026-12-26T22:00:00Z", "Betelgeuse", 0),
        ("orion-forward", "2026-12-26T21:00:00Z", "Orion", 600),
        ("orion-reverse", "2026-12-26T21:00:00Z", "Orion", -600),
        ("betelgeuse-below-horizon", "2026-12-26T09:00:00Z", "Betelgeuse", 0),
    ]
    for name, utc, target, rate in cases:
        reports[name], errors[name] = capture(name, utc, target, rate)
    a, _ = capture("untracked-21", "2026-12-26T21:00:00Z", track=False)
    b, _ = capture("untracked-22", "2026-12-26T22:00:00Z", track=False)
    assert a["camera_rows"] == b["camera_rows"]
    def betelgeuse(report):
        return next(v for v in report["sky_layers"]["pattern_anchor_checks"] if v["name"] == "Betelgeuse")
    movement = math.dist(betelgeuse(a)["logical_xy"], betelgeuse(b)["logical_xy"])
    assert movement > 20.
    assert betelgeuse(reports["betelgeuse-21"])["rgb"] == betelgeuse(reports["betelgeuse-22"])["rgb"]
    assert reports["orion-21"]["camera_rows"] != reports["orion-22"]["camera_rows"]
    rotation = rotation_check(reports["orion-21"], reports["orion-22"])
    result = dict(status="passed", cases=9, constellation_rotation_degrees_over_one_hour=rotation,
                  independent_pointing_error_logical_pixels=errors,
                  untracked_star_movement_pixels=movement, native_colours_preserved=True,
                  geometric_horizon_preserved=True, observer="Dublin city centre")
    (OUTPUT / "report.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
