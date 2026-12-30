#!/usr/bin/env python3
"""Download/resume a bounded StarHorse/APOGEE sample alongside Gaia."""
import argparse
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))
from starmaps.starhorse_download import acquire, plan, verify, WORK, OUTPUT, GIB, locked
from starmaps.gaia_download import save_json
from starmaps.catalog_download import utc_now
from starmaps.gaia_structure import transient_failure
from starmaps.acquisition_budget import policy


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--quota', type=int, default=8, help='Maximum records per populated Galactic sky/distance cell')
    parser.add_argument('--work-dir', type=Path, default=WORK)
    parser.add_argument('--output-dir', type=Path, default=OUTPUT)
    parser.add_argument('--max-workspace-gib', type=float, default=1)
    parser.add_argument('--reserve-gib', type=float, default=None)
    parser.add_argument('--attempts', type=int, default=4)
    parser.add_argument('--plan-only', action='store_true')
    parser.add_argument('--verify', type=Path, metavar='SNAPSHOT')
    args = parser.parse_args()
    if args.verify:
        report = verify(args.verify)
        dest = ROOT/'data/processed/starhorse_apogee_verification'
        dest.mkdir(parents=True, exist_ok=True); save_json(dest/'report.json', report)
        print(json.dumps(report, indent=2)); return
    reserve=policy()['starhorse']['reserve_bytes'] if args.reserve_gib is None else int(args.reserve_gib*GIB)
    if not 0 < args.max_workspace_gib <= 1 or reserve < policy()['starhorse']['reserve_bytes'] or not 1 <= args.attempts <= 8:
        parser.error('Use 0 < workspace <= 1 GiB, the configured free-space floor, and attempts 1..8')
    options = dict(work=args.work_dir, output=args.output_dir, max_bytes=int(args.max_workspace_gib*GIB),
                   reserve=reserve)
    if args.plan_only:
        print(json.dumps(plan(args.quota, **options), indent=2)); return
    # Separate runner lock covers retries too; acquire owns the data lock.
    args.work_dir.mkdir(parents=True, exist_ok=True)
    import fcntl
    with (args.work_dir/'.runner.lock').open('w') as stream:
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for attempt in range(args.attempts):
            try:
                result = acquire(args.quota, **options)
                report = verify(result)
                dest = ROOT/'data/processed/starhorse_apogee_verification'
                dest.mkdir(parents=True, exist_ok=True); save_json(dest/'report.json', report)
                print(json.dumps(report, indent=2), flush=True); return
            except Exception as error:
                retry = transient_failure(error) and attempt+1 < args.attempts
                delay = max(min(30*2**attempt, 300), getattr(error, 'details', {}).get('retry_after_seconds') or 0) if retry else 0
                save_json(args.work_dir/'last-error.json', {'time_utc': utc_now(), 'error': str(error),
                    'status': 'waiting_to_resume' if retry else 'stopped_checkpoint_preserved', 'retry_after_seconds': delay})
                if not retry: raise
                print(f'StarHorse temporary transport failure; resuming in {delay}s: {error}', flush=True)
                time.sleep(delay)


if __name__ == '__main__': main()
