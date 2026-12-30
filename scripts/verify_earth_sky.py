#!/usr/bin/env python3
"""Capture the real GPU Earth sky, including a pixel check of star colours."""
import json
from pathlib import Path
import subprocess
from PIL import Image

ROOT=Path(__file__).resolve().parents[1]
OUTPUT=ROOT/"datasets/earth-sky/verification"


def capture(name,args):
    path=OUTPUT/(name+".png")
    with path.with_suffix(".log").open("w") as log:
        subprocess.run([str(ROOT/"target/release/starmaps-app"),"--view","sky",*args,"--smoke-screenshot",str(path)],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=90)
    report=json.loads(path.with_suffix(".json").read_text())
    earth=report["earth_observer"]
    assert earth["ready"] and not earth["error"],earth
    assert abs(earth["observer"]["latitude_deg"]-53.3498)<1e-6
    assert abs(earth["observer"]["longitude_deg"]+6.2603)<1e-6
    assert len(earth["bodies"])==9
    assert all(b["altaz_deg"][1]>=0 for b in earth["body_checks"])
    print(name,len(report["sky_layers"]["selected_constellations"]),report["sky_layers"]["pattern_edges_on_screen"],[b["name"] for b in earth["body_checks"]],flush=True)
    return report,path


def main():
    OUTPUT.mkdir(parents=True,exist_ok=True)
    now,_=capture("dublin-now",["--constellations","all"])
    assert now["earth_observer"]["live"]
    assert len(now["sky_layers"]["selected_constellations"])==88
    rect=now["plot_rect"]
    assert rect[1]<now["earth_observer"]["horizon_y"]<rect[1]+rect[3]
    common=["--sky-utc","2026-12-26T21:00:00","--sky-pattern","ori","--no-constellation-names"]
    none,none_path=capture("dublin-night-no-figures",[*common,"--constellations","none"])
    all_figures,all_path=capture("dublin-night-all-figures",[*common,"--constellations","all"])
    assert none["sky_layers"]["pattern_edges_on_screen"]==0
    assert all_figures["sky_layers"]["pattern_edges_on_screen"]>0
    assert none["colour_histogram"]==all_figures["colour_histogram"]
    assert none["glyph_checks"]==all_figures["glyph_checks"]
    before,after=Image.open(none_path),Image.open(all_path)
    unchanged=0
    for star in none["glyph_checks"]:
        xy=tuple(round(v*none["pixels_per_point"]) for v in star["logical_xy"])
        unchanged+=before.getpixel(xy)==after.getpixel(xy)
    assert unchanged>=len(none["glyph_checks"])*.95,(unchanged,len(none["glyph_checks"]))
    selected,_=capture("dublin-night-selected-figures",[*common,"--constellations","ori,uma"])
    assert set(selected["sky_layers"]["selected_constellations"])=={"ori","uma"}
    assert any(v["name"]=="Betelgeuse" for v in selected["sky_layers"]["pattern_anchor_checks"])
    east,_=capture("dublin-night-planets",["--sky-utc","2026-12-26T21:00:00","--sky-azimuth","90","--constellations","all"])
    assert len(east["earth_observer"]["body_checks"])>0
    (OUTPUT/"native-report.json").write_text(json.dumps(dict(status="passed",cases=5,
        star_core_pixels_unchanged=unchanged,star_core_pixels_tested=len(none["glyph_checks"]),
        native_colour_histogram_unchanged=True,observer="Dublin city centre",all_constellations=88,
        note="Position markers are schematic sizes; only above-horizon bodies are rendered."),indent=2)+"\n")


if __name__=="__main__":main()
