#!/usr/bin/env python3
"""Bounded local catalogue health check; never starts workers or contacts sources."""
import argparse
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from starmaps.gaia_async import durable_json

VOLUME = Path('/Volumes/STARMAP')
SNAPSHOT = ROOT / 'datasets/galactic-acquisition/monitor-latest.json'
CONTROLS = ('galactic-acquisition', 'stellar-bulk', 'extragalactic-acquisition',
            'glade-plus', 'galaxy-images', 'sga-2020', 'jpl-sbdb', 'extragalactic-render')
FILES = ('continuous-status.json', 'status.json', 'completion.json', 'manifest.json',
         'native-manifest.json', 'publisher-status.json', 'scientific-review-blocker.json')
FIELDS = set('format phase status updated_utc verified_utc pid child_pid job completed_jobs '
             'waiting scientifically_blocked_or_stopped rows unique_spkids fields '
             'new_verified_images reused_observations verified_images session_wire_bytes '
             'counts error native_rows verified_products planned_products native_bytes_verified '
             'planned_native_bytes verified_parameter_rows_by_release '
             'rows_are_overlapping_release_measurements current_default counts_total_and_galaxy '
             'updated_unix identity_census_exact'.split())
PROCESS_TERMS = ('run_catalogue_acquisition.py run', 'download_galaxy_images.py run',
                 'download_sga.py run', 'download_jpl_sbdb.py run',
                 'publish_galaxy_catalogues.py --watch')


def small_json(path):
    if path.stat().st_size > 4 * 2**20:
        raise ValueError(f'Metadata exceeds monitoring budget: {path}')
    return json.loads(path.read_text())


def held(path):
    with path.open('r') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return False
        except BlockingIOError:
            return True


def check(write=True):
    old = small_json(SNAPSHOT) if SNAPSHOT.exists() else {}
    previous = old.get('controls', {})
    now = time.time()
    elapsed = now - old.get('checked_unix', now)
    controls, errors = {}, []
    worker_terms = set(PROCESS_TERMS)
    for name in CONTROLS:
        path = ROOT / 'datasets' / name
        entry = {}
        try:
            for filename in FILES:
                source = path / filename
                if source.exists():
                    entry[filename] = {k: v for k, v in small_json(source).items() if k in FIELDS}
            entry['locks'] = {p.name: held(p) for p in path.glob('.*lock')}
            entry['stop_or_blocker'] = [p.name for p in
                (path / 'STOP', path / 'CONTINUOUS_STOP', path / 'scientific-review-blocker.json') if p.exists()]
            ready = path / 'ready-jobs.json'
            if ready.exists():
                pins = []
                for job in small_json(ready)['jobs']:
                    worker_terms.add(job['script'] + ' run')
                    plan = (ROOT / job['work'] / 'plan.json').resolve()
                    if not plan.is_relative_to(ROOT / 'datasets') or plan.stat().st_size > 4 * 2**20:
                        raise ValueError('Plan outside bounded local metadata')
                    with plan.open('rb') as stream:
                        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
                    pins.append({'job': job['id'], 'plan_pin_matches': digest == job['plan_sha256']})
                entry['ready_plan_checks'] = pins
        except (OSError, ValueError, KeyError) as error:
            errors.append({'control': name, 'error': str(error)})
        controls[name] = entry
    process_rows = subprocess.run(['ps', '-axo', 'pid,etime,command'],
        capture_output=True, text=True, check=True).stdout.splitlines()
    processes = [row for row in process_rows if any(term in row for term in worker_terms)]
    mounted = os.path.ismount(VOLUME)
    internal = shutil.disk_usage(ROOT).free / 2**30
    external = shutil.disk_usage(VOLUME).free / 2**30 if mounted else None
    interval = {'seconds': elapsed}
    image_counts = {}
    for name, prefix in [('galaxy-images', 'hecate'), ('sga-2020', 'sga')]:
        current = controls[name].get('status.json', {})
        before = previous.get(name, {}).get('status.json', {})
        image_counts[prefix] = current.get('verified_images')
        if 'verified_images' in current and 'verified_images' in before:
            delta = current['verified_images'] - before['verified_images']
            interval[prefix + '_new_verified_images'] = delta
            interval[prefix + '_verified_images_per_minute'] = delta / max(1, elapsed) * 60
        if 'session_wire_bytes' in current and 'session_wire_bytes' in before:
            transferred = current['session_wire_bytes'] - before['session_wire_bytes']
            interval[prefix + '_wire_bytes'] = transferred
            interval[prefix + '_observed_wire_bytes_per_second'] = transferred / max(1, elapsed)
    checks = {'metadata_readable': not errors, 'external_mounted': mounted,
              'reserve_safe': external is not None and min(internal, external) > 20,
              'pins_match': all(p['plan_pin_matches'] for c in controls.values()
                                for p in c.get('ready_plan_checks', []))}
    for name, label in [('galaxy-images', 'hecate'), ('sga-2020', 'sga')]:
        entry = controls[name]
        checks[label + '_lock'] = entry.get('locks', {}).get('.runner.lock', False)
        checks[label + '_progress'] = elapsed < 300 or interval.get(label + '_new_verified_images', 0) > 0
    checks['publisher_lock'] = controls['extragalactic-render'].get('locks', {}).get('.publisher.lock', False)
    checks['known_stellar_blocker_unchanged'] = (
        previous.get('stellar-bulk', {}).get('scientific-review-blocker.json') ==
        controls['stellar-bulk'].get('scientific-review-blocker.json'))
    workers = {name: v['continuous-status.json']['child_pid'] for name, v in controls.items()
               if v.get('continuous-status.json', {}).get('phase') == 'worker_running'}
    checks['active_workers_exist'] = all(any(row.strip().startswith(str(pid) + ' ')
        for row in processes) for pid in workers.values())
    healthy = all(checks.values())
    old.update({'checked_unix': now, 'checked_utc': datetime.now(timezone.utc).isoformat(),
        'controls': controls, 'internal_free_gib': internal, 'external_mounted': mounted,
        'external_free_gib': external, 'processes': processes, 'interval': interval,
        'monitor_health_checks': checks, 'monitor_read_errors': errors,
        'heartbeat_decision': {'decision': 'DONT_NOTIFY' if healthy else 'REQUIRES_REVIEW',
            'reason': 'Local health checks only; investigate changed conditions before notifying or resuming.'}})
    if write:
        durable_json(SNAPSHOT, old)
    return {'health_checks': checks, 'requires_review': not healthy,
        'verified_images': image_counts, 'free_gib': {'internal': internal, 'external': external},
        'interval': interval, 'active_workers': workers, 'metadata_errors': errors,
        'snapshot': str(SNAPSHOT)}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--no-write', action='store_true')
    args = parser.parse_args()
    print(json.dumps(check(not args.no_write), indent=2))
