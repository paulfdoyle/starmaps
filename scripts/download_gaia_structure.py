#!/usr/bin/env python3
"""Acquire Gaia stars across sky cells and Galactic distance ranges within disk budgets."""
import argparse
import json
import fcntl
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))
from starmaps.gaia_structure import acquire, plan, transient_failure, WORK, OUTPUT
from starmaps.gaia_galaxy import GIB
from starmaps.gaia_download import save_json
from starmaps.catalog_download import utc_now


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--quota', type=int, default=None)
    parser.add_argument('--coverage-quota', type=int, default=None,
                        help='First pass per sky cell/distance band; detail grows x4 up to --quota')
    parser.add_argument('--work-dir', type=Path, default=WORK)
    parser.add_argument('--output-dir', type=Path, default=OUTPUT)
    parser.add_argument('--max-workspace-gib', type=float, default=None)
    parser.add_argument('--reserve-gib', type=float, default=None)
    parser.add_argument('--plan-only', action='store_true')
    parser.add_argument('--query-mode', choices=('async', 'sync'), default='async',
                        help='Durable UWS jobs by default; sync is an explicit fallback')
    parser.add_argument('--adopt-async-job', nargs=2, metavar=('QUERY_NAME', 'JOB_URL'),
                        help='Reconcile an uncertain submission after verifying QUERY/RUNID/MAXREC')
    parser.add_argument('--attempts', type=int, default=8, help='Maximum consecutive failures without verified progress; backoff resets after progress')
    args = parser.parse_args()
    options = dict(coverage_quota=args.coverage_quota, work=args.work_dir, output=args.output_dir,
                   max_bytes=int(args.max_workspace_gib*GIB) if args.max_workspace_gib is not None else None,
                   reserve=int(args.reserve_gib*GIB) if args.reserve_gib is not None else None)
    if args.plan_only:
        result = plan(args.quota, **options)
        result['query_mode'] = args.query_mode
        print(json.dumps(result, indent=2)); return
    if not 1 <= args.attempts <= 12:
        parser.error('--attempts must be 1..12')
    args.work_dir.mkdir(parents=True, exist_ok=True)
    with (args.work_dir/'.runner.lock').open('w') as runner:
        fcntl.flock(runner, fcntl.LOCK_EX | fcntl.LOCK_NB)
        attempt = 0
        def checkpoint_progress():
            path = args.work_dir/'state.json'
            if not path.exists(): return (0,0)
            try:
                state = json.loads(path.read_text())
                return (state.get('completed_rows',0),state.get('completed_strata',0))
            except (OSError, ValueError):
                return (0,0)
        previous = checkpoint_progress()
        while True:
            try:
                print(acquire(args.quota, **options, query_mode=args.query_mode,
                              adopt_async_job=args.adopt_async_job), flush=True)
                return
            except Exception as error:
                current = checkpoint_progress()
                if current > previous:
                    attempt = 0
                previous = current
                transient = transient_failure(error)
                retry = transient and attempt+1 < args.attempts
                delay = max(min(30*2**attempt, 300), getattr(error,'retry_after_seconds',0)) if retry else 0
                save_json(args.work_dir/'last-error.json', {'time_utc': utc_now(), 'error': str(error),
                          'status': 'waiting_to_resume_transient_failure' if retry else 'stopped_with_verified_checkpoint_preserved',
                          'attempt': attempt+1, 'retry_after_seconds': delay})
                if not retry:
                    raise
                print(f'Transient service/transport failure; verified checkpoint preserved. Resuming in {delay}s: {error}', flush=True)
                time.sleep(delay)
                attempt += 1


if __name__ == '__main__':
    main()
