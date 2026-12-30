#!/usr/bin/env python3
"""Capture real main-map highlights and measured native terrain, with source checks."""
import hashlib
import json
from pathlib import Path
import subprocess
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / 'datasets/galaxy_atlas'
OUT = DATA / 'native-verification'


def capture(name, arguments):
    path = OUT / (name + '.png')
    path.unlink(missing_ok=True)
    path.with_suffix('.json').unlink(missing_ok=True)
    subprocess.run([str(ROOT / 'target/release/starmaps-app'), *arguments,
                    '--smoke-screenshot', str(path)], cwd=ROOT, timeout=120, check=True)
    report = json.loads(path.with_suffix('.json').read_text())
    assert report['status'] == 'captured_native_rust_gpu_viewer'
    pixels = np.array(Image.open(path).convert('RGB'))
    assert np.unique(pixels.reshape(-1, 3), axis=0).shape[0] > 1000
    return report


def main():
    OUT.mkdir(exist_ok=True, parents=True)
    data = json.loads((DATA / 'scifi-stars.json').read_text())
    checks = []
    for key, value, catalogue, name in [('work', 'bob-2', 'hipparcos-1997', 'bob2'),
                                      ('universe', 'bobiverse', 'gaia-dr4', 'gaia-bobiverse')]:
        d = capture('fiction-main-' + name, ['--catalogue', catalogue, '--fiction-' + key, value])
        subset = d['fiction_subset']
        expected = {r['id']: r['position_pc'] for r in data['records']
                    if value in r[key + '_ids'] and r['position_pc'] is not None}
        assert {g['id']: g['position_pc'] for g in subset['glyphs']} == expected
        assert not subset['base_catalogue_modified'] and subset['native_star_colours_preserved']
        assert d['scene_records'] > 100 and d['catalogue'] == catalogue and not d['sky']
        checks.append(dict(view=name, highlighted=len(expected), base_scene_records=d['scene_records'],
                           native_positions_and_colours_preserved=True))
    a = capture('mars-drive', ['--mars-demo'])['mars_drive']
    b = capture('mars-drive-route100', ['--mars-distance', '100'])['mars_drive']
    for d in [a, b]:
        assert d['real_height_data'] and d['height_exaggeration'] == 1
        assert d['model_triangles'] == 199309
        assert d['renderer'] == 'perspective_correct_gpu_depth_buffer' and d['rover_textured']
    assert a['site']=='mastcam_stereo' and a['terrain_triangles']==500000
    assert a['texture_size']==[8192,8192] and a['wheel_contact_count']==6
    assert a['contact_residual_m']<.015
    assert a['height_sha256']==hashlib.sha256((ROOT/'datasets/mars_demo/stereo/height.f32').read_bytes()).hexdigest()
    assert b['real_orthophoto'] and b['terrain_triangles']==1179648
    assert b['texture_size']==[3072,3072]
    assert b['height_sha256']==hashlib.sha256((ROOT/'datasets/mars_demo/height.f32').read_bytes()).hexdigest()
    assert abs(b['distance_m'] - 100) < .001 and a['distance_m'] == 0
    assert abs(a['height_m'] - b['height_m']) > .01
    assert np.hypot(a['east_m'] - b['east_m'], a['north_m'] - b['north_m']) > 10
    checks.append(dict(view='mars-drive', initial=a, route_100m=b))
    report = dict(ok=True, release_sha256=hashlib.sha256((ROOT / 'target/release/starmaps-app').read_bytes()).hexdigest(), checks=checks)
    (OUT / 'fiction-mars-report.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
