#!/usr/bin/env python3
"""Prepare native centres for the opt-in native-window 200k rendering test.

python3 scripts/verify_galaxy_live_stress.py [OUTPUT_DIR]
cargo run --release -p starmaps-app -- --galaxy-stress-report OUTPUT_DIR
python3 scripts/verify_galaxy_live_stress.py --check OUTPUT_DIR

Set STARMAPS_STRESS_BACKGROUND=1 to keep the test window inactive and behind
other windows. The test captures its framebuffer and closes after measurement.

The fixture contains real catalogue centres, not downloaded photographs.
Only missing angular sizes use an explicitly counted illustrative fallback.
"""
import csv
import hashlib
import json
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]

def prepare(output):
    source = ROOT / 'datasets/galaxy_atlas/raw/HECATE_v1.1.csv'
    output.mkdir(parents=True, exist_ok=True)
    rows = bytearray()
    count = fallback = 0
    with source.open() as stream:
        for row in csv.DictReader(stream):
            def number(key, default=0.):
                try:
                    value = float(row[key])
                    return value if abs(value) < float('inf') else default
                except (ValueError, KeyError):
                    return default
            distance = number('D')
            if distance <= 0:
                continue
            radius = number('R1')
            if radius <= 0:
                radius = .5
                fallback += 1
            rows.extend(struct.pack('<Q7d', int(row['PGC']), number('RA'), number('DEC'),
                                    distance, radius, number('R2', radius), number('PA'), number('T', -5.)))
            count += 1
            if count == 200_000:
                break
    assert count == 200_000
    (output / 'fixture.bin').write_bytes(b'GSTRESS1' + struct.pack('<I', count) + rows)
    metadata = dict(count=count, source=str(source), source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
                    native_centres=True, downloaded_photographs=False,
                    geometry='Illustrative Andromeda sampler, 32 points per source, production octahedral LOD',
                    fallback_angular_radius_arcmin=.5, fallback_angular_size_count=fallback)
    (output / 'fixture.json').write_text(json.dumps(metadata, indent=2) + '\n')
    print(json.dumps(metadata, indent=2))

def check(output):
    report = json.loads((output / 'report.json').read_text())
    frames = report['frames']
    refresh = report['refresh_phase']
    publications = report['publication_frames']
    checks = {
        'completed_40_second_run': report['completed'] and frames and frames[-1]['seconds'] >= 39.9,
        'at_least_12_source_refreshes': report['refreshes_requested'] >= 12,
        'all_refreshes_published': publications['frames'] == report['refreshes_requested'],
        'all_200000_shapes_retained': bool(frames) and all(f['published'] == 200000 and f['drawn'] == 200000 for f in frames),
        'continuous_orbit': bool(frames) and len({tuple(round(v, 3) for v in f['camera_right']) for f in frames}) > 100,
        'continuous_zoom': bool(frames) and max(f['view_scale_mpc'] for f in frames) / min(f['view_scale_mpc'] for f in frames) > 1.5,
        'refresh_p95_below_20_ms': refresh['frames'] > 500 and refresh['p95_ms'] <= 20.,
        'no_refresh_frame_over_33_ms': refresh['frames'] > 500 and refresh['over_33_ms'] == 0,
        'publication_frames_below_25_ms': publications['frames'] > 0 and publications['max_ms'] <= 25.,
        'no_75_ms_frame_in_entire_run': bool(frames) and max(f['frame_ms'] for f in frames) < 75.,
    }
    summary = {k: v for k, v in report.items() if k != 'frames'}
    summary['checks'] = checks
    summary['passed'] = all(checks.values())
    (output / 'verification.json').write_text(json.dumps(summary, indent=2) + '\n')
    print(json.dumps(summary, indent=2))
    return summary['passed']

if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == '--check':
        sys.exit(0 if check(Path(sys.argv[2])) else 1)
    prepare(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'datasets/galaxy-images/volume-review/live-stress/current')
