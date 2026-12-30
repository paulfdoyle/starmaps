#!/usr/bin/env python3
"""Request a small real arrival batch through the normal guarded downloader.

Called after the native cold-load test has captured its initial inventory.
Original STOP, storage reserves, source validation and provider backoff apply.
"""
import argparse
import fcntl
import json
import time

import download_galaxy_images as images


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--limit', type=int, choices=range(1, 21), required=True)
    args = parser.parse_args()
    images.ready()
    with (images.CONTROL / '.runner.lock').open('a+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        db = images.initialize()
        selected = []
        for pgc, native in db.execute(
                "SELECT pgc,native FROM jobs WHERE state IN ('queued','retry') "
                "AND retry_after<=? AND r1>0 ORDER BY r1 DESC,pgc LIMIT 3000", (time.time(),)):
            row = json.loads(native)
            distance = images.number(row.get('D'))
            if distance and distance > 0 and not images.receipt_path(pgc).exists():
                selected.append(pgc)
                if len(selected) == args.limit:
                    break
        db.close()
        if not selected:
            raise RuntimeError('No queued native 3D-eligible sources for an arrival batch')
        requests = images.CONTROL / 'requests'
        requests.mkdir(exist_ok=True)
        for pgc in selected:
            path = requests / f'{pgc}.json'
            if not path.exists():
                images.durable_json(path, {'pgc': pgc, 'reason': 'Native cold-load arrival test'})
        print(json.dumps({'requested_native_pgcs': selected,
                          'maximum_attempts': args.limit}), flush=True)
    # The standard entry point reacquires its exclusive runner lock. A separate
    # supervisor winning that race can handle these same normal requests.
    images.run(limit=args.limit)


if __name__ == '__main__':
    main()
