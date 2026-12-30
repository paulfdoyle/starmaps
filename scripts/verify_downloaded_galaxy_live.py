#!/usr/bin/env python3
"""Verify native app timing, real source provenance and cold/warm LOD transitions.

cargo run --release -p starmaps-app -- --galaxy-downloaded-stress-report OUTPUT_DIR
.venv/bin/python scripts/verify_downloaded_galaxy_live.py OUTPUT_DIR

The native window always remains inactive and behind other windows. It saves
per-frame measurements and ten actual framebuffer captures, then closes itself.
"""
import csv
import math
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]



def line(ra, dec):
    ra, dec = np.radians([ra, dec])
    return np.array([np.cos(dec) * np.cos(ra), np.cos(dec) * np.sin(ra), np.sin(dec)])


def explain_overlap(frame, target, inventory):
    """Independently reproduce an alternate HECATE hit from native receipt data.

    The production picker chooses the smallest current hit box under the cursor;
    it does not promise the camera-focus target when two projected boxes overlap.
    Keep every mismatch in the report, and accept it only with geometric proof.
    """
    key = frame['picked']
    if key is None or key >= 1 << 62:
        return None  # Do not infer a missing SGA distance to excuse a mismatch.
    store = Path(inventory['hecate_index_snapshot']['store'])
    receipt = json.loads((store / f'verified/{key // 1024}/{key}.json').read_text())
    if hashlib.sha256((store / receipt['image_path']).read_bytes()).hexdigest() != receipt['image_sha256']:
        return None
    native = receipt['native_row']
    ra, dec = np.radians([target['ra_deg'], target['dec_deg']])
    camera = np.array([[np.sin(ra), -np.cos(ra), 0.],
                       [np.sin(dec) * np.cos(ra), np.sin(dec) * np.sin(ra), -np.cos(dec)],
                       [np.cos(dec) * np.cos(ra), np.cos(dec) * np.sin(ra), np.sin(dec)]])
    right = frame['seconds'] * .17
    up = .5 + math.sin(frame['seconds'] * .11) * .4
    old = camera.copy()
    camera[0] = old[0] * math.cos(right) - old[2] * math.sin(right)
    camera[2] = old[0] * math.sin(right) + old[2] * math.cos(right)
    old = camera.copy()
    camera[1] = old[1] * math.cos(up) + old[2] * math.sin(up)
    camera[2] = -old[1] * math.sin(up) + old[2] * math.cos(up)
    centre = line(target['ra_deg'], target['dec_deg']) * target['distance_mpc']
    other = line(receipt['ra_deg'], receipt['dec_deg']) * float(native['D'])
    radius = target['distance_mpc'] * math.tan(math.radians(target['semi_major_arcmin'] / 60.))
    factor = frame['diameter'] / (4. * radius)  # Orthographic test pose, exactly.
    xy = (camera @ (other - centre))[:2] * factor
    diameter = 4. * float(native['D']) * math.tan(math.radians(float(native['R1']) / 60.)) * factor
    def width(d):
        return max(d, 6.) + 4. if max(d, 6.) < 14. else d
    other_width, target_width = width(diameter), width(frame['diameter'])
    contains = np.linalg.norm(xy) <= 6. if other_width < 24. else np.max(np.abs(xy)) <= other_width / 2.
    if not contains or other_width > target_width + .005:
        return None
    return {'seconds': frame['seconds'], 'target': frame['target'], 'picked': key,
            'offset_pixels': xy.tolist(), 'picked_hit_width': other_width,
            'target_hit_width': target_width, 'at_detail_transition': frame['crossing'],
            'reason': 'Native projected hit boxes overlap; existing picker prefers the smaller box'}


