#!/usr/bin/env python3
"""Capture the real native GPU viewer and assert catalogue-layer acceptance cases."""
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "datasets/sky-layers/verification"


def capture(name, arguments):
    image = OUTPUT / (name + ".png")
    with (OUTPUT / (name + ".log")).open("w") as log:
        subprocess.run([str(ROOT / "target/release/starmaps-app"), *arguments,
                        "--smoke-screenshot", str(image)], cwd=ROOT, stdout=log,
                       stderr=subprocess.STDOUT, check=True, timeout=120)
    report = json.loads(image.with_suffix(".json").read_text())
    layers = report.get("sky_layers", report.get("galaxies", {}).get("catalogue_layers"))
    # Galaxy capture wraps its state under a different existing report key.
    if layers is None:
        layers = report.get("catalogue_layers")
    if layers is None:
        for value in report.values():
            if isinstance(value, dict) and "catalogue_layers" in value:
                layers = value["catalogue_layers"]
                break
    assert layers and layers["ready"] and not layers["error"], report
    assert layers["catalogues"]["counts_total_and_3d"]["exoplanet"] == [6488, 6460]
    assert layers["catalogues"]["counts_total_and_3d"]["galaxy"] == [204733, 204720]
    print(name, layers["visible_planet_galaxy_tracers"], flush=True)
    return report, layers


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    results = []
    for pattern, edges in [("ori", 23), ("uma", 21), ("big-dipper", 7), ("umi", 7)]:
        for view in ("sky", "external"):
            name = f"{pattern}-{view}"
            report, layer = capture(name, ["--view", view, "--sky-pattern", pattern])
            assert layer["pattern"] == pattern
            assert layer["pattern_edges_on_screen" if view == "sky" else "earth_reference_edges"] == edges
            results.append(dict(case=name, status="passed"))
    for view in ("sky", "external"):
        report, layer = capture("hecate-"+view, ["--view", view, "--hecate", "--radius", "500000000"])
        assert layer["visible_planet_galaxy_tracers"][1] > 0
        if view == "external":
            assert layer["visible_planet_galaxy_tracers"][1] == 204720
            assert report["view_scale_pc"] == 500000000
        results.append(dict(case="hecate-"+view, status="passed"))
        _, layer = capture("planets-"+view, ["--view", view, "--exoplanets", "--radius", "10000"])
        assert layer["visible_planet_galaxy_tracers"][0] > 0
        results.append(dict(case="planets-"+view, status="passed"))
    for name, identity, sky_only in [("unlinked-planet", "Kepler-1711 b", False),
                                      ("unknown-distance-planet", "Kepler-1984 b", True),
                                      ("unknown-distance-galaxy", "hecate-v1.1:3883657", True)]:
        report, layer = capture(name, ["--view", "external", "--object-id", identity])
        assert layer["selected"] == identity.split(":")[-1]
        assert layer["selected_marker_on_screen"]
        if sky_only:
            assert report["sky"]
        results.append(dict(case=name, status="passed"))
    _, layer = capture("structure-tracers", ["--view", "external", "--structure-tracers", "--radius", "30000"])
    assert layer["visible_planet_galaxy_tracers"][2] > 1000
    results.append(dict(case="structure-tracers", status="passed"))
    _, layer = capture("hecate-native-atlas", ["--catalogue", "galaxies", "--object-id", "hecate-v1.1:2"])
    assert layer["selected"] == "2" and layer["selected_marker_on_screen"]
    results.append(dict(case="hecate-native-atlas", status="passed"))
    (OUTPUT / "native-report.json").write_text(json.dumps(dict(status="passed", cases=results,
        scope="Real native GPU captures. Search/control logic also has Rust tests; not an exhaustive manual gesture test."), indent=2)+"\n")


if __name__ == "__main__":
    main()
