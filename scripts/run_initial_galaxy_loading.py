#!/usr/bin/env python3
"""Run the background native cold-load test after a competing process ends.

python3 scripts/run_initial_galaxy_loading.py --binary /path/to/starmaps-app \
    --output datasets/galaxy-images/volume-review/initial-live/final --wait-pid PID

This does not stop or change the other process. The binary itself keeps its
window inactive and below other windows. Results, logs and exit status stay local.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
import time
import shlex

ROOT = Path(__file__).resolve().parents[1]


def gaia_processes():
    names = {'render_full_gaia_galaxy_prior.py', 'complete_gaia_distance_cache.py'}
    listing = subprocess.check_output(['ps', '-axo', 'pid=,args='], text=True)
    active = []
    for line in listing.splitlines():
        try:
            pid, command = line.strip().split(None, 1)
            tokens = shlex.split(command)
        except ValueError:
            continue
        if tokens and Path(tokens[0]).name.lower().startswith('python') and any(
                Path(token).name in names for token in tokens[1:]):
            active.append(dict(pid=int(pid), command=command))
    return active


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binary', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--wait-pid', type=int)
    parser.add_argument('--wait-gaia', action='store_true',
                        help='Wait for all Gaia render/distance-cache processes, including restarted jobs')
    parser.add_argument('--arrival-attempts', type=int, choices=range(1, 21),
                        help='After initial preparation starts, run a bounded normal download batch')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    assert not (args.output / 'cold-thumbnails').exists(), 'Use a fresh cold output directory'
    status_path = args.output / 'runner-status.json'
    def status(phase, **extra):
        value = dict(phase=phase, utc=datetime.now(timezone.utc).isoformat(), **extra)
        temporary = args.output / 'runner-status.part'
        temporary.write_text(json.dumps(value, indent=2) + '\n')
        temporary.replace(status_path)
        print(json.dumps(value), flush=True)
    if args.wait_gaia:
        while True:
            active = gaia_processes()
            if active:
                status('waiting_for_gaia', processes=active)
                time.sleep(20)
                continue
            status('settling_after_gaia')
            time.sleep(10)
            # Recheck after settling; another Gaia stage can replace its parent.
            if not gaia_processes():
                break
    elif args.wait_pid:
        while True:
            process = subprocess.run(['ps', '-p', str(args.wait_pid), '-o', 'pid=,stat=,etime=,pcpu=,args='],
                                     capture_output=True, text=True)
            if process.returncode or not process.stdout.strip() or process.stdout.split()[1].startswith('Z'):
                break
            status('waiting_for_gaia', process=process.stdout.strip())
            time.sleep(20)
    if args.wait_pid and not args.wait_gaia:
        status('settling_after_gaia')
        time.sleep(10)
    host = subprocess.run(['ps', '-axo', 'pid,pcpu,rss,comm', '-r'],capture_output=True,text=True)
    (args.output / 'host-at-start.txt').write_text(host.stdout)
    status('native_test_running', binary=str(args.binary.resolve()))
    with (args.output / 'native.log').open('w') as log:
        result = subprocess.Popen([str(args.binary.resolve()), '--galaxy-loading-stress-report', str(args.output.resolve())],
                                  cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
        arrival = None
        arrival_log = None
        attempted = False
        arrival_started = 0.
        try:
            while result.poll() is None:
                if args.arrival_attempts and not attempted and (
                        args.output / 'initial-indexes.json').exists() and next(
                            (args.output / 'cold-thumbnails').glob('*.thumb'), None):
                    attempted = True
                    arrival_log = (args.output / 'arrival-download.log').open('w')
                    try:
                        arrival = subprocess.Popen([str(ROOT / '.venv/bin/python'),
                            str(ROOT / 'scripts/prepare_galaxy_test_arrivals.py'),
                            '--limit', str(args.arrival_attempts)], cwd=ROOT,
                            stdout=arrival_log, stderr=subprocess.STDOUT)
                    except OSError as error:
                        arrival_log.write(f'Arrival worker could not start: {error}\n')
                        arrival_log.flush()
                    arrival_started = time.monotonic()
                if arrival is not None and arrival.poll() is None and time.monotonic() - arrival_started > 300:
                    arrival.terminate()
                time.sleep(2)
        finally:
            if arrival is not None:
                if arrival.poll() is None:
                    arrival.terminate()
                try:
                    arrival.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    arrival.kill()
                    arrival.wait()
                (args.output / 'arrival-download-status.json').write_text(json.dumps({
                    'exit_code': arrival.returncode, 'maximum_attempts': args.arrival_attempts,
                    'maximum_runtime_seconds': 300}) + '\n')
            if arrival_log is not None:
                arrival_log.close()
    if result.returncode:
        status('native_test_failed', exit_code=result.returncode)
        return result.returncode
    status('verifying')
    with (args.output / 'verification.log').open('w') as log:
        result = subprocess.run([sys.executable,str(ROOT/'scripts/verify_initial_galaxy_loading.py'),str(args.output)],
                                cwd=ROOT, stdout=log,stderr=subprocess.STDOUT)
    status('completed' if result.returncode == 0 else 'verification_failed',exit_code=result.returncode)
    return result.returncode


if __name__ == '__main__':
    sys.exit(main())