def verify(output):
    report = json.loads((output / 'report.json').read_text())
    frames = report['frames']
    detail = [f for f in frames if f['phase'] == 'detail_transitions']
    inventory = report['inventory']
    targets = inventory['targets']
    # Verify all four target sources, including the two without framebuffer
    # close-ups. SGA uses only its explicit native PGC distance link.
    raw = ROOT / 'datasets/galaxy_atlas/raw/HECATE_v1.1.csv'
    assert hashlib.sha256(raw.read_bytes()).hexdigest() == '5fdac28e04939c815ce3ddca2307ab26546255dd7526ec34a902908e9556fa7f'
    wanted = {t['native_pgc'] for t in targets}
    native_distances = {}
    with raw.open() as stream:
        for row in csv.DictReader(stream):
            if int(row['PGC']) in wanted:
                native_distances[int(row['PGC'])] = float(row['D'])
    for t in targets:
        key = t['render_key']
        store = Path(inventory['sga_index_snapshot' if key >= 1 << 62 else 'hecate_index_snapshot']['store'])
        receipt = json.loads((store / f'verified/{key // 1024}/{key}.json').read_text())
        assert hashlib.sha256((store / receipt['image_path']).read_bytes()).hexdigest() == t['source_sha256']
        assert receipt['ra_deg'] == t['ra_deg'] and receipt['dec_deg'] == t['dec_deg']
        assert abs(native_distances[t['native_pgc']] - t['distance_mpc']) < 1e-10
        if key >= 1 << 62:
            assert receipt['native_pgc'] == t['native_pgc']
    per_target = []
    overlap_checks = []
    for target in targets:
        key = target['render_key']
        rows = [f for f in detail if f['target'] == key]
        points = lambda f: f['model_points']
        mismatches = [f for f in rows if f['picked'] != key]
        overlaps = [explain_overlap(f, target, inventory) for f in mismatches]
        overlap_checks.extend(o for o in overlaps if o is not None)
        episodes = []
        start = None
        ready = None
        for f in rows:
            if f['selected']:
                if start is None:
                    start = f['seconds']
                if ready is None and f['model_points'] == 24576:
                    ready = f['seconds']
            elif start is not None:
                episodes.append(None if ready is None else (ready - start) * 1000.)
                start = ready = None
        per_target.append({
            'render_key': key, 'catalogue': target['catalogue'], 'frames': len(rows),
            'coarse_3d': any(f['representation'] == 'low_poly_volume' for f in rows),
            'intermediate_32': any(not f['selected'] and points(f) == 32 and 14 <= f['diameter'] < 32 for f in rows),
            'preview_1536': any(not f['selected'] and points(f) == 1536 for f in rows),
            'selected_24576': any(f['selected'] and points(f) == 24576 for f in rows),
            'deselection_releases_dense_model': all(f['cached_limit'] <= 1536 for f in rows if not f['selected']),
            'no_missing_target_frames': bool(rows) and all(f['target_drawn'] and f['representation'] != 'missing' for f in rows),
            'picking_matches_without_overlap': bool(rows) and all(f['picked'] == key for f in rows),
            'picking_matches_or_proven_current_overlap': bool(rows) and all(o is not None for o in overlaps),
            'projection_overlap_count': len(mismatches),
            'native_centre_unchanged': bool(rows) and all(f['centre_error'] < 1e-10 for f in rows),
            'transitions_during_refresh': sum(f['crossing'] and f['pending'] for f in rows),
            'selected_detail_ready_ms_by_pass': episodes,
        })
    source_checks = []
    for capture in report['captures']:
        audit = capture['audit']
        key = capture['target']
        target = next(t for t in targets if t['render_key'] == key)
        store = Path(inventory['sga_index_snapshot' if key >= 1 << 62 else 'hecate_index_snapshot']['store'])
        receipt = json.loads((store / f'verified/{key // 1024}/{key}.json').read_text())
        source = store / receipt['image_path']
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        assert digest == audit['image_sha256'] == target['source_sha256'], (key, 'source hash')
        assert audit['native_ra_deg'] == receipt['ra_deg'] == target['ra_deg']
        assert audit['native_dec_deg'] == receipt['dec_deg'] == target['dec_deg']
        assert audit['native_distance'] == target['distance_mpc']
        assert audit['generated_depth'] and audit['photo_surfaces_in_scene'] == 0
        ra, dec = np.radians([target['ra_deg'], target['dec_deg']])
        centre = np.array([np.cos(dec) * np.cos(ra), np.cos(dec) * np.sin(ra), np.sin(dec)]) * target['distance_mpc']
        np.testing.assert_allclose(audit['centre_world'], centre, atol=1e-10)
        representation = audit['representation']
        checked = 0
        if representation == 'low_poly_volume':
            assert audit['model_triangles'] == 8
            axes = np.array(audit['axes_world'])
            assert np.isfinite(axes).all() and np.linalg.det(axes) > 0
        else:
            assert representation == 'photo_coloured_volume'
            if capture['selected'] or audit['model_points'] >= 1536:
                colours = set(map(tuple, np.asarray(Image.open(source).convert('RGB')).reshape(-1, 3)))
                for point in audit['point_checks']:
                    assert tuple(point['rgb']) in colours, (key, 'source colour')
                    world = centre + np.array(point['offset_unit']) * audit['model_radius']
                    np.testing.assert_allclose(world, point['world_position'], atol=1e-10)
                    checked += 1
        image = output / f"transition-{capture['capture']}.png"
        assert Image.open(image).size == (2880, 1800)
        source_checks.append({'capture': image.name, 'render_key': key, 'representation': representation,
                              'model_points': audit['model_points'], 'source_sha256': digest,
                              'independent_source_colour_checks': checked})
    checks = {
        'completed_background_run': report['completed'] and report['background_window'],
        'all_eligible_sources_validated': inventory['validated_models'] == inventory['eligible_native_3d'] and not inventory['load_errors'],
        'no_source_revalidation_errors': not report['error'],
        'real_sources_revalidated_during_motion': report['source_reload_batches'] >= 20,
        'full_published_population_retained': bool(frames) and all(f['published'] == report['published_expected'] for f in frames),
        'all_4_targets_cross_all_lods': len(per_target) == 4 and all(all(t[k] for k in ('coarse_3d', 'intermediate_32', 'preview_1536', 'selected_24576')) for t in per_target),
        'deselection_releases_dense_models': all(t['deselection_releases_dense_model'] for t in per_target),
        'no_missing_shapes': all(t['no_missing_target_frames'] for t in per_target),
        'picking_uses_current_native_bounds': all(t['picking_matches_or_proven_current_overlap'] and t['native_centre_unchanged'] for t in per_target),
        'transition_frames_pick_target': all(f['picked'] == f['target'] for f in detail if f['crossing']),
        'transitions_overlap_refreshes': all(t['transitions_during_refresh'] >= 6 for t in per_target),
        'detailed_point_budget_respected': all(f['points'] <= 240000 for f in frames),
        'p95_below_20_ms': report['all_frames']['p95_ms'] <= 20.,
        'no_frame_over_33_ms': report['all_frames']['over_33_ms'] == 0,
        'no_75_ms_frame': report['all_frames']['max_ms'] < 75.,
        '10_native_captures_verified': len(source_checks) == 10,
    }
    summary = {k: v for k, v in report.items() if k not in ('frames', 'inventory', 'captures')}
    summary['inventory'] = {k: v for k, v in inventory.items() if not k.endswith('_index_snapshot')}
    summary.update(targets=per_target, source_checks=source_checks, independently_explained_overlaps=overlap_checks, checks=checks, passed=all(checks.values()))
    (output / 'verification.json').write_text(json.dumps(summary, indent=2) + '\n')
    print(json.dumps(summary, indent=2))
    return summary['passed']


if __name__ == '__main__':
    output = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'datasets/galaxy-images/volume-review/downloaded-live/current'
    sys.exit(0 if verify(output) else 1)
