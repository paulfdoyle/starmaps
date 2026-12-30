#!/usr/bin/env python3
"""Verify native cold loading + genuine live arrivals, without timing exclusions.

./target/release/starmaps-app --galaxy-loading-stress-report NEW_OUTPUT_DIR
python3 scripts/verify_initial_galaxy_loading.py NEW_OUTPUT_DIR

The directory must have no cold-thumbnails subdirectory at launch. Original
source files and download controls are never modified. The test mirrors the
HECATE index to its own STOP-protected control directory and reads live SGA
metadata through the normal application path. No frame warm-up is excluded.
"""
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]


def percentile(values, fraction):
    ordered = sorted(values)
    if not ordered:
        return 0.
    import math
    return ordered[math.ceil((len(ordered) - 1) * fraction)]


def verify(output):
    report = json.loads((output / 'report.json').read_text())
    frames = report['frames']
    initial = json.loads((output / 'initial-indexes.json').read_text())
    initial_ids = {int(i) for src in initial.values() for i in src['available_pgcs']}
    events = report['arrival_events']
    completed = [e for e in events if e['loaded_seconds'] is not None]
    arrival_proof = []
    for event in completed:
        key = event['render_key']
        assert key not in initial_ids, 'Replayed initial objects are not genuine new arrivals'
        assert event['loaded_seconds'] >= event['discovered_seconds'] >= 0
        src = initial['sga' if key >= 1 << 62 else 'hecate']
        store = Path(src['store'])
        receipt = json.loads((store / f'verified/{key // 1024}/{key}.json').read_text())
        digest = hashlib.sha256((store / receipt['image_path']).read_bytes()).hexdigest()
        assert digest == receipt['image_sha256'] == event['image_sha256']
        assert receipt['ra_deg'] == event['ra_deg'] and receipt['dec_deg'] == event['dec_deg']
        arrival_proof.append(dict(render_key=key, native_pgc=event['native_pgc'],
                                  provider=event['provider'], retrieved_utc=receipt.get('retrieved_utc'),
                                  discovered_seconds=event['discovered_seconds'],
                                  loaded_seconds=event['loaded_seconds'],
                                  preparation_latency_seconds=event['loaded_seconds']-event['discovered_seconds'],
                                  source_sha256=digest))
    ingest = [f for f in frames if f['received']]
    loading = [f for f in frames if f['phase'] not in ('window_startup',)]
    overlap = [e for e in completed if any(
        f['seconds'] >= e['loaded_seconds'] and f['seconds'] < e['loaded_seconds'] + .1
        and f['initial_loaded'] < report['initial_eligible'] for f in frames)]
    first_published = next((i for i, f in enumerate(frames) if f['published'] > 0), len(frames))
    # Native decoded/model cache misses prove the fresh override did not reuse
    # the thumbnails prepared in an earlier run. OS/driver caches are untouched.
    overview = report['overview']
    checks = {
        'completed_initial_load_and_arrival_tail': report['completed'],
        'background_window': report['background_window'],
        'recorded_from_empty_cache': bool(frames) and frames[0]['seconds'] < .2 and frames[0]['loaded'] == 0,
        'no_warmup_frames_removed': report['no_warmup_excluded'],
        'all_initial_sources_prepared': bool(frames) and frames[-1]['initial_loaded'] == report['initial_eligible'],
        'actual_cold_derivative_preparation': overview['persistent_thumbnail_hits'] == 0 and overview['persistent_thumbnail_misses'] >= report['initial_eligible'],
        'no_source_errors': overview['failed_images'] == 0 and not report['detail_error'] and not report['error'],
        'real_new_arrivals_validated': len(arrival_proof) >= 5,
        'arrivals_prepared_before_initial_backlog_finishes': len(overlap) >= 5,
        'real_ingestion_over_multiple_frames': len(ingest) >= 100,
        'published_geometry_stays_available': first_published < len(frames) and all(f['published'] > 0 for f in frames[first_published:]),
        'orbit_during_preparation': len({tuple(round(v, 3) for v in f['camera_right']) for f in ingest}) > 50,
        'zoom_during_preparation': any(f['view'] == 'detail_zoom' and f['received'] > 0 for f in frames),
        'dense_detail_while_loading': any(f['inspection_points'] == 24576 and f['initial_loaded'] < report['initial_eligible'] for f in frames),
        'detailed_point_budget': all(f['points'] <= 240000 for f in frames),
        'native_p95_under_20_ms': report['all_frames']['p95_ms'] <= 20.,
        'no_native_frame_over_33_ms': report['all_frames']['over_33_ms'] == 0,
    }
    fields = ['frame_ms','update_ms','poll_ms','pump_ms','sync_ms','gpu_pipeline_ms','gpu_upload_ms','gpu_prepare_ms']
    latencies = [a['preparation_latency_seconds'] for a in arrival_proof]
    summary = {k: v for k, v in report.items() if k not in ('frames', 'arrival_events')}
    summary.update(
        arrival_count_validated=len(arrival_proof), arrivals_loaded_during_initial_queue=len(overlap),
        arrival_latency_seconds=dict(median=percentile(latencies,.5),p95=percentile(latencies,.95),max=max(latencies,default=0)),
        component_max_ms={k:max((f[k] for f in frames if k in f),default=None) for k in fields},
        shape_loading_frames=dict(frames=len(loading),p95_ms=percentile([f['frame_ms'] for f in loading],.95),max_ms=max((f['frame_ms'] for f in loading),default=0)),
        ten_slowest_frames=sorted(frames,key=lambda f:f['frame_ms'],reverse=True)[:10],
        checks=checks,passed=all(checks.values()))
    (output/'arrival-verification.json').write_text(json.dumps(arrival_proof,indent=2)+'\n')
    (output/'verification.json').write_text(json.dumps(summary,indent=2)+'\n')
    print(json.dumps(summary,indent=2))
    return summary['passed']


if __name__ == '__main__':
    sys.exit(0 if verify(Path(sys.argv[1])) else 1)
