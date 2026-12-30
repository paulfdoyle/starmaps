#!/usr/bin/env python3
"""Verify native time playback against paused views at the same simulated UTC."""
from datetime import datetime
import json
import math
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "datasets/earth-sky/verification/time"
START = "2026-12-26T21:00:00Z"


def capture(name, utc=START, rate=0):
    path = OUTPUT / f"{name}.png"
    args = [str(ROOT / "target/release/starmaps-app"), "--view", "sky",
            "--sky-utc", utc, "--sky-rate", str(rate),
            "--sky-azimuth", "110", "--sky-altitude", "25",
            "--constellations", "ori", "--smoke-screenshot", str(path)]
    with path.with_suffix(".log").open("w") as log:
        subprocess.run(args, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                       check=True, timeout=90)
    report = json.loads(path.with_suffix(".json").read_text())
    earth = report["earth_observer"]
    assert earth["ready"] and not earth["error"]
    assert earth["playing"] == (rate != 0)
    assert earth["solar_system"] and len(earth["bodies"]) == 9
    assert report["sky_layers"]["selected_constellations"] == ["ori"]
    assert report["sky_layers"]["pattern_edges_on_screen"] > 0
    assert any(v["name"] == "Betelgeuse" for v in report["sky_layers"]["pattern_anchor_checks"])
    print(name, earth["utc"], "rate", earth["time_rate"], flush=True)
    return report


def anchors(report):
    return {v["id"]: v for v in report["sky_layers"]["pattern_anchor_checks"]}


def compare(moving, paused):
    a, b = anchors(moving), anchors(paused)
    errors = []
    for key in a.keys() & b.keys():
        assert a[key]["rgb"] == b[key]["rgb"]
        errors.append(math.dist(a[key]["logical_xy"], b[key]["logical_xy"]))
    assert len(errors) >= 10
    # The audit is written just after the GPU frame, and its UTC is whole seconds.
    assert max(errors) < 3., max(errors)
    return {"anchors": len(errors), "maximum_pixel_difference": max(errors)}


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    base = capture("paused")
    assert base["earth_observer"]["utc"] == START
    results = {}
    for name, rate in [("forward", 600), ("reverse", -600)]:
        moving = capture(name, rate=rate)
        utc = moving["earth_observer"]["utc"]
        seconds = (datetime.fromisoformat(utc) - datetime.fromisoformat(START)).total_seconds()
        assert seconds * rate > 0
        reference = capture(name + "-fixed-reference", utc=utc)
        results[name] = compare(moving, reference)
        common = anchors(base).keys() & anchors(moving).keys()
        displacement = max(math.dist(anchors(base)[k]["logical_xy"], anchors(moving)[k]["logical_xy"])
                           for k in common)
        assert displacement > 1., displacement
        results[name].update(elapsed_simulated_seconds=seconds, movement_pixels=displacement)
    later = capture("one-hour-later", utc="2026-12-26T22:00:00Z")
    moon_before = next(b for b in base["earth_observer"]["bodies"] if b["id"] == "moon")
    moon_after = next(b for b in later["earth_observer"]["bodies"] if b["id"] == "moon")
    assert math.dist(moon_before["cirs_direction"], moon_after["cirs_direction"]) > 0.001
    before = {b["id"]: b for b in base["earth_observer"]["body_checks"]}
    after = {b["id"]: b for b in later["earth_observer"]["body_checks"]}
    assert "moon" in before and "moon" in after
    assert math.dist(before["moon"]["altaz_deg"], after["moon"]["altaz_deg"]) > 1.
    results.update(status="passed", cases=6, topocentric_moon_time_update=True,
                   native_star_colours_unchanged=True)
    (OUTPUT / "report.json").write_text(json.dumps(results, indent=2) + "\n")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
