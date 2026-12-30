#!/usr/bin/env python3
"""Run reviewed catalogue jobs continuously; hourly reporting never gates work."""
import argparse
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from starmaps.galactic_acquisition import guard, VOLUME
from starmaps.gaia_async import durable_json
from starmaps.hipparcos_download import file_sha256

WORK = ROOT / 'datasets/galactic-acquisition'
QUEUE = WORK / 'ready-jobs.json'
STATUS = WORK / 'continuous-status.json'
SCRIPTS = {'download_rms_followup.py', 'download_gaia_red_clump.py',
           'download_ps1_rrlyrae.py', 'download_stellar_bulk.py', 'download_extragalactic.py',
           'download_glade.py', 'download_galaxy_images.py', 'download_sga.py',
           'download_jpl_sbdb.py'}


def now():
    return datetime.now(timezone.utc).isoformat()


def held(path):
    if not path.exists():
        return False
    with path.open('r') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return False
        except BlockingIOError:
            return True


def load_jobs():
    document = json.loads(QUEUE.read_text())
    jobs = document['jobs']
    if len({j['id'] for j in jobs}) != len(jobs):
        raise ValueError('Duplicate reviewed job IDs')
    for job in jobs:
        if job['script'] not in SCRIPTS:
            raise ValueError('Unreviewed worker script')
        work = (ROOT / job['work']).resolve()
        if not work.is_relative_to(ROOT / 'datasets'):
            raise ValueError('Worker control path outside datasets')
        if file_sha256(work / 'plan.json') != job['plan_sha256']:
            raise ValueError('Reviewed worker plan changed')
    return jobs


def run():
    with (WORK / '.continuous.lock').open('a+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        retries = {}
        child = None
        active = None
        try:
            while not (WORK / 'CONTINUOUS_STOP').exists():
                try:
                    guard(WORK, 4 * 2**20)
                    guard(VOLUME, 256 * 2**20)
                except OSError as error:
                    durable_json(STATUS, {'phase': 'paused_for_storage', 'updated_utc': now(), 'error': str(error),
                        'pid': os.getpid(), 'child_pid': child.pid if child else None})
                    # Individual writers have the same guards and retain checkpoints.
                    time.sleep(10)
                    continue
                if child:
                    code = child.poll()
                    if code is None:
                        durable_json(STATUS, {'phase': 'worker_running', 'updated_utc': now(), 'pid': os.getpid(),
                            'job': active['id'], 'child_pid': child.pid, 'independent_of_hourly_timer': True})
                        time.sleep(5)
                        continue
                    if code:
                        tries = retries.get(active['id'], {}).get('attempts', 0) + 1
                        retries[active['id']] = {'attempts': tries, 'retry_after': time.time() + min(1800, 60 * 2**min(tries, 5)), 'last_exit': code}
                    else:
                        retries.pop(active['id'], None)
                    child = None
                    active = None
                jobs = load_jobs()
                complete = []
                waiting = []
                blocked = []
                chosen = None
                for job in jobs:
                    work = ROOT / job['work']
                    if (work / 'manifest.json').exists():
                        manifest = json.loads((work / 'manifest.json').read_text())
                        if str(manifest.get('status', '')).startswith('verified_'):
                            complete.append(job['id'])
                            continue
                    if (work / 'STOP').exists() or (work / 'scientific-review-blocker.json').exists():
                        blocked.append(job['id'])
                        continue
                    if held(work / '.runner.lock'):
                        waiting.append({'job': job['id'], 'reason': 'existing_worker_running'})
                        continue
                    if retries.get(job['id'], {}).get('retry_after', 0) > time.time():
                        waiting.append({'job': job['id'], 'reason': 'transport_backoff', **retries[job['id']]})
                        continue
                    chosen = job
                    break
                if chosen:
                    # A different catalogue's existing worker gets priority too,
                    # keeping the reviewed pipeline sequential and server load bounded.
                    if any(w['reason'] == 'existing_worker_running' for w in waiting):
                        chosen = None
                if chosen:
                    work = ROOT / chosen['work']
                    with (work / 'runner.log').open('a') as log:
                        child = subprocess.Popen([sys.executable, '-u', str(ROOT / 'scripts' / chosen['script']), 'run'],
                            cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                            env=dict(os.environ, OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1'))
                    active = chosen
                    durable_json(STATUS, {'phase': 'worker_running', 'updated_utc': now(), 'pid': os.getpid(),
                        'job': chosen['id'], 'child_pid': child.pid, 'completed_jobs': complete,
                        'independent_of_hourly_timer': True})
                    continue
                durable_json(STATUS, {'phase': 'existing_worker_running' if waiting else 'awaiting_reviewed_work',
                    'updated_utc': now(), 'pid': os.getpid(), 'completed_jobs': complete,
                    'waiting': waiting, 'scientifically_blocked_or_stopped': blocked,
                    'independent_of_hourly_timer': True,
                    'note': 'No active transfer is claimed when the reviewed queue is exhausted. New pinned reviewed plans are picked up immediately.'})
                time.sleep(5)
        finally:
            if child and child.poll() is None:
                # Stop the one child we started; the adapter retains checkpoints.
                child.terminate()
                child.wait(timeout=15)
            durable_json(STATUS, {'phase': 'stopped', 'updated_utc': now(), 'pid': os.getpid()})


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['start', 'run', 'status', 'stop'])
    parser.add_argument('--control', type=Path, default=WORK,
                        help='Separate reviewed queue under repository datasets')
    args = parser.parse_args()
    control = args.control.resolve()
    if not control.is_relative_to(ROOT / 'datasets') or not control.is_dir():
        raise ValueError('Control directory must already exist under repository datasets')
    WORK = control
    QUEUE = WORK / 'ready-jobs.json'
    STATUS = WORK / 'continuous-status.json'
    action = args.action
    if action == 'run':
        run()
    elif action == 'start':
        if (WORK / 'CONTINUOUS_STOP').exists():
            raise OSError('Explicit continuous STOP is present')
        guard(WORK, 4 * 2**20)
        guard(VOLUME, 256 * 2**20)
        load_jobs()
        with (WORK / '.continuous.lock').open('a+') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with (WORK / 'continuous-runner.log').open('a') as log:
            child = subprocess.Popen([sys.executable, '-u', __file__, 'run', '--control', str(WORK)], cwd=ROOT, stdin=subprocess.DEVNULL,
                stdout=log, stderr=log, start_new_session=True)
        print(json.dumps({'supervisor_pid': child.pid}))
    elif action == 'stop':
        (WORK / 'CONTINUOUS_STOP').write_text('User requested stop.\n')
    else:
        result = json.loads(STATUS.read_text()) if STATUS.exists() else {'phase': 'not_started'}
        result['supervisor_running'] = held(WORK / '.continuous.lock')
        print(json.dumps(result, indent=2))
