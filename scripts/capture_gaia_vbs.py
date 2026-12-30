#!/usr/bin/env python3
"""Capture the native Gaia sky with/without VBS and verify unchanged External membership."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))
from starmaps.hipparcos_download import file_sha256


def main():
    output = ROOT/'assets/images/generated/gaia-vbs'
    output.mkdir(parents=True, exist_ok=True)
    protected = [ROOT/'data/processed/catalogue_sources.json',
                 ROOT/'data/processed/updated_merged_star_exo_data.json',
                 ROOT/'data/raw/heasarc_bsc5p.tdat.gz']
    before = {str(p.relative_to(ROOT)): file_sha256(p) for p in protected}
    frames = []
    for name, view, extra, expected in [
        ('gaia-vbs-sky', 'sky', [], 11886),
        ('main-only-sky', 'sky', ['--no-vbs'], 11848),
        ('gaia-vbs-external', 'external', [], 190782),
    ]:
        path = output/(name+'.png')
        # Publish only a validated capture; closing/changing a test window must
        # not overwrite an earlier successful reference image.
        with tempfile.TemporaryDirectory(dir=output, prefix='.capture-') as d:
            candidate = Path(d)/path.name
            subprocess.run([str(ROOT/'target/release/starmaps-app'), '--catalogue', 'gaia-dr4',
                            '--view', view, '--radius', '100', *extra,
                            '--smoke-screenshot', str(candidate)], cwd=ROOT, check=True, timeout=60)
            frame = json.loads(candidate.with_suffix('.json').read_text())
            assert frame['sky'] == (view == 'sky') and frame['radius_pc'] == 100
            assert frame['scene_records'] == frame['eligible'] == expected
            assert frame['on_screen_glyphs'] > 0 and frame['vbs']['added_sky_only'] == 38
            assert all(value > 0 for value in frame['colour_histogram'])
            candidate.replace(path)
            candidate.with_suffix('.json').replace(path.with_suffix('.json'))
        frames.append({**frame, 'image': str(path.relative_to(ROOT))})
    assert before == {str(p.relative_to(ROOT)): file_sha256(p) for p in protected}
    (output/'report.json').write_text(json.dumps({
        'status': 'captured_three_native_rust_gpu_windows', 'frames': frames,
        'unchanged_inputs': before,
        'limits': 'Separate native invocations; positions/bands/3D exclusion independently checked by verify_gaia_vbs.py.',
    }, indent=2)+'\n')
    print(output/'report.json')


if __name__ == '__main__':
    main()
